from __future__ import annotations

from concurrent.futures import FIRST_COMPLETED, wait
import hashlib
from game_io import DownloadPool
import json
import os
import re
import shutil
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

from build_profiles import BuildStore, content_files, content_path
from launcher_core import MODRINTH_API, LauncherError, Modrinth, Profile, get_url, safe_filename, write_json
from operation import checked_chunks, checkpoint, copy_stream, publish_output, stream_digest, zip_file


MANIFEST = "launcher-build.json"
MRPACK_INDEX = "modrinth.index.json"
MODRINTH_LOADERS = {"fabric-loader": "fabric", "forge": "forge", "neoforge": "neoforge"}
MAX_ARCHIVE_BYTES = 64 * 1024**3
MAX_INDEX_BYTES = 4 * 1024**2
MAX_ARCHIVE_ENTRIES = 250_000


def archive_path(name: str) -> Path:
    parts = name.rstrip("/").split("/")
    return Path(*(safe_filename(part) for part in parts))


def zip_members(archive):
    seen = set()
    total = 0
    members = archive.infolist()
    if len(members) > MAX_ARCHIVE_ENTRIES:
        raise LauncherError("В архиве слишком много файлов.")
    for member in members:
        checkpoint()
        path = archive_path(member.filename)
        key = path.as_posix().casefold()
        if key in seen or stat.S_ISLNK(member.external_attr >> 16) or member.flag_bits & 1:
            raise LauncherError(f"Недопустимый или повторяющийся файл архива: {member.filename}")
        seen.add(key)
        total += member.file_size
        if total > MAX_ARCHIVE_BYTES:
            raise LauncherError("Содержимое архива превышает 64 ГБ.")
        if not member.is_dir():
            yield member, path


def read_index(archive, name):
    member = archive.getinfo(name)
    if member.file_size > MAX_INDEX_BYTES:
        raise LauncherError("Манифест сборки слишком большой.")
    parsed = json.loads(archive.read(member))
    if not isinstance(parsed, dict):
        raise LauncherError("Ожидался JSON-объект манифеста.")
    return parsed


@dataclass(frozen=True)
class BuildImport:
    source: Path
    name: str
    metadata: dict
    members: list
    downloads: list
    summary: str


def inspect_build(source: Path) -> BuildImport:
    with ZipFile(source) as archive:
        members = list(zip_members(archive))
        names = {path.as_posix() for _, path in members}
        if MRPACK_INDEX in names and source.suffix.casefold() == ".mrpack":
            index = read_index(archive, MRPACK_INDEX)
            if index.get("game") != "minecraft" or index.get("formatVersion") != 1:
                raise LauncherError("Версия формата этого модпака не поддерживается.")
            dependencies = dict(index["dependencies"])
            version = dependencies.pop("minecraft")
            if len(dependencies) > 1 or any(key not in MODRINTH_LOADERS for key in dependencies):
                raise LauncherError("В модпаке указан неподдерживаемый загрузчик или несколько загрузчиков.")
            loader_key, modern = next(iter(dependencies.items()), ("vanilla", None))
            metadata = {"version": version, "loader": MODRINTH_LOADERS.get(loader_key, "vanilla"),
                        "loader_version": modern}
            paths = set()
            downloads = []
            total = 0
            for entry in index["files"]:
                checkpoint()
                path = archive_path(entry["path"])
                if entry.get("env", {}).get("client") == "unsupported":
                    continue
                size = entry["fileSize"]
                hashes = entry["hashes"]
                duplicate = path.as_posix().casefold() in paths
                if (not content_path(path, metadata=False) or duplicate
                        or type(size) is not int or size < 0
                        or not re.fullmatch(r"[a-fA-F0-9]{128}", hashes.get("sha512", ""))
                        or not entry["downloads"]):
                    raise LauncherError(f"Недопустимый файл в манифесте: {entry['path']}")
                paths.add(path.as_posix().casefold())
                downloads.append((entry, path))
                total += size
                if total > MAX_ARCHIVE_BYTES:
                    raise LauncherError("Суммарный размер файлов модпака превышает 64 ГБ.")
            included = []
            for prefix in ("overrides", "client-overrides"):
                for member, path in members:
                    if path.parts[0] == prefix and len(path.parts) > 1:
                        target = Path(*path.parts[1:])
                        if content_path(target, metadata=False):
                            included.append((member.filename, target, member.CRC))
            name = index["name"]
            if not isinstance(name, str) or not name.strip():
                raise LauncherError("В манифесте модпака отсутствует название.")
            if loader_key != "vanilla" and not modern:
                raise LauncherError("В манифесте отсутствует версия загрузчика.")
            return BuildImport(source, name, metadata, included, downloads,
                               f"{len(downloads)} файлов для загрузки · {len(included)} файлов в архиве")
        if MANIFEST not in names:
            raise LauncherError("Выбери ZIP, экспортированный лаунчером, или модпак (.mrpack).")
        metadata = read_index(archive, MANIFEST)
        if metadata.pop("format", None) != 1:
            raise LauncherError("Версия формата архива сборки не поддерживается.")
        name = metadata.pop("name")
        BuildStore.from_metadata(source.parent, {**metadata, "id": "0" * 32, "name": name})
        included = [(member.filename, path, member.CRC) for member, path in members if content_path(path)]
        if len(included) + 1 != len(members):
            raise LauncherError("В архиве сборки есть файлы вне поддерживаемых папок.")
        mods = sum(path.parts[0] == "mods" for _, path, _ in included)
        worlds = len({path.parts[1] for _, path, _ in included if path.parts[0] == "saves"})
        return BuildImport(source, name, metadata, included, [], f"Модов: {mods} · Миров: {worlds} · Файлов: {len(included)}")


def download_pack_file(entry, destination):
    from operation import transfer
    expected = entry["hashes"]["sha512"].lower()
    last_error = "нет допустимого HTTPS-адреса"
    for url in entry["downloads"]:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            continue
        try:
            with get_url(url) as response:
                if urlsplit(response.geturl()).scheme != "https":
                    raise LauncherError("Перенаправление за пределы HTTPS.")
                digest = hashlib.sha512()
                received = 0
                with destination.open("wb") as stream, transfer(destination.name, entry["fileSize"]) as add:
                    for chunk in checked_chunks(response, 64 * 1024):
                        add(len(chunk))
                        received += len(chunk)
                        if received > entry["fileSize"]:
                            raise LauncherError("Размер файла больше указанного.")
                        digest.update(chunk)
                        stream.write(chunk)
                if received != entry["fileSize"] or digest.hexdigest() != expected:
                    raise LauncherError("Размер или SHA-512 не совпал.")
            return
        except (OSError, LauncherError) as exc:
            last_error = str(exc)
            destination.unlink(missing_ok=True)
    raise LauncherError(f"Не удалось загрузить {entry['path']}: {last_error}")


def record_modrinth_sources(profile, downloads):
    from local_mods import read_mod
    from mod_sources import catalog_record, recognized_file

    verified = [entry["hashes"]["sha512"].lower() for entry, path in downloads
                if path.parts[0] == "mods" and path.suffix.casefold() == ".jar"
                and any(urlsplit(url).hostname == "cdn.modrinth.com" for url in entry["downloads"])]
    if not verified:
        return
    receipt = {}
    hashes = {}
    # This lookup is optional. The files are already verified against the pack index.
    for offset in range(0, len(verified), 100):
        checkpoint()
        try:
            with get_url(f"{MODRINTH_API}/version_files", timeout=5,
                         json_body={"hashes": verified[offset:offset + 100], "algorithm": "sha512"}) as response:
                result = json.load(response)
                if not isinstance(result, dict):
                    break
                hashes.update(result)
        except (OSError, ValueError, LauncherError):
            break
    hashes = {digest: version for digest, version in hashes.items() if recognized_file(version, digest)}
    version_projects = {version["id"]: version["project_id"] for version in hashes.values()}
    duplicates = set()
    for entry, path in downloads:
        checkpoint()
        digest = entry["hashes"]["sha512"].lower()
        version = hashes.get(digest)
        if not version or path.parts[0] != "mods" or not Modrinth.is_compatible(profile, version):
            continue
        with (profile.directory / path).open("rb") as stream:
            if stream_digest(stream, "sha512") != digest:
                continue
        project = version["project_id"]
        if project in duplicates or project in receipt:
            receipt.pop(project, None)
            duplicates.add(project)
            continue
        receipt[project] = catalog_record(version, path.name, digest, version_projects,
                                          title=read_mod(profile.directory / path).title)
    if receipt:
        write_json(profile.mods_receipt, receipt)


def import_build(store: BuildStore, preview: BuildImport, name: str, status) -> Profile:
    current = inspect_build(preview.source)
    if current != preview:
        raise LauncherError("Архив изменился после предпросмотра. Выбери его заново.")
    with ZipFile(preview.source) as archive:
        required = sum(archive.getinfo(member).file_size for member, _, _ in preview.members)
    required += sum(entry["fileSize"] for entry, _ in preview.downloads)
    available = shutil.disk_usage(store.root).free
    if available < required:
        raise LauncherError(f"Недостаточно места для сборки. Нужно {required / 1024**3:.2f} ГБ, доступно {available / 1024**3:.2f} ГБ.")
    with store.stage(**{**preview.metadata, "name": name}) as (staged, created):
        # Keep the pool bounded and finish every writer before cleaning up a cancelled stage.
        if preview.downloads:
            with DownloadPool(max_workers=4) as pool:
                tasks = set()
                for index, (entry, path) in enumerate(preview.downloads, 1):
                    checkpoint()
                    if len(tasks) == 4:
                        completed, tasks = wait(tasks, return_when=FIRST_COMPLETED)
                        for task in completed:
                            task.result()
                    status(f"Загрузка {index} из {len(preview.downloads)} · {path.name}…")
                    target = staged.directory / path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    tasks.add(pool.submit(download_pack_file, entry, target))
                for task in tasks:
                    task.result()
        with ZipFile(preview.source) as archive:
            for member, path, checksum in preview.members:
                if archive.getinfo(member).CRC != checksum:
                    raise LauncherError(f"Архив изменился: {member}")
                target = staged.directory / path
                target.parent.mkdir(parents=True, exist_ok=True)
                status(f"Распаковка {path.name}…")
                with archive.open(member) as stream, target.open("wb") as output:
                    copy_stream(stream, output)
        if preview.downloads:
            record_modrinth_sources(staged, preview.downloads)
    return created


def export_build(profile, destination: Path, worlds: bool, status, *, overwrite=True):
    if destination.resolve().is_relative_to(profile.directory.resolve()):
        raise LauncherError("Сохрани архив за пределами папки этой сборки.")
    fd, filename = tempfile.mkstemp(prefix=".build-export-", suffix=".tmp", dir=destination.parent)
    temp = Path(filename)
    try:
        with os.fdopen(fd, "w+b") as output, ZipFile(output, "w", ZIP_DEFLATED, compresslevel=3) as archive:
            metadata = BuildStore.metadata(profile)
            metadata.pop("id")
            if not worlds:
                metadata["recent_world"] = None
            archive.writestr(MANIFEST, json.dumps({"format": 1, **metadata}, ensure_ascii=False))
            for path in content_files(profile.directory, worlds):
                status(f"В архив добавляется {path.name}…")
                zip_file(archive, path, path.relative_to(profile.directory).as_posix())
        try:
            publish_output(temp, destination, overwrite=overwrite)
        except FileExistsError as exc:
            raise LauncherError("Файл появился после выбора пути. Подтверди замену или выбери другое имя.") from exc
    finally:
        temp.unlink(missing_ok=True)
