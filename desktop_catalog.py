"""Catalog search for builds and visual packs."""
import json
import tempfile
from http.client import HTTPException
from pathlib import Path
from zipfile import ZipFile, is_zipfile

from build_archives import import_build, inspect_build
from launcher_core import MODRINTH_API, LauncherError, fetch_json, read_json, safe_filename, write_json
from desktop_covers import gallery_cover
from mod_sources import HASH, ID, file_hash, matches_receipt, regular_stamp
from operation import checkpoint, finish_operation, publish_output
from world_backups import plain

KINDS = {"modpack": None, "shader": "shaderpacks", "resourcepack": "resourcepacks"}
PACKS_FILE = ".launcher-packs.json"


def pack_records(profile):
    try:
        data = read_json(plain(profile.directory / PACKS_FILE), {})
    except (ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def pack_project(version, digest):
    if not isinstance(version, dict) or not isinstance(version.get("files"), list):
        return None
    project = version.get("project_id")
    if not isinstance(project, str) or not ID.fullmatch(project):
        return None
    for file in version["files"]:
        if (isinstance(file, dict) and isinstance(file.get("filename"), str)
                and file["filename"].lower().endswith(".zip") and isinstance(file.get("hashes"), dict)
                and str(file["hashes"].get("sha512", "")).lower() == digest):
            return project
    return None


def record_pack(profile, kind, project, file, *, existing=False):
    result = {"installed": file["filename"], "existing": existing}
    try:
        data = pack_records(profile)
        if not isinstance(data.get(kind), dict):
            data[kind] = {}
        data[kind][project] = {"filename": file["filename"], "sha512": file.get("hashes", {}).get("sha512")}
        write_json(profile.directory / PACKS_FILE, data)
    except (OSError, LauncherError):
        # The ZIP is already in place. A metadata error must not prompt another download.
        result["warning"] = "Набор установлен, но не удалось сохранить отметку в каталоге."
    return result


class PackCatalog:
    def _lookup_pack_projects(self, digests):
        # Cache successful lookups, including unknown ZIPs, across pages and builds.
        with self.library_lock:
            found = {key: self.pack_projects[key] for key in digests if key in self.pack_projects}
        missing = list(digests - found.keys())
        for offset in range(0, len(missing), 100):
            checkpoint()
            batch = missing[offset:offset + 100]
            try:
                versions = self.api.versions_by_hash(batch)
            except (LauncherError, OSError, ValueError, HTTPException):
                break  # Keep known statuses and retry transient failures on the next search.
            checkpoint()
            matches = {key: pack_project(versions.get(key), key) for key in batch}
            found.update(matches)
            with self.library_lock:
                self.pack_projects.update(matches)
                while len(self.pack_projects) > 2048:
                    self.pack_projects.pop(next(iter(self.pack_projects)))
        return found

    def _installed_packs(self, profile, kind):
        try:
            folder = plain(plain(profile.directory) / KINDS[kind])
            if not folder.is_dir():
                return []
            data = pack_records(profile)
            paths = sorted(folder.iterdir())
        except (OSError, LauncherError):
            return []
        records = data.get(kind)
        if not isinstance(records, dict):
            records = {}
        known = {entry["sha512"].lower(): project for project, entry in records.items()
                 if ID.fullmatch(project) and isinstance(entry, dict) and isinstance(entry.get("sha512"), str)
                 and HASH.fullmatch(entry["sha512"])}
        files = {}
        for path in paths:
            checkpoint()
            if path.suffix.lower() != ".zip":
                continue
            try:
                stamp = regular_stamp(path)
                if not stamp or not 0 < stamp[0] <= 2 * 1024**3:
                    continue
                digest = file_hash(path, stamp)
                if digest in known or is_zipfile(path):
                    files[digest] = (path, stamp)
            except OSError:
                continue
        found = self._lookup_pack_projects(files.keys() - known.keys())
        installed = {}
        for digest, (path, stamp) in files.items():
            project = known.get(digest) or found.get(digest)
            if not project:
                continue
            try:
                if regular_stamp(path) != stamp:
                    continue
            except OSError:
                continue
            if project not in installed or digest in known:
                installed[project] = {"filename": path.name, "sha512": digest}

        updates = {key: item for key, item in installed.items() if records.get(key) != item}
        # Searches can overlap a download or build deletion. Never overwrite a newer receipt.
        if updates and self.gate.acquire(blocking=False):
            try:
                if self.profiles.get(profile.id) == profile and folder.is_dir() and pack_records(profile) == data:
                    finish_operation()
                    data[kind] = records | updates
                    write_json(profile.directory / PACKS_FILE, data)
            except (OSError, LauncherError):
                pass  # The verified matches still apply to this page.
            finally:
                self.gate.release()
        return list(installed)

    def _pack_target(self, kind, identifier):
        if kind not in KINDS:
            raise LauncherError("Неизвестный вид контента.")
        return self._profile(identifier) if KINDS[kind] else None

    def _cmd_pack_plan(self, kind, project, identifier=None):
        target = self._pack_target(kind, identifier)
        if not ID.fullmatch(project):
            raise LauncherError("Неизвестный проект.")

        def prepare():
            url = f"{MODRINTH_API}/project/{project}"
            info = fetch_json(url)
            if info.get("project_type") != kind or info["id"] != project:
                raise LauncherError("Тип проекта изменился. Обнови каталог.")
            params = {"game_versions": json.dumps([target.version])} if target else {}
            versions = fetch_json(url + "/version", include_changelog="false", **params)
            suffix = ".zip" if target else ".mrpack"
            for version in sorted(versions, key=lambda x: x["date_published"], reverse=True):
                if version["version_type"] != "release" or version["project_id"] != project:
                    continue
                if target and target.version not in version["game_versions"]:
                    continue
                if not target and not set(version["loaders"]) & {"fabric", "forge", "neoforge", "minecraft", "vanilla"}:
                    continue
                files = [f for f in version["files"] if f["filename"].lower().endswith(suffix)]
                if files:
                    break
            else:
                raise LauncherError("Поддерживаемого стабильного выпуска не найдено.")
            file = next((f for f in files if f.get("primary")), files[0])
            filename = safe_filename(file["filename"])
            if not 0 < file["size"] <= 2 * 1024**3:
                raise LauncherError("Файл слишком большой или пустой.")
            lines = [version["version_number"] + " · " + filename, f'{file["size"]/1024**2:.1f} МБ',
                     "Minecraft " + ", ".join(version["game_versions"][:6])]
            if target:
                # Older launcher versions saved just the ZIP. Only adopt an exact match.
                folder = plain(target.directory / KINDS[kind])
                existing = plain(folder / filename)
                hashes = file.get("hashes", {})
                if (existing.is_file() and HASH.fullmatch(str(hashes.get("sha512", "")))
                        and matches_receipt(existing, hashes)):
                    finish_operation()
                    return record_pack(target, kind, project, file, existing=True)
                lines.append(f"{target.name} → {KINDS[kind]}")
                lines.append("Включи ресурспак в сборке → Контент → Ресурспаки." if kind == "resourcepack" else
                             "Выбери шейдер в сборке → Контент → Шейдеры. Для работы нужен Iris или аналог.")
            else:
                lines.append("Будет создана отдельная сборка. Сначала проверь состав архива.")
            def download(_):
                self._status("Загружаю " + filename + "…")
                parent = self.base
                if target:
                    if self._profile(identifier) != target:
                        raise LauncherError("Сборка изменилась. Выбери её ещё раз.")
                    parent = plain(target.directory / KINDS[kind])
                    parent.mkdir(exist_ok=True)
                    if plain(parent / filename).exists():
                        raise LauncherError(f"Файл «{filename}» уже существует. Проверь его перед установкой.")
                tmp = tempfile.TemporaryDirectory(prefix=".launcher-pack-", dir=parent)
                path = Path(tmp.name) / ("content" + suffix)
                try:
                    self.api.download(file, path)
                    if target:
                        with ZipFile(path) as archive:
                            if not archive.namelist():
                                raise LauncherError("Пустой архив.")
                        publish_output(path, parent / filename, overwrite=False)
                        tmp.cleanup()
                        return record_pack(target, kind, project, file)
                    pack = inspect_build(path)
                    def install(values):
                        created = import_build(self.store, pack, values["name"], self._status)
                        if info.get("gallery"):
                            self._status("Загружаю обложку проекта…")
                            gallery_cover(created, info)
                        return self._changes(created)
                    return self._confirm(
                        install,
                        cleanup=tmp.cleanup, title="Создать сборку", name=pack.name,
                        lines=[pack.metadata["version"] + " · " + pack.metadata["loader"], pack.summary],
                        label="Установить")
                except BaseException:
                    tmp.cleanup()
                    raise
            return self._confirm(download, title=info["title"], lines=lines, label="Скачать")
        return self._job("Подбираю стабильный выпуск…", prepare, cancellable=True)
