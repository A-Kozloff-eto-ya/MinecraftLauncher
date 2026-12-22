"""Local file browser for the desktop launcher."""
from __future__ import annotations

import os
import winreg
from ctypes import windll
from pathlib import Path

from launcher_core import LauncherError, safe_filename


FORMATS = {
    "portable": (),
    "cover": (".png", ".jpg", ".jpeg", ".webp"),
    "build_import": (".zip", ".mrpack"),
    "build_export": (".zip",),
    "mod_import": (".jar", ".zip", ".rar", ".7z"),
    "pack_import": (".zip",),
    "mod_export": (".zip",),
    "texture": (".png",),
    "java": (".exe",),
    "prefs_import": (".json",),
    "prefs_export": (".json",),
}
SAVE = {"build_export", "mod_export", "prefs_export"}


def downloads():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            path, _ = winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")
            return Path(os.path.expandvars(path))
    except OSError:
        return Path.home() / "Downloads"


def places(data):
    home = Path.home()
    result = [("Загрузки", downloads()), ("Домашняя папка", home), ("Данные лаунчера", data)]
    mask = windll.kernel32.GetLogicalDrives()
    result += [(f"{letter}:", Path(letter + ":\\")) for index, letter in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
               if mask & (1 << index)]
    return [{"name": name, "path": str(path)} for name, path in result]


def directory(raw):
    path = Path(os.path.expandvars(raw.strip().strip('"'))).expanduser() if raw else downloads()
    if not raw and not path.is_dir():
        path = Path.home()
    if not path.is_absolute():
        raise LauncherError("Укажи полный путь к папке.")
    if not path.is_dir():
        raise LauncherError("Папка не найдена или недоступна.")
    return path


def browse(purpose, raw=None):
    extensions = FORMATS.get(purpose)
    if extensions is None:
        raise LauncherError("Неизвестный тип файла.")
    path = directory(raw)
    entries = []
    try:
        with os.scandir(path) as iterator:
            for entry in iterator:
                try:
                    folder = entry.is_dir()
                    allowed = (entry.name.casefold() in {"java.exe", "javaw.exe"} if purpose == "java"
                               else Path(entry.name).suffix.casefold() in extensions)
                    if folder or (allowed and entry.is_file()):
                        entries.append({"name": entry.name, "path": entry.path, "folder": folder})
                except OSError:
                    continue
    except OSError as exc:
        raise LauncherError("Не удалось открыть папку.") from exc
    entries.sort(key=lambda item: (not item["folder"], item["name"].casefold()))
    return {"path": str(path), "parent": str(path.parent) if path != path.parent else None, "entries": entries}


def open_file(purpose, raw):
    path = Path(raw)
    if not path.is_absolute() or path.suffix.casefold() not in FORMATS[purpose] or not path.is_file():
        raise LauncherError("Выбери существующий файл подходящего формата.")
    return path


def save_target(purpose, raw, filename):
    if purpose not in SAVE:
        raise LauncherError("Этот файл нельзя сохранить.")
    name = safe_filename(filename.strip())
    suffix = FORMATS[purpose][0]
    if not name.casefold().endswith(suffix):
        name += suffix
    result = directory(raw) / name
    if result.is_dir():
        raise LauncherError("В этой папке уже есть каталог с таким именем.")
    return result


def destination(purpose, raw, overwrite):
    path = Path(raw)
    if not path.is_absolute() or purpose not in SAVE or path.suffix.casefold() not in FORMATS[purpose]:
        raise LauncherError("Укажи полный путь к файлу подходящего формата.")
    result = save_target(purpose, str(path.parent), path.name)
    if result.exists() and not overwrite:
        raise LauncherError("Файл уже существует. Подтверди замену или выбери другое имя.")
    return result
