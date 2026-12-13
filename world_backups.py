"""Local world snapshots. Restores always create a new save."""
import hashlib
import json
import logging
import time
import os
import re
import shutil
import tempfile
from pathlib import Path
from uuid import uuid4
import zlib
from zipfile import ZipFile, BadZipFile, ZIP_DEFLATED

from build_profiles import is_link
from launcher_core import LauncherError, safe_filename
from operation import checkpoint, copy_stream, finish_operation, zip_file
from worlds import read_world, world_compatibility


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
            if name == "session.lock":
                continue
            path = plain(Path(current) / name)
            stat = path.stat()
            files.append(path)
            digest.update(repr((path.relative_to(root).as_posix(), stat.st_size, stat.st_mtime_ns)).encode())
            size += stat.st_size
    return files, size, digest.hexdigest()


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
                    with ZipFile(self.path(groups[group][0]["key"])) as archive:
                        valid[group] = "save/level.dat" in archive.namelist() and archive.testzip() is None
                except (OSError, RuntimeError, BadZipFile, zlib.error, EOFError):
                    valid[group] = False
            if valid[group]:
                result.append(row)
        return result

    def prune(self):
        for row in self.candidates(self.policy):
            checkpoint()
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
            except (BadZipFile, OSError, ValueError, KeyError, LauncherError, RuntimeError, zlib.error, EOFError):
                rows.append(dict(key=path.stem, broken=True, date=0, title=path.name))
        return sorted(rows, key=lambda row: -row.get("modified", 0))

    def save(self, profile, world, reason, status, previous=(), *, defer_cleanup=False):
        source = plain(world.directory)
        status("Проверяю мир «" + world.title + "»…")
        files, total, stamp = signature(source)
        if "level.dat" not in {p.relative_to(source).as_posix() for p in files}:
            raise LauncherError("Нет level.dat. Создание копии остановлено.")
        for row in previous:
            if (row.get("profile"), row.get("folder"), row.get("signature")) == (profile.id, source.name, stamp):
                path = self.path(row["key"])
                if not path.is_file() or path.stat().st_mtime_ns != row["modified"]:
                    continue
                if reason == "Перед очисткой корзины":
                    # Never rely on a damaged duplicate when purging the original.
                    try:
                        with ZipFile(self.path(row["key"])) as saved:
                            if saved.testzip() is not None or "save/level.dat" not in saved.namelist():
                                continue
                    except (OSError, BadZipFile, RuntimeError, zlib.error, EOFError):
                        continue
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
                archive.writestr("world.json", json.dumps(meta))
                for path in files:
                    zip_file(archive, path, "save/" + path.relative_to(source).as_posix())
            if stamp != signature(source)[2]:
                raise LauncherError("Мир изменился во время копирования. Закрой игру и повтори.")
            checkpoint()
            stage.rename(self.path(key))
        if reason != "Вручную" and not defer_cleanup:
            self.prune()
        return key

    def protect(self, profile, status, reason="Перед изменением модов"):
        saves = plain(profile.directory / "saves")
        if not saves.is_dir():
            return
        previous = self.list()
        known = {row["key"] for row in previous}
        created = False
        for path in saves.iterdir():
            if plain(path).is_dir() and (path / "level.dat").exists():
                key = self.save(profile, read_world(path), reason, status, previous, defer_cleanup=True)
                created |= key not in known
        # A later world may still need a snapshot from the original index.
        if created:
            self.prune()

    def restore(self, game, profile, key, name):
        saves = plain(profile.directory / "saves")
        target = saves / safe_filename(name)
        if target.exists() or target.is_symlink():
            raise LauncherError("Такая папка мира уже есть. Укажи другое имя.")
        saves.mkdir(exist_ok=True)
        with ZipFile(self.path(key)) as archive, tempfile.TemporaryDirectory(
                dir=profile.directory, prefix=".world-") as tmp:
            self.info(archive)
            stage = Path(tmp) / "world"
            if sum(item.file_size for item in archive.infolist()) > shutil.disk_usage(saves).free:
                raise LauncherError("Недостаточно места для восстановления мира.")
            for item in archive.infolist():
                checkpoint()
                if item.filename == "world.json":
                    continue
                prefix, *parts = item.filename.split("/")
                if prefix != "save" or not parts or any(part in ("", ".", "..") for part in parts):
                    raise LauncherError("Повреждён путь в архиве мира.")
                path = stage.joinpath(*(safe_filename(part) for part in parts))
                if not path.resolve().is_relative_to(stage.resolve()):
                    raise LauncherError("Недопустимый путь в архиве мира.")
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as source, path.open("xb") as out:
                    copy_stream(source, out)
            state, message = world_compatibility(game, profile, read_world(stage))
            if state == "block":
                raise LauncherError(message)
            finish_operation()
            stage.rename(target)
        return name
