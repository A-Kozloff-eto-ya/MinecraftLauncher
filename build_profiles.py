from __future__ import annotations

import hashlib
import logging
import metadata_store
import os
import shutil
import stat
import tempfile
import uuid
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

from launcher_core import LOADERS, LauncherError, Profile, read_json, safe_filename, write_json
from operation import checkpoint, copy_stream, finish_operation


BUILD_FILE = ".launcher-build.json"
PORTABLE_METADATA = {".launcher-mods.json", ".launcher-appearance.json", ".launcher-packs.json"}
GENERATED_DIRS = {"logs", "crash-reports", "quickplay", "screenshots", "customskinloader",
                  "natives", "libraries", "assets", "versions", "runtime", ".fabric", ".mixin.out"}
GENERATED_FILES = {"stdout.log", "debug.log", "usercache.json", "usernamecache.json", "launcher-build.json",
                   "modrinth.index.json"}


def is_link(path: Path) -> bool:
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def game_files(directory: Path):
    def fail(error):
        raise LauncherError(f"Не удалось прочитать папку {error.filename or directory}: {error}") from error

    for root, folders, files in os.walk(directory, onerror=fail):
        root = Path(root)
        for folder in folders:
            if is_link(root / folder):
                raise LauncherError(f"Папка содержит ссылку: {root / folder}")
        for name in files:
            checkpoint()
            path = root / name
            if is_link(path) or not path.is_file():
                raise LauncherError(f"Ожидался обычный файл: {path}")
            yield path


def content_path(path: Path, *, worlds=True, metadata=True):
    root = path.parts[0].casefold()
    if root in PORTABLE_METADATA:
        return metadata and len(path.parts) == 1
    return (not root.startswith((".launcher-", ".mod-import-", ".world-", "mod-download-", "mod-remove-"))
            and root not in GENERATED_DIRS and root not in GENERATED_FILES
            and (worlds or root != "saves"))


def content_files(directory: Path, worlds: bool):
    for path in directory.iterdir():
        checkpoint()
        if content_path(Path(path.name), worlds=worlds):
            if is_link(path):
                raise LauncherError(f"Профиль содержит ссылку: {path}")
            if path.is_file():
                yield path
            elif path.is_dir():
                yield from game_files(path)
            else:
                raise LauncherError(f"Не удалось прочитать файл сборки: {path}")


def copy_tree(source: Path, target: Path) -> None:
    if not source.is_dir() or is_link(source):
        raise LauncherError(f"Ожидалась обычная папка: {source}")
    target.mkdir(parents=True, exist_ok=True)
    for path in game_files(source):
        if path == source / "session.lock":
            continue
        destination = target / path.relative_to(source)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with path.open("rb") as src, destination.open("wb") as dst:
            copy_stream(src, dst)
        shutil.copystat(path, destination)


def remove_legacy_session(directory: Path) -> None:
    receipt = directory / ".launcher-friends-session.json"
    if receipt.is_file() and not is_link(receipt):
        session = read_json(receipt, None)
        if not isinstance(session, dict) or session.get("folder") not in {"mods", ".launcher-skin-mods"}:
            raise LauncherError(f"Не удалось прочитать старый журнал сетевой сессии: {receipt}")
        folder = directory / session["folder"]
        if folder.is_dir() and not is_link(folder):
            for name, digest in session["files"].items():
                path = folder / safe_filename(name)
                if path.suffix.casefold() == ".jar" and path.is_file() and not is_link(path):
                    with path.open("rb") as stream:
                        matched = hashlib.file_digest(stream, "sha256").hexdigest() == digest
                    if matched:
                        path.unlink()
        receipt.unlink()
    cache = directory / ".launcher-friends"
    if cache.is_dir() and not is_link(cache):
        shutil.rmtree(cache)


class BuildStore:
    def __init__(self, data_dir: Path):
        self.root = data_dir / "profiles"
        self.root.mkdir(parents=True, exist_ok=True)
        self.old_worlds = data_dir / "network-test"
        self.warnings = []

    def scan(self) -> list[Profile]:
        self.warnings.clear()
        result = {}

        def register(directory, legacy=None):
            try:
                try:
                    remove_legacy_session(directory)
                except (OSError, ValueError, TypeError, KeyError, LauncherError) as exc:
                    self.warn(directory, exc)
                build_path = directory / BUILD_FILE
                if build_path.is_file() and metadata_store.backup_path(build_path).is_file():
                    if message := metadata_store.recover(build_path):
                        self.warn(directory, message)
                data = read_json(build_path, None)
                if data is None and legacy:
                    version, loader = legacy
                    try:
                        receipt = read_json(directory / ".launcher-profile.json", {})
                    except (ValueError, RecursionError):
                        receipt = {}
                    if not isinstance(receipt, dict):
                        receipt = {}
                    profile = Profile(version, loader, directory, id=uuid.uuid4().hex,
                                      loader_version=receipt.get("loader_version"))
                    profile = replace(profile, name=f"Minecraft {profile.edition}")
                    self.save(profile)
                elif data is not None:
                    profile = self.from_metadata(directory, data)
                else:
                    return
                if profile.id in result:
                    raise LauncherError("Повторяющийся идентификатор сборки.")
                result[profile.id] = profile
            except (OSError, ValueError, TypeError, KeyError, RecursionError, LauncherError) as exc:
                self.warn(directory, exc)

        for path in sorted(self.root.iterdir()):
            if not path.is_dir() or is_link(path) or path.name.startswith("."):
                continue
            if (path / BUILD_FILE).is_file():
                register(path)
            else:
                for loader in LOADERS.values():
                    legacy = path / loader
                    if legacy.is_dir() and not is_link(legacy):
                        register(legacy, (path.name, loader))
        if self.old_worlds.is_dir() and not is_link(self.old_worlds):
            for path in self.old_worlds.iterdir():
                if path.is_dir() and not is_link(path):
                    try:
                        remove_legacy_session(path)
                    except (OSError, ValueError, TypeError, KeyError, LauncherError) as exc:
                        self.warn(path, exc)
        return sorted(result.values(), key=lambda profile: (profile.name.casefold(), profile.id))

    def warn(self, directory, error):
        logging.warning("Profile migration %s: %s", directory, error)
        self.warnings.append(f"{directory.name}: {error}")

    @staticmethod
    def build_name(name):
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
            raise LauncherError("Укажи название сборки длиной от 1 до 80 символов.")
        name = name.strip()
        if any(ord(char) < 32 for char in name):
            raise LauncherError("Название сборки содержит управляющие символы.")
        return name

    @staticmethod
    def metadata(profile: Profile) -> dict:
        return {key: getattr(profile, key) for key in
                ("id", "name", "version", "loader", "loader_version", "memory", "recent_world")}

    @classmethod
    def from_metadata(cls, directory: Path, data: dict) -> Profile:
        if not isinstance(data, dict) or not isinstance(data.get("id"), str):
            raise LauncherError("Повреждено описание сборки.")
        loader = data["loader"]
        if loader not in LOADERS.values():
            raise LauncherError(f"Неподдерживаемый загрузчик: {loader}")
        memory = data.get("memory")
        if memory is not None and (type(memory) is not int or not 1024 <= memory <= 32768):
            raise LauncherError("Укажи от 1024 до 32768 МБ памяти.")
        recent = data.get("recent_world")
        pinned = data.get("loader_version")
        return Profile(safe_filename(data["version"]), loader, directory, id=uuid.UUID(hex=data["id"]).hex,
                       name=cls.build_name(data["name"]), memory=memory,
                       loader_version=safe_filename(pinned) if pinned else None,
                       recent_world=safe_filename(recent) if recent else None)

    def save(self, profile: Profile) -> Profile:
        data = self.metadata(profile)
        self.from_metadata(profile.directory, data)
        write_json(profile.directory / BUILD_FILE, data)
        return profile

    @contextmanager
    def stage(self, **data):
        identifier = uuid.uuid4().hex
        destination = self.root / identifier
        with tempfile.TemporaryDirectory(prefix=".build-", dir=self.root) as tmp:
            incoming = Path(tmp) / "incoming"
            incoming.mkdir()
            profile = self.from_metadata(incoming, {**data, "id": identifier})
            yield profile, replace(profile, directory=destination)
            checkpoint()
            self.save(profile)
            finish_operation()
            incoming.rename(destination)

    def create(self, **data) -> Profile:
        with self.stage(**data) as (_, created):
            pass
        return created

    def copy(self, source: Profile, name: str, worlds: bool) -> Profile:
        data = {**self.metadata(source), "name": name, "recent_world": source.recent_world if worlds else None}
        with self.stage(**data) as (staged, created):
            for path in content_files(source.directory, worlds):
                target = staged.directory / path.relative_to(source.directory)
                target.parent.mkdir(parents=True, exist_ok=True)
                with path.open("rb") as stream, target.open("wb") as output:
                    copy_stream(stream, output)
                shutil.copystat(path, target)
            if source.receipt.is_file() and not is_link(source.receipt):
                shutil.copy2(source.receipt, staged.receipt)
        return created

    def delete(self, profile: Profile) -> None:
        directory = profile.directory
        if (is_link(directory) or not directory.resolve().is_relative_to(self.root.resolve())
                or directory.resolve() == self.root.resolve()
                or read_json(directory / BUILD_FILE, {}).get("id") != profile.id):
            raise LauncherError("Папка сборки не совпадает с сохранённым профилем.")
        trash = self.root / ".trash"
        trash.mkdir(exist_ok=True)
        if is_link(trash):
            raise LauncherError("Папка корзины не должна быть ссылкой.")
        deleted = trash / profile.id
        if deleted.exists():
            raise LauncherError("В корзине уже есть сборка с таким идентификатором.")
        directory.rename(deleted)

    def deleted_profiles(self):
        trash = self.root / ".trash"
        if not trash.is_dir() or is_link(trash):
            return {}
        deleted = {}
        for path in trash.iterdir():
            try:
                if not path.is_dir() or is_link(path) or is_link(path / BUILD_FILE):
                    continue
                profile = self.from_metadata(path, read_json(path / BUILD_FILE, {}))
                if path.name == profile.id:
                    deleted[profile.id] = profile
            except (OSError, ValueError, KeyError, TypeError, AttributeError, LauncherError) as exc:
                self.warn(path, exc)
        return deleted

    def from_trash(self, identifier, *, purge=False):
        profile = self.deleted_profiles().get(identifier)
        if not profile:
            raise LauncherError("Сборка не найдена в корзине.")
        if purge:
            shutil.rmtree(profile.directory)
            return
        target = self.root / profile.id
        if target.exists() or target.is_symlink():
            raise LauncherError("Невозможно восстановить сборку. Её папка уже существует.")
        profile.directory.rename(target)
        return replace(profile, directory=target)
