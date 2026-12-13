"""Local rollback copies for launcher metadata. Never include these in exports."""
import json
import logging
import os
import shutil
import tempfile
from pathlib import Path
from uuid import uuid4


def managed(path):
    return (path.name in {".launcher-build.json", ".launcher-profile.json", ".launcher-mods.json", "settings.json"}
            or path.name.startswith(".launcher-skin-") and path.suffix == ".json")


def valid(path, data):
    if not isinstance(data, dict):
        return False
    if path.name == ".launcher-build.json":
        return all(isinstance(data.get(key), str) and data[key] for key in ("id", "loader", "name", "version"))
    if path.name == "settings.json":
        return True
    if "-mods" in path.name:
        return all(isinstance(item, dict) and isinstance(item.get("filename"), str) and item["filename"]
                   and isinstance(item.get("requires", []), list) for item in data.values())
    return isinstance(data.get("launch_version"), str) and bool(data["launch_version"])


def backup_path(path):
    return path.with_name(".launcher-backup-" + path.name.lstrip("."))


def backup(path):
    """Keep the most recent successfully written state, including the first write."""
    if not managed(path):
        return
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, prefix=".launcher-backup-") as stream:
            temp = Path(stream.name)
        try:
            shutil.copyfile(path, temp)
            temp.replace(backup_path(path))
        finally:
            temp.unlink(missing_ok=True)
    except OSError:
        logging.warning("Could not back up %s", path, exc_info=True)


def linked(path):
    return bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400) or path.is_symlink()


def recover(path):
    """Only recover a damaged file. A missing file may have been deleted intentionally."""
    if not path.is_file() or not managed(path):
        return None
    if linked(path):
        return None
    try:
        if valid(path, json.loads(path.read_text(encoding="utf-8"))):
            return None
    except (ValueError, RecursionError):
        pass
    copy = backup_path(path)
    restored = False
    try:
        restored = copy.is_file() and not linked(copy) and valid(path, json.loads(copy.read_text(encoding="utf-8")))
    except (OSError, ValueError, RecursionError):
        logging.warning("Could not restore %s", path, exc_info=True)
    if not restored and path.name == ".launcher-build.json":
        return "Не удалось восстановить описание сборки."
    saved = path.with_name(f".launcher-damaged-{uuid4().hex}-{path.name.lstrip('.')}")
    shutil.copyfile(path, saved)
    if restored:
        copy.replace(path)
        backup(path)
    else:
        path.unlink()
    logging.warning("Damaged metadata retained at %s, restored=%s", saved, restored)
    return ("Восстановлена резервная копия " if restored else "Сохранён повреждённый файл ") + path.name + "."
