"""Manage shader and resource packs in an individual game directory."""
import base64
import json
import os
import tempfile
from functools import lru_cache
from http.client import HTTPException
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from desktop_catalog import KINDS, PackCatalog, pack_project, pack_records, record_pack
from desktop_files import open_file
from launcher_core import MODRINTH_API, LauncherError, fetch_json, safe_filename
from mod_sources import HASH, ID, file_hash, regular_stamp
from operation import checkpoint, copy_stream, finish_operation
from pack_settings import PackSettings
from world_backups import plain

NETWORK_ERRORS = (LauncherError, OSError, ValueError, HTTPException)
LIMIT = 2 * 1024**3


def pack_folder(profile, kind):
    if kind not in ("shader", "resourcepack"):
        raise LauncherError("Выбери шейдеры или ресурспаки.")
    return plain(plain(profile.directory) / KINDS[kind])


def _structure(names, kind):
    if kind == "resourcepack":
        return "pack.mcmeta" in names
    return any("/shaders/" in "/" + name and not name.endswith("/") for name in names)


def _check_archive(path, kind):
    try:
        with ZipFile(path) as archive:
            if _structure(archive.namelist(), kind):
                return
    except BadZipFile:
        pass
    raise LauncherError("В ZIP нет pack.mcmeta в корне." if kind == "resourcepack"
                        else "В ZIP не найдена папка shaders с файлами шейдера.")


@lru_cache(maxsize=128)
def _icon(path, stamp):
    try:
        if path.is_dir():
            icon = plain(path / "pack.png")
            if not icon.is_file() or icon.stat().st_size > 256_000:
                return None
            raw = icon.read_bytes()
        else:
            with ZipFile(path) as archive:
                if archive.getinfo("pack.png").file_size > 256_000:
                    return None
                raw = archive.read("pack.png")
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
    except (OSError, KeyError, BadZipFile, RuntimeError, LauncherError):
        pass
    return None


def _stamp(path, kind):
    plain(path)
    if path.is_dir():
        marker = plain(path / ("shaders" if kind == "shader" else "pack.mcmeta"))
        valid = marker.is_dir() if kind == "shader" else marker.is_file()
        if valid:
            stat = path.stat()
            return (0, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino)
    elif path.suffix.casefold() == ".zip":
        return regular_stamp(path)
    return None


def _check(folder, kind, filename, stamp):
    path = folder / safe_filename(filename)
    current = _stamp(path, kind)
    if not current or str(current) != stamp:
        raise LauncherError("Набор изменился. Открой список заново.")
    return path


def _commit_file(profile, old, settings, stage=None, name=None):
    """Move the old copy aside, keeping it outside the game and build exports."""
    target = plain(old.parent / safe_filename(name)) if stage else None
    if target and target != old and target.exists():
        raise LauncherError(f"Файл «{name}» уже существует.")
    settings.replace(old.name, name)
    finish_operation()
    backup = plain(profile.directory / ".launcher-pack-backups")
    backup.mkdir(exist_ok=True)
    saved = Path(tempfile.mkdtemp(dir=backup)) / old.name
    old.rename(saved)
    installed = False
    try:
        if stage:
            stage.rename(target)
            installed = True
        settings.save()
    except BaseException:
        if installed:
            target.rename(stage)
        saved.rename(old)
        raise


def _releases(profile, kind, project):
    url = f"{MODRINTH_API}/project/{project}"
    info = fetch_json(url)
    if info.get("project_type") != kind or info.get("id") != project:
        raise LauncherError("Проект не соответствует типу набора.")
    versions = fetch_json(url + "/version", game_versions=json.dumps([profile.version]), include_changelog="false")
    choices = []
    for version in sorted(versions, key=lambda x: x["date_published"], reverse=True):
        if (version["project_id"] != project or version["version_type"] != "release"
                or profile.version not in version["game_versions"]):
            continue
        files = [f for f in version["files"] if f["filename"].lower().endswith(".zip")
                 and HASH.fullmatch(f.get("hashes", {}).get("sha512", "")) and 0 < f["size"] <= LIMIT]
        if files:
            choices.append((version, next((f for f in files if f.get("primary")), files[0])))
    return choices


class PackManager(PackCatalog):
    def _pack_metadata(self, digests, kind):
        with self.library_lock:
            known = {d: self.pack_details[d] for d in digests if d in self.pack_details}
        pending = list(digests - known.keys())
        for offset in range(0, len(pending), 100):
            batch = pending[offset:offset+100]
            versions = self.api.versions_by_hash(batch)
            found = {d: pack_project(versions.get(d), d) for d in batch}
            ids = sorted(set(filter(None, found.values())))
            info = {p["id"]: p for p in fetch_json(MODRINTH_API + "/projects", ids=json.dumps(ids))} if ids else {}
            for digest, project in found.items():
                if project and project not in info:
                    continue
                details = {}
                if project:
                    p, version = info[project], versions[digest]
                    details = dict(kind=p["project_type"], project=project, name=p["title"], icon=p.get("icon_url"),
                                   version=version["version_number"], versionId=version["id"], date=version["date_published"])
                known[digest] = details
                with self.library_lock:
                    self.pack_details[digest] = details
                    if len(self.pack_details) > 1024:
                        self.pack_details.pop(next(iter(self.pack_details)))
        return {key: item for key, item in known.items() if item.get("kind") == kind}

    def _cmd_packs(self, identifier, kind, details=False):
        profile = self._profile(identifier)
        folder = pack_folder(profile, kind)
        settings = PackSettings(profile, kind)
        rows, digests = [], {}
        if folder.is_dir():
            for path in folder.iterdir():
                try:
                    stamp = _stamp(path, kind)
                    if not stamp:
                        continue
                    priority = settings.priority(path.name)
                    row = dict(file=path.name, stamp=str(stamp), folder=path.is_dir(), name=path.name if path.is_dir() else path.stem,
                               enabled=bool(priority), priority=priority, icon=_icon(path, stamp))
                    if details and not row["folder"] and 0 < stamp[0] <= LIMIT:
                        digests[path.name] = file_hash(path, stamp)
                    rows.append(row)
                except (LauncherError, OSError):
                    continue
        offline = False
        if digests:
            try:
                metadata = self._pack_metadata(set(digests.values()), kind)
            except NETWORK_ERRORS:
                offline = True
                metadata = {}
            receipts = pack_records(profile).get(kind)
            saved = {str(r.get("sha512")).lower(): key for key, r in receipts.items()
                     if ID.fullmatch(key) and isinstance(r, dict)} if isinstance(receipts, dict) else {}
            for row in rows:
                digest = digests.get(row["file"])
                if digest in metadata:
                    local_icon = row["icon"]
                    row.update(metadata[digest])
                    row["icon"] = row["icon"] or local_icon
                elif digest in saved:
                    row["project"] = saved[digest]
        rows.sort(key=lambda row: (-row["priority"], row["name"].casefold()))
        return dict(items=rows, engine=settings.engine, offline=offline)

    def _cmd_pack_folder(self, identifier, kind):
        folder = pack_folder(self._profile(identifier), kind)
        folder.mkdir(exist_ok=True)
        os.startfile(folder)

    def _cmd_pack_change(self, identifier, kind, filename, stamp, action):
        def change():
            profile = self._profile(identifier)
            folder = pack_folder(profile, kind)
            path = _check(folder, kind, filename, stamp)
            settings = PackSettings(profile, kind)
            if action == "remove":
                _commit_file(profile, path, settings)
                return
            if action in ("enable", "disable"):
                settings.toggle(filename, action == "enable")
            elif kind == "resourcepack" and action in ("up", "down"):
                enabled = [row["file"] for row in self._cmd_packs(identifier, kind)["items"] if row["enabled"]]
                if filename not in enabled:
                    raise LauncherError("Сначала включи ресурспак.")
                index = enabled.index(filename) + (-1 if action == "up" else 1)
                if not 0 <= index < len(enabled):
                    raise LauncherError("Ресурспак уже на границе списка.")
                settings.move(filename, enabled[index])
            else:
                raise LauncherError("Неизвестное действие с набором.")
            settings.save()
        return self._job("Меняю содержимое сборки…", change)

    def _cmd_import_packs(self, identifier, kind, paths):
        profile = self._profile(identifier)
        folder = pack_folder(profile, kind)
        files = [plain(open_file("pack_import", raw)) for raw in paths]
        if not files or len(files) > 100 or len({p.name.casefold() for p in files}) != len(files):
            raise LauncherError("Выбери от 1 до 100 ZIP с разными именами.")
        stamps = [regular_stamp(path) for path in files]
        for path, stamp in zip(files, stamps):
            if not stamp or not 0 < stamp[0] <= LIMIT:
                raise LauncherError("Проверь размер файла. Допустимо до 2 ГБ на набор.")
            if plain(folder / safe_filename(path.name)).exists():
                raise LauncherError(f"«{path.name}» уже есть в сборке.")
            _check_archive(path, kind)

        def install(_):
            if self._profile(identifier) != profile:
                raise LauncherError("Сборка изменилась.")
            pack_folder(profile, kind).mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=folder, prefix=".launcher-pack-") as temp:
                for path, stamp in zip(files, stamps):
                    self._status("Копирую " + path.name)
                    stage = Path(temp) / path.name
                    with plain(path).open("rb") as src, stage.open("xb") as dst:
                        copy_stream(src, dst)
                    if regular_stamp(path) != stamp:
                        raise LauncherError("Исходный файл изменился.")
                    _check_archive(stage, kind)
                finish_operation()
                installed = []
                try:
                    for path in files:
                        target = plain(folder / path.name)
                        if target.exists():
                            raise LauncherError(f"«{path.name}» уже есть в сборке.")
                        (Path(temp) / path.name).rename(target)
                        installed.append(target)
                except BaseException:
                    for target in installed:
                        target.rename(Path(temp) / target.name)
                    raise
            return len(files)
        return self._confirm(install, title="Добавить в сборку «" + profile.name + "»",
                             lines=[p.name for p in files], label="Добавить")

    def _pack_choices(self, profile, kind, filename, stamp):
        path = _check(pack_folder(profile, kind), kind, filename, stamp)
        if path.is_dir():
            raise LauncherError("У папок нет версий каталога.")
        digest = file_hash(path, regular_stamp(path))
        details = self._pack_metadata({digest}, kind).get(digest)
        if not details:
            raise LauncherError("В каталоге нет точного совпадения для этого ZIP.")
        return details, _releases(profile, kind, details["project"])

    def _cmd_pack_versions(self, identifier, kind, filename, stamp):
        def scan():
            details, choices = self._pack_choices(self._profile(identifier), kind, filename, stamp)
            return dict(current=details["version"], title=details["name"],
                        versions=[dict(id=v["id"], version=v["version_number"], date=v["date_published"][:10])
                                  for v, _ in choices if v["id"] != details["versionId"]])
        return self._job("Ищу совместимые версии…", scan, cancellable=True)

    def _cmd_pack_updates(self, identifier, kind):
        def scan():
            profile = self._profile(identifier)
            data = self._cmd_packs(identifier, kind, details=True)
            updates = []
            failed = local = 0
            for row in data["items"]:
                checkpoint()
                if not row.get("versionId"):
                    local += 1
                    continue
                self._status("Проверяю " + row["name"])
                try:
                    choices = _releases(profile, kind, row["project"])
                except NETWORK_ERRORS:
                    failed += 1
                    continue
                if choices and choices[0][0]["date_published"] > row["date"]:
                    updates.append(dict(file=row["file"], stamp=row["stamp"], version=choices[0][0]["version_number"]))
            return dict(updates=updates, unavailable=failed, local=local, offline=data["offline"])
        return self._job("Проверяю обновления…", scan, cancellable=True)

    def _cmd_pack_version_plan(self, identifier, kind, filename, stamp, version):
        profile = self._profile(identifier)

        def prepare():
            details, choices = self._pack_choices(profile, kind, filename, stamp)
            file = next((f for v, f in choices if v["id"] == version and version != details["versionId"]), None)
            if not file:
                raise LauncherError("Версия больше недоступна.")
            name = safe_filename(file["filename"])

            def install(_):
                if self._profile(identifier) != profile:
                    raise LauncherError("Сборка изменилась.")
                folder = pack_folder(profile, kind)
                with tempfile.TemporaryDirectory(dir=folder, prefix=".launcher-pack-") as temp:
                    stage = Path(temp) / "download.zip"
                    self.api.download(file, stage)
                    _check_archive(stage, kind)
                    old = _check(pack_folder(profile, kind), kind, filename, stamp)
                    _commit_file(profile, old, PackSettings(profile, kind), stage, name)
                return record_pack(profile, kind, details["project"], file)
            return self._confirm(install, title=details["name"], label="Установить",
                                 lines=[filename + " → " + name, "Прежний ZIP сохранится в .launcher-pack-backups."])
        return self._job("Проверяю выбранную версию…", prepare, cancellable=True)
