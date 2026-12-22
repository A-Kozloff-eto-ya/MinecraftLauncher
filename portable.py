"""Portable Windows package and personal library export."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from build_profiles import game_files, is_link
from launcher_core import LauncherError, write_json
from launcher_version import VERSION
from operation import checked_chunks, checkpoint, finish_operation

APP = "MinecraftLauncher.exe"
MARKER = "portable.flag"
ARCHIVE = "MinecraftLauncher-Portable.zip"
PROGRAM = (APP, "_internal", MARKER)
COPY_NAME = "MinecraftLauncher-Portable"


def portable_root():
    if getattr(sys, "frozen", False):
        root = Path(sys.executable).parent
        if (root / MARKER).is_file():
            return root
    return None


def check_writable(root):
    data = root / "data"
    data.mkdir(exist_ok=True)
    if is_link(data):
        raise OSError("Папка data не должна быть ссылкой.")
    for folder in (root, data):
        with tempfile.TemporaryFile(dir=folder):
            pass


def java_settings(settings, base, *, loading=False, exporting=False):
    """Keep local Java paths relocatable on disk and absolute in the UI and game."""
    def convert(value):
        if not value:
            return ""
        path = Path(value)
        if loading:
            if not path.is_absolute():
                if path.drive or path.root or ".." in path.parts:
                    return ""
                path = base / path
            return str(path) if path.is_file() else ""
        if path.is_relative_to(base) and ".." not in path.parts:
            return path.relative_to(base).as_posix()
        return "" if exporting else value

    return dict(settings, java_path=convert(settings.get("java_path")),
                build_java={key: convert(value) for key, value in settings.get("build_java", {}).items()})


def program_files(app):
    for name in (APP, "_internal"):
        path = app / name
        if is_link(path):
            raise LauncherError("Файлы программы не должны быть ссылками.")
        if name == APP:
            yield path
        else:
            yield from game_files(path)


def build_zip(app, output):
    # Never package data, even when building from an already-used distribution.
    with tempfile.TemporaryDirectory(dir=output) as temp:
        stage = Path(temp) / ARCHIVE
        with ZipFile(stage, "w", ZIP_DEFLATED, compresslevel=6) as archive:
            archive.writestr(MARKER, VERSION)
            for path in program_files(app):
                archive.write(path, path.relative_to(app).as_posix())
        stage.replace(output / ARCHIVE)


def copy_sources(app, base, profiles):
    for path in program_files(app):
        yield path, path.relative_to(app)
    for name in ("game", "appearance", "versions.json", "loader-versions.json",
                 "neoforge-versions.json", "catalog-library.json"):
        source = base / name
        if not source.exists():
            continue
        if is_link(source):
            raise LauncherError(f"В данных обнаружена ссылка: {name}")
        for path in game_files(source) if source.is_dir() else [source]:
            yield path, Path("data") / path.relative_to(base)
    for profile in profiles:
        source = profile.directory
        if is_link(source) or not source.resolve().is_relative_to((base / "profiles").resolve()):
            raise LauncherError("Недопустимый путь к сборке.")
        for path in game_files(source):
            relative = path.relative_to(source)
            if relative.parts[0].lower() not in {"logs", "crash-reports", "stdout.log"}:
                yield path, Path("data/profiles") / profile.id / relative


def create_copy(app, base, settings, profiles, parent, callbacks):
    parent = parent.resolve(strict=True)
    target = parent / COPY_NAME
    if parent.is_relative_to(app.resolve()) or parent.is_relative_to(base.resolve()):
        raise LauncherError("Выбери папку за пределами лаунчера и его данных.")
    if os.path.lexists(target):
        raise LauncherError(f"Папка {COPY_NAME} уже существует. Выбери другое расположение.")
    ids = {p.id for p in profiles}
    prefs = java_settings(settings, base, exporting=True)
    prefs["build_java"] = {k: v for k, v in prefs["build_java"].items() if k in ids}
    prefs["recent_builds"] = [key for key in prefs.get("recent_builds", []) if key in ids]
    if prefs.get("selected_build") not in ids:
        prefs["selected_build"] = profiles[0].id if profiles else None
    files = list(copy_sources(app, base, profiles))
    total = 0
    for path, _ in files:
        checkpoint()
        total += path.stat().st_size
    if shutil.disk_usage(parent).free < total + 1024**2:
        raise LauncherError(f"Недостаточно места. Для копии потребуется около {total / 1024**3:.2f} ГБ.")
    callbacks["setMax"](total)
    copied = 0
    with tempfile.TemporaryDirectory(prefix=".portable-", dir=parent) as temp:
        stage = Path(temp) / COPY_NAME
        for path, relative in files:
            checkpoint()
            destination = stage / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            callbacks["setStatus"](f"Копирую {path.name}")
            with path.open("rb") as source, destination.open("xb") as output:
                for block in checked_chunks(source, 1024 * 1024):
                    output.write(block)
                    copied += len(block)
                    callbacks["setProgress"](copied)
        (stage / MARKER).write_text(VERSION, encoding="ascii")
        write_json(stage / "data/settings.json", prefs)
        finish_operation()
        stage.rename(target)
    return str(target)


if __name__ == "__main__":
    build_zip(Path(sys.argv[1]), Path(sys.argv[2]))
