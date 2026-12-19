from __future__ import annotations

import gzip
import re
import struct
import tempfile
import zlib
from dataclasses import dataclass
from pathlib import Path

from build_profiles import copy_tree, is_link
from launcher_core import LauncherError, read_json, safe_filename


@dataclass(frozen=True)
class World:
    directory: Path
    title: str
    version: str | None
    data_version: int | None
    modified: float
    damaged: bool = False


class WorldMetadata:
    def __init__(self, stream):
        self.stream = stream
        self.remaining = 32 * 1024 * 1024
        self.fields = {}

    def read(self, size):
        if not 0 <= size <= self.remaining:
            raise ValueError("Размер метаданных сохранения превышает лимит.")
        data = self.stream.read(size)
        if len(data) != size:
            raise EOFError
        self.remaining -= size
        return data

    def number(self, kind):
        return struct.unpack(">" + kind, self.read(struct.calcsize(kind)))[0]

    def string(self):
        # Java's modified UTF-8 represents supplementary characters as two surrogate code units.
        data = self.read(self.number("H")).replace(b"\xc0\x80", b"\0")
        try:
            text = data.decode("utf-8", errors="surrogatepass")
        except UnicodeDecodeError:
            return data.decode("utf-8", errors="replace")
        if b"\xed" in data:
            return text.encode("utf-16-le", errors="surrogatepass").decode("utf-16-le", errors="replace")
        return text

    def compound(self, path=(), depth=0):
        if depth > 64:
            raise ValueError("Слишком глубоко вложенные поля.")
        while kind := self.number("B"):
            name = self.string()
            self.value(kind, (*path, name), depth + 1)

    def value(self, kind, path, depth):
        if depth > 64:
            raise ValueError("Слишком глубоко вложенные поля.")
        sizes = {1: 1, 2: 2, 3: 4, 4: 8, 5: 4, 6: 8}
        if kind in sizes:
            data = self.read(sizes[kind])
            if path == ("Data", "DataVersion") and kind == 3:
                self.fields[path] = struct.unpack(">i", data)[0]
            elif path in (("Data", "LastPlayed"), ("Data", "RandomSeed")) and kind == 4:
                # Early saves can predate LevelName and DataVersion.
                self.fields[path] = struct.unpack(">q", data)[0]
        elif kind in (7, 11, 12):
            self.read(self.number("i") * {7: 1, 11: 4, 12: 8}[kind])
        elif kind == 8:
            value = self.string()
            if path in (("Data", "LevelName"), ("Data", "Version", "Name")):
                self.fields[path] = value
        elif kind == 9:
            item_kind, count = self.number("B"), self.number("i")
            if not 0 <= count <= self.remaining or (item_kind == 0 and count):
                raise ValueError("Недопустимый список NBT.")
            if item_kind in sizes:
                self.read(count * sizes[item_kind])
            else:
                for _ in range(count):
                    self.value(item_kind, (*path, None), depth + 1)
        elif kind == 10:
            self.compound(path, depth)
        else:
            raise ValueError("Неизвестный тип NBT.")


def level_fields(source):
    """Read the whole NBT compound, including the gzip trailer, before trusting a save."""
    try:
        with gzip.GzipFile(fileobj=source, mode="rb") as stream:
            parser = WorldMetadata(stream)
            if parser.number("B") != 10:
                raise ValueError
            parser.string()
            parser.compound()
            if stream.read(1) or not parser.fields:
                raise ValueError
            return parser.fields
    except (OSError, EOFError, ValueError, zlib.error) as exc:
        raise LauncherError("Не удалось прочитать данные мира в level.dat.") from exc


def read_world(path: Path, *, strict=False) -> World:
    metadata = path / "level.dat"
    if not path.is_dir() or is_link(path) or not metadata.is_file() or is_link(metadata):
        raise LauncherError(f"В папке {path.name} нет level.dat сохранения Minecraft Java.")
    try:
        with metadata.open("rb") as source:
            fields = level_fields(source)
    except (OSError, LauncherError) as exc:
        if strict:
            raise LauncherError(f"Не удалось прочитать level.dat в папке «{path.name}».") from exc
        fields = {}
    return World(path, str(fields.get(("Data", "LevelName")) or path.name),
                 fields.get(("Data", "Version", "Name")), fields.get(("Data", "DataVersion")),
                 metadata.stat().st_mtime, damaged=not fields)


def saved_worlds(profile) -> list[World]:
    directory = profile.directory / "saves"
    if not directory.is_dir() or is_link(directory):
        return []
    worlds = []
    for path in directory.iterdir():
        try:
            if (path.is_dir() and not is_link(path) and not (path / "level.dat").exists()
                    and ((path / "level.dat_old").is_file() or (path / "region").is_dir())):
                worlds.append(World(path, path.name, None, None, path.stat().st_mtime, damaged=True))
                continue
            worlds.append(read_world(path))
        except (OSError, LauncherError):
            continue
    return sorted(worlds, key=lambda world: (-world.modified, world.title.casefold()))


def import_world(profile, world: World, name: str):
    name = safe_filename(name)
    directory = profile.directory / "saves"
    if directory.exists() and is_link(directory):
        raise LauncherError("Папка миров сборки является ссылкой.")
    directory.mkdir(exist_ok=True)
    destination = directory / name
    if any(item.name.casefold() == name.casefold() for item in directory.iterdir()):
        raise LauncherError(f"Папка мира {name} уже существует. Введи другое имя.")
    with tempfile.TemporaryDirectory(prefix=".world-", dir=profile.directory) as tmp:
        staged = Path(tmp) / name
        copy_tree(world.directory, staged)
        from operation import finish_operation
        finish_operation()
        staged.rename(destination)
    return destination


def world_compatibility(game, profile, world: World) -> tuple[str, str]:
    if world.damaged:
        return "block", "Не удалось прочитать level.dat. Выбери исправную резервную копию."
    target_data = game.world_version(profile) if world.data_version is not None else None
    if isinstance(world.data_version, int) and target_data is not None:
        comparison = (world.data_version > target_data) - (world.data_version < target_data)
    elif world.version == profile.version:
        return "ok", ""
    elif world.version and all(re.fullmatch(r"\d+(?:\.\d+){1,2}", item)
                               for item in (world.version, profile.version)):
        source, target = (tuple(map(int, item.split("."))) + (0,) * (2 - item.count("."))
                          for item in (world.version, profile.version))
        comparison = (source > target) - (source < target)
    else:
        return "warn", "Совместимость мира определить не удалось. При открытии Minecraft может изменить сохранение."
    label = world.version if world.version and world.version != profile.version else f"DataVersion {world.data_version}"
    if comparison > 0:
        return "block", f"Мир сохранён в более новой версии ({label}). Для Minecraft {profile.version} импорт заблокирован."
    if comparison < 0:
        return "warn", f"Мир сохранён в {label}. После открытия в Minecraft {profile.version} он может перестать работать в прежней версии."
    return "ok", ""


def recent_world(profile, *, quick_play: bool, log: Path | None = None, before=None) -> World | None:
    worlds = saved_worlds(profile)
    if quick_play:
        try:
            opened = read_json(profile.directory / "quickPlay" / "launcher-world.json", {})
        except (OSError, ValueError):
            opened = {}
        if isinstance(opened, list):
            opened = next((entry for entry in reversed(opened)
                           if isinstance(entry, dict) and entry.get("type") == "singleplayer"), {})
        if isinstance(opened, dict) and opened.get("type") == "singleplayer":
            identifier = opened.get("id") or opened.get("identifier")
            identified = next((world for world in worlds if world.directory.name == identifier), None)
            if identified is not None:
                return identified
    if log is not None and before is not None:
        try:
            with log.open("rb") as stream:
                stream.seek(max(0, log.stat().st_size - 1024 * 1024))
                content = stream.read().decode("utf-8", errors="replace")
            saved = set(re.findall(r"Saving chunks for level ['\u2018]ServerLevel\[(.+?)\]", content))
        except OSError:
            saved = set()
        return next((world for world in worlds if world.title in saved
                     and world.modified > before.get(world.directory.name, 0)), None)
    return None
