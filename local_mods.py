from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import tomllib
from uuid import uuid4
from dataclasses import dataclass, replace
from pathlib import Path
from zipfile import BadZipFile, ZipFile, is_zipfile

import rarfile

from build_archives import archive_path, zip_members
from build_profiles import is_link
from launcher_core import LauncherError, Modrinth, Profile, safe_filename
from operation import checked_chunks, checkpoint, finish_operation, publish_output, stream_digest, zip_file


MOD_SUFFIXES = {".jar", ".zip", ".rar", ".7z"}
MAX_JAR_BYTES = 512 * 1024**2
MAX_IMPORT_BYTES = 4 * 1024**3
MAX_IMPORT_ENTRIES = 4096


@dataclass(frozen=True)
class LocalMod:
    title: str
    version: str | None = None
    icon: bytes | None = None
    loaders: frozenset = frozenset()
    minecraft: str | list | None = None


def read_mod(path):
    try:
        with ZipFile(path) as jar:
            members = set(jar.NameToInfo)

            def read(name, limit=1024**2):
                info = jar.getinfo(name)
                return jar.read(info) if info.file_size <= limit else b""

            icon_name = None
            if "fabric.mod.json" in members:
                meta = json.loads(read("fabric.mod.json"), strict=False)
                loaders = {"fabric"}
                title = meta.get("name") or meta.get("id")
                version = meta.get("version")
                minecraft = meta.get("depends", {}).get("minecraft")
                icon_name = meta.get("icon")
                if isinstance(icon_name, dict):
                    icon_name = next(reversed(icon_name.values()), None)
            else:
                files = {"META-INF/mods.toml": "forge", "META-INF/neoforge.mods.toml": "neoforge"}
                loaders = {loader for name, loader in files.items() if name in members}
                if not loaders:
                    if "quilt.mod.json" in members:
                        return LocalMod(path.name, loaders=frozenset({"quilt"}))
                    if "mcmod.info" in members:
                        info = json.loads(read("mcmod.info"))
                        item = (info if isinstance(info, list) else info.get("modList", []))[0]
                        return LocalMod(item.get("name") or path.name, item.get("version"),
                                        loaders=frozenset({"forge"}), minecraft=item.get("mcversion"))
                    return LocalMod(path.name)
                source = next(name for name, loader in reversed(files.items()) if loader in loaders)
                meta = tomllib.loads(read(source).decode("utf-8"))
                principal = meta.get("mods", [{}])[0]
                title = principal.get("displayName") or principal.get("modId")
                version = principal.get("version")
                if version == '${file.jarVersion}' and "META-INF/MANIFEST.MF" in members:
                    manifest = read("META-INF/MANIFEST.MF").decode("utf-8", errors="replace")
                    match = re.search(r"^Implementation-Version: (.+)$", manifest, re.M)
                    version = match[1].strip() if match else None
                declared = meta.get("dependencies", {}).get(principal.get("modId"), [])
                minecraft = next((entry.get("versionRange") for entry in declared
                                  if entry.get("modId") == "minecraft"), None)
                icon_name = principal.get("logoFile")
            icon = read(icon_name, 4 * 1024**2) if isinstance(icon_name, str) and icon_name in members else None
            return LocalMod(str(title or path.name), version if isinstance(version, str) else None,
                            icon, frozenset(loaders), minecraft)
    except (OSError, EOFError, ValueError, IndexError, TypeError, KeyError, AttributeError, BadZipFile, RuntimeError):
        return LocalMod(path.name)


def matches_version(version: str, constraint):
    if isinstance(constraint, list):
        candidates = [matches_version(version, item) for item in constraint]
        return True if True in candidates else None if None in candidates else False
    if not isinstance(constraint, str) or not constraint.strip():
        return None
    constraint = constraint.strip()
    if constraint in {"*", "x"} or version == constraint:
        return True
    if "||" in constraint:
        return matches_version(version, constraint.split("||"))
    numeric = r"\d+(?:\.\d+){0,2}"

    def number(value):
        parts = tuple(map(int, value.split(".")))
        return (*parts, *([0] * (3 - len(parts))))

    if not re.fullmatch(numeric, version):
        return None
    target = number(version)
    if match := re.fullmatch(rf"([\[(])\s*({numeric})?\s*,\s*({numeric})?\s*([\])])", constraint):
        low, high = match[2], match[3]
        return ((not low or target > number(low) or (match[1] == "[" and target == number(low)))
                and (not high or target < number(high) or (match[4] == "]" and target == number(high))))
    if match := re.fullmatch(rf"\[({numeric})\]", constraint):
        return target == number(match[1])
    if match := re.fullmatch(r"(\d+(?:\.\d+){0,1})\.[xX*]", constraint):
        prefix = tuple(map(int, match[1].split(".")))
        return target[:len(prefix)] == prefix
    if match := re.fullmatch(rf"([~^])({numeric})", constraint):
        base = number(match[2])
        count = (1 if "." not in match[2] else 2) if match[1] == "~" else next(
            (index + 1 for index, value in enumerate(base) if value), 3)
        return target >= base and target[:count] == base[:count]
    terms = constraint.split()
    if terms and all(re.fullmatch(rf"(?:>=|<=|>|<|=)?{numeric}", term) for term in terms):
        compare = {"": lambda a, b: a == b, "=": lambda a, b: a == b, ">": lambda a, b: a > b,
                   "<": lambda a, b: a < b, ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b}
        for term in terms:
            match = re.fullmatch(rf"(>=|<=|>|<|=)?({numeric})", term)
            if not compare[match[1] or ""](target, number(match[2])):
                return False
        return True
    return None


def compatibility(profile, mod):
    if mod.loaders and profile.loader not in mod.loaders:
        return "block", f"Требуется загрузчик: {', '.join(sorted(mod.loaders))}."
    result = matches_version(profile.version, mod.minecraft)
    if result is False:
        return "block", f"Требуется Minecraft {mod.minecraft}."
    if result is True and mod.loaders:
        return "ok", ""
    return "warn", "Совместимость по версии игры или загрузчику не подтверждена."


def check_manifests(profile, incoming, *, preview=False, scan=False):
    if profile.mods_dir.exists() and is_link(profile.mods_dir):
        raise LauncherError("Папка модов является ссылкой.")
    if profile.loader == "fabric":
        from fabric_compat import FabricChecks
        return FabricChecks(profile, None).check_import(incoming, preview=preview, scan=scan)
    if profile.loader in ("forge", "neoforge"):
        from forge_compat import check_forge
        existing = {} if scan else {path.name: path for path in profile.mods_dir.glob("*.jar") if path.is_file()}
        return check_forge(profile, existing | incoming, incoming, preview)
    return {}


def check_mod_changes(profile, removed, added):
    """Block new dependency failures, while permitting repairs to an already broken pack."""
    if profile.loader not in ("fabric", "forge", "neoforge"):
        return
    directory = profile.mods_dir
    if directory.exists() and is_link(directory):
        raise LauncherError("Папка модов является ссылкой.")
    removed = {name.casefold() for name in removed if name.lower().endswith(".jar")}
    added = {name: path for name, path in added.items() if name.lower().endswith(".jar")}
    if not removed and not added:
        return
    before = {path.name: path for path in directory.iterdir()
              if path.suffix.casefold() == ".jar" and path.is_file()}
    after = {name: path for name, path in before.items() if name.casefold() not in removed} | added
    if not after:
        return
    from fabric_compat import FabricChecks
    from forge_compat import check_forge
    fabric = FabricChecks(profile, None)
    cache = {}

    def problems(files):
        result = {}
        if profile.loader == "fabric":
            fabric.check_import(files, preview=True, scan=True, violations=result)
        else:
            check_forge(profile, files, files, True, violations=result, cache=cache)
        return result

    proposed = problems(after)
    if proposed:
        existing = problems(before)
        for problem, message in proposed.items():
            if problem not in existing:
                raise LauncherError(message + " Изменение отменено. Проверь зависимости модов.")


class ModImport:
    def __init__(self, profile):
        self.profile = profile
        self.temp = tempfile.TemporaryDirectory(prefix=".mod-import-", dir=profile.directory)
        self.stage = Path(self.temp.name)
        self.entries = []
        self.total = 0
        self.seen = set()
        self.occupied_mods = None

    def close(self):
        self.temp.cleanup()

    def add(self, target, stream, status):
        if target.parts[0] == "mods" and target.suffix.casefold() == ".disabled":
            # Use a consistent spelling for new imports.
            target = target.with_suffix(".disabled")
        index = len(self.entries)
        if index >= MAX_IMPORT_ENTRIES:
            raise LauncherError("Импорт слишком большой. Раздели его на несколько операций.")
        name = target.as_posix()
        key = name.casefold().removesuffix(".disabled") if target.parts[0] == "mods" else name.casefold()
        if key in self.seen:
            self.entries.append(ImportEntry(target, None, "skip", "Файл повторяется в выбранных архивах."))
            return
        self.seen.add(key)
        status(f"Проверка {target.name}…")
        staged = self.stage / f"{index}{target.suffix}"
        size = 0
        with staged.open("wb") as file:
            for chunk in checked_chunks(stream):
                size += len(chunk)
                if size > MAX_JAR_BYTES or self.total + size > MAX_IMPORT_BYTES:
                    raise LauncherError("Импорт слишком большой. Раздели его на несколько операций.")
                file.write(chunk)
        self.total += size
        destination = self.profile.directory / target
        ensure_destination(self.profile.directory, target)
        original_digest = None
        if target.parts[0] == "mods":
            if self.occupied_mods is None:
                self.occupied_mods = {item.name.casefold().removesuffix(".disabled")
                                      for item in destination.parent.iterdir()} if destination.parent.is_dir() else set()
            if target.name.casefold().removesuffix(".disabled") in self.occupied_mods:
                state, reason = "skip", "Мод с таким именем уже есть."
            elif not is_zipfile(staged):
                state, reason = "block", "Повреждённый или некорректный JAR."
            else:
                state, reason = compatibility(self.profile, read_mod(staged))
        elif destination.is_file():
            with destination.open("rb") as old, staged.open("rb") as new:
                original_digest = stream_digest(old, "sha256")
                equal = original_digest == stream_digest(new, "sha256")
            state, reason = ("skip", "Совпадает с существующими настройками.") if equal else (
                "conflict", "Настройки в сборке отличаются.")
        else:
            state, reason = "ok", ""
        self.entries.append(ImportEntry(target, staged, state, reason, original_digest))

    def check_dependencies(self, entries, *, preview=False):
        incoming = {item.relative.name: item.staged for item in entries
                    if item.state in {"ok", "warn"} and item.relative.parts[0] == "mods"
                    and item.relative.suffix.casefold() == ".jar"}
        if not incoming:
            return
        issues = check_manifests(self.profile, incoming, preview=preview)
        # A local JAR may be named by a catalog exclusion even without a project ID.
        if self.profile.mods_receipt.is_file():
            from mod_versioning import catalog_conflicts
            installed = Modrinth().installed(self.profile)
            active = {key for key, entry in installed.items()
                      if (self.profile.mods_dir / entry["filename"]).is_file()}
            for conflict in catalog_conflicts(installed, active, (), (), added_files=incoming):
                if not preview:
                    raise conflict
                for name in conflict.files:
                    issues[name] = ("block", str(conflict))
        if preview:
            for index, entry in enumerate(entries):
                if entry.staged == incoming.get(entry.relative.name) and entry.relative.name in issues:
                    state, reason = issues[entry.relative.name]
                    entries[index] = replace(entry, state=state, reason=reason)

    def apply(self, selection):
        selected = [(entry, replace_file) for entry, replace_file in zip(self.entries, selection)
                    if replace_file and entry.state in {"ok", "warn", "conflict"}]
        moved = []
        try:
            self.check_dependencies([entry for entry, _ in selected])
            for index, (entry, _) in enumerate(selected):
                checkpoint()
                destination = self.profile.directory / entry.relative
                ensure_destination(self.profile.directory, entry.relative)
                destination.parent.mkdir(parents=True, exist_ok=True)
                backup = None
                if entry.relative.parts[0] == "mods":
                    counterpart = (destination.with_suffix("") if destination.suffix == ".disabled"
                                   else destination.with_name(destination.name + ".disabled"))
                    if counterpart.exists():
                        raise LauncherError(f"Файл {counterpart.name} появился после проверки. Повтори импорт.")
                if destination.exists():
                    if entry.state != "conflict":
                        raise LauncherError(f"Файл {entry.relative} появился после проверки.")
                    if entry.original_digest is not None:
                        with destination.open("rb") as source:
                            if stream_digest(source, "sha256") != entry.original_digest:
                                raise LauncherError(f"Файл {entry.relative} изменился после проверки. Импортируй его заново.")
                    backup = self.stage / f"backup-{index}"
                    destination.rename(backup)
                try:
                    entry.staged.rename(destination)
                except OSError:
                    if backup is not None:
                        try:
                            backup.rename(destination)
                        except FileExistsError:
                            backup.rename(destination.with_name(f"{destination.name}.backup-{uuid4().hex[:8]}"))
                    raise
                moved.append((destination, backup))
            finish_operation()
        except Exception:
            for destination, backup in reversed(moved):
                destination.unlink(missing_ok=True)
                if backup is not None:
                    backup.rename(destination)
            raise
        finally:
            self.close()
        return len(selected)


@dataclass(frozen=True)
class ImportEntry:
    relative: Path
    staged: Path | None
    state: str
    reason: str
    original_digest: str | None = None


def ensure_destination(root, relative):
    current = root
    for part in relative.parts:
        current = current / part
        try:
            if is_link(current):
                raise LauncherError(f"Путь импорта проходит через ссылку: {relative}")
        except FileNotFoundError:
            break


def candidates(paths):
    jars = [(member, path) for member, path in paths
            if path.name.casefold().removesuffix(".disabled").endswith(".jar") and "__MACOSX" not in path.parts]
    in_mods = [(member, path) for member, path in jars if "mods" in (part.casefold() for part in path.parts[:-1])]
    for member, path in in_mods or jars:
        yield member, Path("mods", path.name)
    for member, path in paths:
        parts = [part.casefold() for part in path.parts[:-1]]
        if "config" in parts and "__MACOSX" not in path.parts:
            yield member, Path("config", *path.parts[parts.index("config") + 1:])


def import_preview(profile: Profile, paths: list[Path], status) -> ModImport:
    if profile.loader == "vanilla":
        raise LauncherError("Для своих модов нужен Fabric, Forge или NeoForge.")
    if not paths or any(path.suffix.casefold() not in MOD_SUFFIXES for path in paths):
        raise LauncherError("Выбери файлы JAR или архивы ZIP, RAR, 7z.")
    plan = ModImport(profile)
    try:
        for path in paths:
            checkpoint()
            suffix = path.suffix.casefold()
            if suffix == ".jar":
                with path.open("rb") as stream:
                    plan.add(Path("mods", safe_filename(path.name)), stream, status)
            elif suffix == ".zip":
                with ZipFile(path) as archive:
                    for member, target in candidates(list(zip_members(archive))):
                        with archive.open(member) as stream:
                            plan.add(target, stream, status)
            elif suffix == ".rar":
                read_rar_entries(path, plan, status)
            else:
                read_tar_entries(path, plan, status)
        if not plan.entries:
            raise LauncherError("В выбранных файлах нет модов и настроек.")
        plan.check_dependencies(plan.entries, preview=True)
        return plan
    except Exception:
        plan.close()
        raise


def read_rar_entries(path, plan, status):
    rarfile.BSDTAR_TOOL = shutil.which("tar.exe") or "tar.exe"
    try:
        with rarfile.RarFile(path, errors="strict") as archive:
            if archive.needs_password():
                raise LauncherError(f"Архив {path.name} защищён паролем.")
            entries = []
            for member in archive.infolist():
                checkpoint()
                if member.is_symlink() or member.file_redir:
                    raise LauncherError(f"Архив {path.name} содержит ссылку: {member.filename}")
                if member.is_file():
                    entries.append((member, archive_path(member.filename)))
            for member, target in candidates(entries):
                if member.file_size > MAX_JAR_BYTES or plan.total + member.file_size > MAX_IMPORT_BYTES:
                    raise LauncherError(f"Файл {member.filename} превышает лимит импорта.")
                with archive.open(member) as stream:
                    plan.add(target, stream, status)
    except rarfile.Error as exc:
        raise LauncherError(f"Не удалось прочитать RAR {path.name}: {exc}") from exc


def read_tar_entries(path, plan, status):
    tar = shutil.which("tar.exe")
    if not tar:
        raise LauncherError("Для чтения 7z нужен системный Windows tar.exe.")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    deadline = time.monotonic() + 60
    with subprocess.Popen([tar, "-tf", str(path.resolve())], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          stdin=subprocess.DEVNULL, creationflags=flags) as listing:
        try:
            while True:
                checkpoint()
                try:
                    stdout, _ = listing.communicate(timeout=0.25)
                    break
                except subprocess.TimeoutExpired:
                    if time.monotonic() >= deadline:
                        raise LauncherError(f"Не удалось открыть список файлов {path.name} за 60 секунд.")
        except Exception:
            if listing.poll() is None:
                listing.kill()
            raise
    if listing.returncode:
        raise LauncherError(f"Не удалось прочитать архив {path.name}. Проверь, что он не повреждён и не защищён паролем.")
    try:
        names = stdout.decode("utf-8")
    except UnicodeDecodeError:
        names = stdout.decode("mbcs")
    entries = [(name, archive_path(name.removeprefix("./"))) for name in names.splitlines()
               if not name.endswith("/") and name not in {".", "./"}]
    for name, target in candidates(entries):
        with subprocess.Popen([tar, "-xOf", str(path.resolve()), "--no-recursion", "--", name],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              creationflags=flags) as process:
            try:
                plan.add(target, process.stdout, status)
                for _ in checked_chunks(process.stdout):
                    pass
                process.stdout.close()
                if process.wait(timeout=60):
                    raise LauncherError(f"Не удалось прочитать {name} из {path.name}.")
            except Exception:
                process.kill()
                raise

def export_mods(profile: Profile, names: list[str], destination: Path, status, *, overwrite=True) -> int:
    if not names:
        raise LauncherError("Отметь моды, которые хочешь сохранить.")
    if destination.suffix.casefold() != ".zip":
        raise LauncherError("Имя архива должно заканчиваться на .zip.")

    sources = []
    seen = set()
    for name in names:
        source = profile.mods_dir / safe_filename(name)
        if not name.casefold().removesuffix(".disabled").endswith(".jar") or not source.is_file() or is_link(source):
            raise LauncherError(f"Мод {name} исчез из профиля. Обнови список и повтори экспорт.")
        if source.name.casefold() not in seen:
            sources.append(source)
            seen.add(source.name.casefold())

    fd, filename = tempfile.mkstemp(prefix=".mods-export-", suffix=".tmp", dir=destination.parent)
    temp = Path(filename)
    try:
        with os.fdopen(fd, "w+b") as stream, ZipFile(stream, mode="w") as archive:
            for source in sources:
                status(f"В архив добавляется {source.name}…")
                zip_file(archive, source, f"mods/{source.name}")
        try:
            publish_output(temp, destination, overwrite=overwrite)
        except FileExistsError as exc:
            raise LauncherError("Файл появился после выбора пути. Подтверди замену или выбери другое имя.") from exc
    finally:
        temp.unlink(missing_ok=True)
    return len(sources)
