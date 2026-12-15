"""Local world snapshots. Restores always create a new save."""
import hashlib
import json
import logging
import time
import os
import re
import shutil
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4
import zlib
from zipfile import ZipFile, BadZipFile, ZIP_DEFLATED

from build_profiles import is_link
from launcher_core import LauncherError, safe_filename
from operation import checked_chunks, checkpoint, copy_stream, finish_operation, zip_file
from worlds import World, level_fields, read_world, world_compatibility


ARCHIVE_ERRORS = (OSError, RuntimeError, BadZipFile, zlib.error, EOFError, KeyError, ValueError, LauncherError)


def plain(path):
    if path.is_symlink() or (path.exists() and is_link(path)):
        raise LauncherError("Папка или файл является ссылкой.")
    return path


def find_world(profile, folder):
    saves = plain(profile.directory / "saves")
    return read_world(saves / safe_filename(folder))


def signature(root):
    files = []
    digest = hashlib.sha256()
    size = 0

    def fail(error):
        raise error

    for current, dirs, names in os.walk(plain(root), onerror=fail):
        dirs.sort()
        for directory in dirs:
            plain(Path(current) / directory)
        for name in sorted(names):
            checkpoint()
            if name == "session.lock" and Path(current) == root:
                continue
            path = plain(Path(current) / name)
            stat = path.stat()
            files.append(path)
            digest.update(repr((path.relative_to(root).as_posix(), stat.st_size, stat.st_mtime_ns)).encode())
            size += stat.st_size
    return files, size, digest.hexdigest()


def content_index(archive):
    """Bind all paths to their sizes and CRCs, independent of ZIP order or compression."""
    digest = hashlib.sha256()
    for item in sorted(archive.infolist(), key=lambda entry: entry.filename):
        checkpoint()
        if item.filename != "world.json":
            digest.update(item.filename.encode("utf-8") + b"\0")
            digest.update(item.file_size.to_bytes(8, "big"))
            digest.update(item.CRC.to_bytes(4, "big"))
    return digest.hexdigest()


def matches_world(archive_path, root, files):
    """A matching timestamp only selects a candidate. Compare the actual bytes before reuse."""
    try:
        with ZipFile(archive_path) as archive:
            WorldBackups.checked_info(archive)
            if len(archive.infolist()) != len(files) + 1:
                return False
            entries = {item.filename: item for item, _ in WorldBackups.members(archive)}
            for path in files:
                checkpoint()
                entry = entries["save/" + path.relative_to(root).as_posix()]
                if path.stat().st_size != entry.file_size:
                    return False
                with path.open("rb") as current, archive.open(entry) as saved:
                    for chunk in checked_chunks(current):
                        if chunk != saved.read(len(chunk)):
                            return False
                    if saved.read(1):
                        return False
            return True
    except ARCHIVE_ERRORS:
        return False


def retention_policy(value):
    limits = {"count": 1000, "days": 3650, "mib": 1048576}
    if not isinstance(value, dict) or set(value) != set(limits) or any(
            type(value[k]) is not int or not 0 <= value[k] <= limit for k, limit in limits.items()):
        raise LauncherError("Укажи целые неотрицательные значения в пределах лимитов.")
    return value.copy()


class WorldBackups:
    def __init__(self, base):
        self.root = base / "world-backups"
        self.policy = {"count": 0, "days": 0, "mib": 0}

    @staticmethod
    def members(archive):
        """Use the same file layout checks for inspection and extraction."""
        seen = set()
        for item in archive.infolist():
            checkpoint()
            name = item.filename
            if name.casefold() in seen:
                raise LauncherError("В архиве мира есть повторяющиеся пути.")
            seen.add(name.casefold())
            if name == "world.json":
                continue
            prefix, *parts = name.split("/")
            if prefix != "save" or not parts or any(part in ("", ".", "..") for part in parts):
                raise LauncherError("Повреждён путь в архиве мира.")
            yield item, Path(*(safe_filename(part) for part in parts))

    def verify(self, key, *, game=None, profile=None, folder=None):
        try:
            with ZipFile(self.path(key)) as archive:
                meta = self.checked_info(archive)
                with archive.open("save/level.dat") as source:
                    fields = level_fields(source)
                if profile is not None:
                    if (meta["profile"], meta["folder"]) != (profile.id, folder):
                        raise LauncherError("Копия относится к другому миру.")
                    saved = World(profile.directory / "saves" / folder, meta["title"],
                                  fields.get(("Data", "Version", "Name")), fields.get(("Data", "DataVersion")), 0)
                    state, message = world_compatibility(game, profile, saved)
                    if state == "block":
                        raise LauncherError(message)
                for item, _ in self.members(archive):
                    if item.filename != "save/level.dat":
                        with archive.open(item) as source:
                            # Reading to EOF checks the CRC and allows cancellation between chunks.
                            for _ in checked_chunks(source):
                                pass
                return "contentIndex" in meta
        except LauncherError:
            raise
        except ARCHIVE_ERRORS as exc:
            raise LauncherError("Не удалось проверить архив мира. Выбери другую копию.") from exc

    def recovery(self, game, profile, folder, preferred=None):
        rows = [r for r in self.list() if (r.get("profile"), r.get("folder")) == (profile.id, folder)]
        # Prefer complete indexed archives. Keep legacy copies as a last resort.
        rows.sort(key=lambda r: ("contentIndex" not in r, r["key"] != preferred))
        for row in rows:
            checkpoint()
            try:
                self.verify(row["key"], game=game, profile=profile, folder=folder)
            except LauncherError:
                continue
            return dict(row, fallback=bool(preferred and row["key"] != preferred))
        raise LauncherError("Для этого мира нет исправной совместимой копии. Исходная папка осталась без изменений.")

    def candidates(self, policy):
        """Keep manual archives and at least one valid automatic copy of each world."""
        policy = retention_policy(policy)
        if not any(policy.values()):
            return []
        rows = [r for r in self.list() if not r.get("broken") and r.get("reason") != "Вручную"]
        limit = policy["mib"] * 1024**2
        total = sum(r["size"] for r in rows)
        now = time.time()
        groups = {}
        for row in rows:
            groups.setdefault((row["profile"], row["folder"]), []).append(row)
        expired, optional = [], []
        for items in groups.values():
            if len(items) < 2:
                continue
            for index, row in enumerate(items[1:], 2):
                if ((policy["count"] and index > policy["count"])
                        or (policy["days"] and now - row["date"] > policy["days"] * 86400)):
                    expired.append(row)
                    total -= row["size"]
                else:
                    optional.append(row)
        if limit:
            for row in sorted(optional, key=lambda x: x["date"]):
                if total <= limit:
                    break
                expired.append(row)
                total -= row["size"]
        # A readable index alone does not guarantee a usable latest save.
        valid = {}
        result = []
        for row in expired:
            group = row["profile"], row["folder"]
            if group not in valid:
                try:
                    valid[group] = self.verify(groups[group][0]["key"])
                except LauncherError:
                    valid[group] = False
            if valid[group]:
                result.append(row)
        return result

    def prune(self, keep=()):
        for row in self.candidates(self.policy):
            checkpoint()
            if row["key"] in keep:
                continue
            try:
                path = self.path(row["key"])
                if path.stat().st_mtime_ns == row["modified"] and path.stat().st_size == row["size"]:
                    path.unlink()
            except OSError:
                logging.exception("Could not remove expired backup %s", row["key"])

    def path(self, key):
        if not re.fullmatch(r"[a-f0-9]{32}", key):
            raise LauncherError("Копия не найдена.")
        return plain(plain(self.root) / (key + ".zip"))

    @staticmethod
    def info(archive):
        if archive.getinfo("world.json").file_size > 65536:
            raise LauncherError("Некорректное описание копии.")
        data = json.loads(archive.read("world.json"))
        if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in
                ("profile", "build", "title", "folder", "signature", "reason")):
            raise LauncherError("Повреждено описание копии.")
        return data

    @classmethod
    def checked_info(cls, archive):
        meta = cls.info(archive)
        if "contentIndex" in meta and meta["contentIndex"] != content_index(archive):
            raise LauncherError("Состав копии мира изменился. В архиве отсутствуют или изменены файлы.")
        return meta

    def list(self):
        rows = []
        for path in plain(self.root).glob("*.zip"):
            checkpoint()
            if not re.fullmatch(r"[a-f0-9]{32}", path.stem):
                continue
            try:
                with ZipFile(plain(path)) as archive:
                    row = self.info(archive)
                stat = path.stat()
                rows.append(dict(row, key=path.stem, size=stat.st_size, date=int(stat.st_mtime), modified=stat.st_mtime_ns))
            except ARCHIVE_ERRORS:
                rows.append(dict(key=path.stem, broken=True, date=0, title=path.name))
        return sorted(rows, key=lambda row: -row.get("modified", 0))

    def save(self, profile, world, reason, status, previous=(), *, defer_cleanup=False, verify=False):
        source = plain(world.directory)
        status("Проверяю мир «" + world.title + "»…")
        files, total, stamp = signature(source)
        if "level.dat" not in {p.relative_to(source).as_posix() for p in files}:
            raise LauncherError("Нет level.dat. Создание копии остановлено.")
        for row in previous:
            if "contentIndex" not in row:
                continue
            if (row.get("profile"), row.get("folder"), row.get("signature")) == (profile.id, source.name, stamp):
                path = self.path(row["key"])
                if not path.is_file() or path.stat().st_mtime_ns != row["modified"]:
                    continue
                if not matches_world(path, source, files):
                    continue
                if stamp != signature(source)[2]:
                    raise LauncherError("Мир изменился во время проверки. Закрой игру и повтори.")
                # A reverted save may match an older archive. Keep it as the latest.
                if reason != "Вручную" and row.get("reason") != "Вручную" and any(self.policy.values()):
                    os.utime(path, None)
                return row["key"]
        plain(self.root).mkdir(exist_ok=True, parents=True)
        if shutil.disk_usage(self.root).free < total + 1024**2:
            raise LauncherError("Для резервной копии мира не хватает места.")
        key = uuid4().hex
        meta = dict(profile=profile.id, build=profile.name, folder=source.name, title=world.title[:512],
                    version=world.version, signature=stamp, reason=reason)
        status("Сохраняю копию мира «" + world.title + "»…")
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            stage = Path(tmp) / "backup.zip"
            with ZipFile(stage, "w", ZIP_DEFLATED, compresslevel=1) as archive:
                for path in files:
                    zip_file(archive, path, "save/" + path.relative_to(source).as_posix())
                meta["contentIndex"] = content_index(archive)
                archive.writestr("world.json", json.dumps(meta))
            if verify and not matches_world(stage, source, files):
                raise LauncherError("Не удалось подтвердить содержимое копии мира. Операция остановлена.")
            if stamp != signature(source)[2]:
                raise LauncherError("Мир изменился во время копирования. Закрой игру и повтори.")
            if reason == "Вручную":
                finish_operation()
            else:
                checkpoint()
            stage.rename(self.path(key))
        if reason != "Вручную" and not defer_cleanup:
            self.prune({key})
        return key

    def protect(self, profile, status, reason="Перед изменением модов", *, purge=False):
        saves = plain(profile.directory / "saves")
        try:
            mode = saves.stat().st_mode
        except FileNotFoundError:
            return
        if not stat.S_ISDIR(mode):
            raise LauncherError("Не удалось открыть папку saves. Проверь файлы сборки.")
        previous = self.list()
        known = {row["key"] for row in previous}
        protected = set()
        for path in saves.iterdir():
            checkpoint()
            if not stat.S_ISDIR(plain(path).stat().st_mode):
                continue
            if not (path / "level.dat").is_file():
                if purge and any(path.iterdir()):
                    raise LauncherError(f"В saves/{path.name} есть файлы, но нет level.dat. "
                                        "Восстанови сборку из корзины и сохрани эту папку отдельно.")
                continue
            try:
                world = read_world(path, strict=purge)
            except LauncherError as exc:
                if purge:
                    raise LauncherError(f"{exc} Восстанови сборку из корзины и проверь мир.") from exc
                raise
            protected.add(self.save(profile, world, reason, status, previous, defer_cleanup=True, verify=purge))
        # A later world may still need a snapshot from the original index.
        if protected - known:
            self.prune(protected)

    def restore(self, game, profile, key, name):
        with self.publish_world(game, profile, key, name):
            return name

    @contextmanager
    def publish_world(self, game, profile, key, name):
        """Publish only after extraction. Roll back if starting the process fails."""
        saves = plain(profile.directory / "saves")
        target = saves / safe_filename(name)
        if target.exists() or target.is_symlink():
            raise LauncherError("Такая папка мира уже есть. Укажи другое имя.")
        saves.mkdir(exist_ok=True)
        with ZipFile(self.path(key)) as archive, tempfile.TemporaryDirectory(
                dir=profile.directory, prefix=".world-", ignore_cleanup_errors=True) as tmp:
            self.checked_info(archive)
            stage = Path(tmp) / "world"
            if sum(item.file_size for item in archive.infolist()) > shutil.disk_usage(saves).free:
                raise LauncherError("Недостаточно места для восстановления мира.")
            for item, relative in self.members(archive):
                path = stage / relative
                if not path.resolve().is_relative_to(stage.resolve()):
                    raise LauncherError("Недопустимый путь в архиве мира.")
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as source, path.open("xb") as out:
                    copy_stream(source, out)
            state, message = world_compatibility(game, profile, read_world(stage, strict=True))
            if state == "block":
                raise LauncherError(message)
            finish_operation()
            identity = stage.stat()
            stage.rename(target)
            try:
                yield
            except Exception:
                # Never remove a replacement or a world already opened by another client.
                try:
                    if (os.path.samestat(identity, plain(target).stat())
                            and not (target / "session.lock").exists()
                            and matches_world(self.path(key), target, signature(target)[0])):
                        target.rename(stage)
                except (OSError, LauncherError):
                    logging.exception("Could not roll back unpublished world %s", name)
                raise
