from __future__ import annotations

import hashlib
from collections import defaultdict, deque
from contextlib import nullcontext
import json
import logging
import os
import re
import shutil
import ssl
import subprocess
import tempfile
import uuid
import zipfile
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

import certifi
import minecraft_launcher_lib as minecraft
from game_io import limit_installer_io
import metadata_store
from operation import checked_chunks, checkpoint, finish_operation, transfer
from launcher_version import VERSION


VERSION_MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
MODRINTH_API = "https://api.modrinth.com/v2"
NEOFORGE_VERSIONS = "https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/neoforge"
MODRINTH_SORTS = {"relevance", "downloads", "follows", "newest", "updated"}
USER_AGENT = "MinecraftSoloLauncher-Windows/1.0"
LOADERS = {"Vanilla": "vanilla", "Fabric": "fabric", "Forge": "forge", "NeoForge": "neoforge"}
SERVER_ENVIRONMENTS = {"server_only", "server_only_client_optional", "dedicated_server_only"}
SPECIAL_FILENAMES = re.compile(r"[<>:\"/\\|?*\x00-\x1f]")
RESERVED_FILENAMES = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)", re.I)
TLS_CONTEXT = ssl.create_default_context(cafile=certifi.where())
TLS_CONTEXT.load_default_certs()


class LauncherError(Exception):
    pass


def display_mod_version(value, profile):
    """Hide repeated Minecraft/loader tags without rewriting the actual catalog version."""
    text = str(value)
    game = re.escape(profile.version)
    loader = re.escape(profile.loader)
    number = re.sub(rf"^mc{game}[-+_]", "", text, flags=re.I)
    if not re.match(r"^v?[0-9]", number):
        return text
    number = re.sub(rf"\+(?:mc)?{game}(?:[-_]{loader})?$", "", number, flags=re.I)
    return re.sub(rf"[-_]{loader}$", "", number, flags=re.I)


class ModVersionConflict(LauncherError):
    def __init__(self, project, version_id, found, exact=None, dependent=None, profile=None):
        self.project, self.version_id, self.exact = project, version_id, exact
        self.dependent_project = dependent.get("project_id") if dependent else None
        needed = (exact or {}).get("version_number")
        present = found["version"]
        host_version = dependent["version"] if dependent else None
        if profile:
            needed = display_mod_version(needed, profile) if needed else None
            present = display_mod_version(present, profile)
            host_version = display_mod_version(host_version, profile) if host_version else None
        requirement = f"версия {needed}" if needed else f"версия с ID {version_id}"
        if needed == present:
            requirement += f" (ID {version_id})"
            needed += f" (ID {version_id})"
            if found.get("version_id"):
                present += f" (ID {found['version_id']})"
        self.details = {"dependent": dependent["title"], "dependentVersion": host_version,
                        "dependency": found["title"], "required": needed or f"ID {version_id}", "selected": present} if dependent else None
        owner = (f"Для мода «{dependent['title']}», версия {host_version}, каталог закрепляет «{found['title']}» — {requirement}."
                 if dependent else f"Для «{found['title']}» в каталоге закреплена {requirement}.")
        super().__init__(f"{owner} В выбранном наборе — {present}.")


class ModFileConflict(LauncherError):
    """An incompatibility with known files and/or catalog projects in the plan."""

    def __init__(self, message, *, files=(), projects=()):
        super().__init__(message)
        self.files = tuple(dict.fromkeys(files))
        self.projects = tuple(dict.fromkeys(projects))


class ModDependencyUnavailable(LauncherError):
    def __init__(self, profile, project, title, dependent, update, beta=None, *, alpha=False):
        self.project, self.title, self.dependent, self.update, self.beta = project, title, dependent, update, beta
        owner = f"«{dependent['title']}» ({display_mod_version(dependent['version'], profile)})"
        if beta:
            number = display_mod_version(beta["version_number"], profile)
            problem = f"{owner} требует «{title}». Подходящая версия {number} для {profile.edition} помечена как бета."
        elif alpha:
            problem = f"{owner} требует «{title}». Для {profile.edition} есть только альфа-версии."
        else:
            problem = f"{owner} требует «{title}», но подходящего клиентского JAR для {profile.edition} нет."
        super().__init__(problem)


def safe_filename(name: str) -> str:
    if (not isinstance(name, str) or not name or name.endswith((".", " ")) or SPECIAL_FILENAMES.search(name)
            or RESERVED_FILENAMES.match(name)):
        raise LauncherError(f"Недопустимое имя файла: {name!r}")
    return name


def mod_filename(name: str) -> str:
    """Keep the original JAR name even when a mod was disabled outside the launcher."""
    suffix = ".disabled"
    return name[:-len(suffix)] if name.casefold().endswith(suffix) else name


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, filename = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    temp = Path(filename)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
        temp.replace(path)
        if metadata_store.managed(path) and metadata_store.valid(path, data):
            metadata_store.backup(path)
    finally:
        temp.unlink(missing_ok=True)


def get_url(url: str, *, timeout: float = 20, json_body=None):
    checkpoint()
    headers = {"User-Agent": USER_AGENT}
    data = None
    if json_body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(json_body).encode("utf-8")
    hostname = urlsplit(url).hostname
    error_source = "каталог" if hostname in {"api.modrinth.com", "cdn.modrinth.com"} else hostname
    try:
        return urlopen(Request(url, data=data, headers=headers), timeout=timeout, context=TLS_CONTEXT)
    except HTTPError as exc:
        if exc.code == 429:
            raise LauncherError("Слишком много запросов. Повтори попытку через минуту.") from exc
        raise LauncherError(f"Источник данных «{error_source}» вернул ошибку HTTP {exc.code}.") from exc
    except URLError as exc:
        if isinstance(exc.reason, ssl.SSLCertVerificationError):
            raise LauncherError(f"Не удалось проверить сертификат источника «{error_source}».") from exc
        raise LauncherError(f"Нет связи с источником «{error_source}». Проверь интернет.") from exc
    except TimeoutError as exc:
        raise LauncherError(f"Нет связи с источником «{error_source}». Проверь интернет.") from exc


def fetch_json(url: str, **params):
    if params:
        url += "?" + urlencode(params)
    with get_url(url) as response:
        result = json.load(response)
    checkpoint()
    return result


@dataclass(frozen=True)
class Profile:
    version: str
    loader: str
    directory: Path
    skin_runtime: bool = False
    id: str = ""
    name: str = ""
    loader_version: str | None = None
    memory: int | None = None
    recent_world: str | None = None

    def skin_runtimes(self):
        return tuple(replace(self, loader=loader, loader_version=None, skin_runtime=True)
                     for loader in ("fabric", "forge"))

    @property
    def edition(self) -> str:
        return f"{self.version} · {next(label for label, key in LOADERS.items() if key == self.loader)}"

    @property
    def mods_dir(self) -> Path:
        if self.skin_runtime and self.loader == "fabric":
            return self.directory / ".launcher-skin-mods"
        return self.directory / "mods"

    @property
    def receipt(self) -> Path:
        if self.skin_runtime:
            return self.directory / f".launcher-skin-{self.loader}.json"
        return self.directory / ".launcher-profile.json"

    @property
    def mods_receipt(self) -> Path:
        if self.skin_runtime:
            return self.directory / f".launcher-skin-mods-{self.loader}.json"
        return self.directory / ".launcher-mods.json"


def apply_game_defaults(profile: Profile) -> None:
    """Fill missing first-run settings without overriding player or modpack choices."""
    path = profile.directory / "options.txt"
    try:
        if path.is_symlink() or (path.exists() and not path.is_file()):
            return
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            data = b""
        keys = {line.partition(b":")[0].strip() for line in data.removeprefix(b"\xef\xbb\xbf").splitlines()
                if b":" in line}
        release = re.fullmatch(r"1\.(\d+)(?:\.(\d+))?", profile.version)
        old_version = tuple(map(int, release.groups("0"))) if release else None
        additions = []
        if b"lang" not in keys:
            additions.append(b"lang:ru_RU" if old_version and old_version < (11, 0) else b"lang:ru_ru")
        if b"onboardAccessibility" not in keys and (not old_version or old_version >= (19, 4)):
            additions.append(b"onboardAccessibility:false")
        if not additions:
            return
        newline = b"\r\n" if b"\r\n" in data else b"\n"
        if data and not data.endswith((b"\r", b"\n")):
            data += newline
        with tempfile.TemporaryDirectory(dir=profile.directory) as tmp:
            staged = Path(tmp) / "options.txt"
            staged.write_bytes(data + newline.join(additions) + newline)
            staged.replace(path)
    except OSError:
        # A read-only options file should not prevent Minecraft from starting.
        logging.warning("Could not set Minecraft defaults in %s", path, exc_info=True)


class Game:
    def __init__(self, data_dir: Path):
        limit_installer_io()
        self.data_dir = data_dir
        self.shared = data_dir / "game"
        self.catalog_file = data_dir / "versions.json"
        self.loader_catalog_file = data_dir / "loader-versions.json"
        self.neoforge_file = data_dir / "neoforge-versions.json"

    def cached_catalog(self) -> list[dict]:
        try:
            items = read_json(self.catalog_file, [])
        except (OSError, ValueError, RecursionError):
            return []
        if not isinstance(items, list):
            return []
        return [item for item in items if isinstance(item, dict) and isinstance(item.get("id"), str)
                and item["id"] and isinstance(item.get("type"), str)]

    def refresh_catalog(self) -> list[dict]:
        catalog = fetch_json(VERSION_MANIFEST)["versions"]
        write_json(self.catalog_file, catalog)
        return catalog

    @staticmethod
    def _version_lists(path):
        try:
            data = read_json(path, {})
        except (OSError, ValueError, RecursionError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {key: items for key, items in data.items() if isinstance(items, list)
                and all(isinstance(item, str) and item for item in items)}

    def loader_catalog(self) -> dict:
        return self._version_lists(self.loader_catalog_file)

    def refresh_loaders(self) -> tuple[dict, list[str]]:
        catalog = self.loader_catalog()
        failed = []
        for label, key in LOADERS.items():
            checkpoint()
            if key == "vanilla":
                continue
            try:
                catalog[key] = (list(self.neoforge_versions(refresh=True)) if key == "neoforge" else
                                minecraft.mod_loader.get_mod_loader(key).get_minecraft_versions(False))
            except Exception:
                checkpoint()
                failed.append(label)
        checkpoint()
        write_json(self.loader_catalog_file, catalog)
        return catalog, failed

    def neoforge_versions(self, *, refresh=False):
        if not refresh:
            versions = self._version_lists(self.neoforge_file)
            if versions:
                return versions
        versions = {}
        for value in fetch_json(NEOFORGE_VERSIONS)["versions"]:
            checkpoint()
            number, _, suffix = value.partition("-")
            parts = number.split(".")
            if not all(part.isdecimal() for part in parts) or suffix not in {"", "beta"}:
                continue
            if len(parts) == 4 and int(parts[0]) >= 26:
                game = ".".join(parts[:3]).removesuffix(".0")
            elif len(parts) == 3 and 20 <= int(parts[0]) < 26:
                game = f"1.{parts[0]}.{parts[1]}".removesuffix(".0")
            else:
                continue
            versions.setdefault(game, []).append(value)
        write_json(self.neoforge_file, versions)
        return versions

    def select_loader_version(self, version: str, loader: str) -> str | None:
        if loader == "vanilla":
            return None
        if loader == "neoforge":
            versions = self.neoforge_versions().get(version, [])
            if not versions:
                raise LauncherError(f"NeoForge не поддерживает Minecraft {version}.")
            return max(versions, key=lambda value: (
                "-" not in value, tuple(map(int, value.split("-")[0].split("."))),
            ))
        implementation = minecraft.mod_loader.get_mod_loader(loader)
        if loader == "forge":
            versions = implementation.get_loader_versions(version, False)
            stable = [item for item in versions if re.fullmatch(r"\d+(?:\.\d+)+", item)]
            if stable:
                return max(stable, key=lambda value: tuple(map(int, value.split("."))))
        try:
            return implementation.get_latest_loader_version(version)
        except minecraft.exceptions.UnsupportedVersion as exc:
            raise LauncherError(f"{implementation.get_name()} не поддерживает Minecraft {version}.") from exc

    def installed_version(self, profile: Profile) -> str | None:
        try:
            receipt = read_json(profile.receipt, {})
            if not isinstance(receipt, dict):
                return None
            target = receipt.get("launch_version")
            base = self.version_json(profile.version)
            if isinstance(target, str) and target and base.is_file() and base.with_suffix(".jar").is_file() and self.version_json(target).is_file():
                return target
        except (OSError, ValueError, LauncherError):
            return None
        return None

    def version_json(self, version: str) -> Path:
        safe_filename(version)
        return self.shared / "versions" / version / f"{version}.json"

    @staticmethod
    def supports_loader(profile: Profile) -> bool:
        return minecraft.mod_loader.get_mod_loader(profile.loader).is_minecraft_version_supported(profile.version)

    def install(self, profile: Profile, callbacks: dict, *, java_path="", repair=False) -> str:
        checkpoint()
        custom_java = self.custom_java(java_path)
        base_version = profile.version
        if repair:
            self.remove_damaged_downloads(profile)
        minecraft.install.install_minecraft_version(base_version, self.shared, callback=callbacks)
        checkpoint()
        launch_version = base_version
        loader_version = None
        if profile.loader != "vanilla":
            loader = minecraft.mod_loader.get_mod_loader(profile.loader)
            try:
                receipt = read_json(profile.receipt, {})
            except ValueError:
                receipt = {}
            if not isinstance(receipt, dict):
                receipt = {}
            loader_version = profile.loader_version or receipt.get("loader_version") or self.select_loader_version(base_version, profile.loader)
            runtime = read_json(self.version_json(base_version), {}).get("javaVersion", {}).get("component")
            java = custom_java
            if not java and runtime:
                java = minecraft.runtime.get_executable_path(runtime, self.shared)
            java = java or shutil.which("java")
            if not java:
                raise LauncherError("Для установки загрузчика выбери Java в общих настройках. Для старых версий обычно подходит Java 8.")
            callbacks["setStatus"](f"Установка {loader.get_name()} {loader_version}")
            for attempt in range(2):
                try:
                    if profile.loader == "neoforge":
                        # minecraft-launcher-lib 8.0 maps 26.x to 1.26.x. Use the same
                        # installer with the actual game/loader pair from NeoForge Maven.
                        from minecraft_launcher_lib.mod_loader._neoforge import Neoforge
                        if loader_version not in self.neoforge_versions().get(base_version, []):
                            if loader_version not in self.neoforge_versions(refresh=True).get(base_version, []):
                                raise LauncherError(f"NeoForge {loader_version} не подходит для Minecraft {base_version}.")
                        adapter = Neoforge()
                        adapter.install(base_version, str(self.shared), callbacks, str(java), loader_version)
                        launch_version = adapter.get_installed_version(base_version, loader_version)
                    else:
                        launch_version = loader.install(
                            base_version, self.shared, loader_version=loader_version, callback=callbacks, java=java,
                        )
                    break
                except minecraft.exceptions.InvalidChecksum:
                    if attempt:
                        raise
                    callbacks["setStatus"]("Контрольная сумма не совпала. Повторная загрузка файлов…")
            minecraft.install.install_minecraft_version(launch_version, self.shared, callback=callbacks)
            profile.mods_dir.mkdir(parents=True, exist_ok=True)
        checkpoint()
        write_json(profile.receipt, {"launch_version": launch_version, "loader_version": loader_version})
        return launch_version

    def remove_damaged_downloads(self, profile: Profile) -> None:
        metadata_store.recover(profile.receipt)
        metadata_store.recover(profile.mods_receipt)
        receipt = read_json(profile.receipt, {})
        target = receipt.get("launch_version") or profile.version
        official = next((item for item in self.cached_catalog() if item.get("id") == profile.version), {})
        base = self.version_json(profile.version)
        if official.get("sha1"):
            self.remove_bad_checksum(base, official)
        checked = set()
        for version in dict.fromkeys((profile.version, target)):
            path = self.version_json(version)
            try:
                metadata = read_json(path, {})
            except ValueError:
                path.unlink()
                continue
            client = metadata.get("downloads", {}).get("client", {})
            candidates = [(path.with_suffix(".jar"), client)]
            for library in metadata.get("libraries", []):
                downloads = library.get("downloads", {})
                for entry in [downloads.get("artifact", {}), *downloads.get("classifiers", {}).values()]:
                    if entry.get("path"):
                        candidates.append((self.shared / "libraries" / entry["path"], entry))
            index = metadata.get("assets")
            if index:
                index_path = self.shared / "assets" / "indexes" / f"{safe_filename(index)}.json"
                self.remove_bad_checksum(index_path, metadata.get("assetIndex", {}))
                try:
                    objects = read_json(index_path, {}).get("objects", {})
                except ValueError:
                    index_path.unlink()
                    objects = {}
                for value in {item["hash"] for item in objects.values()}:
                    if re.fullmatch(r"[a-f0-9]{40}", value):
                        candidates.append((self.shared / "assets" / "objects" / value[:2] / value, {"sha1": value}))
            for path, entry in candidates:
                key = (path, entry.get("sha1"))
                if key not in checked:
                    checked.add(key)
                    self.remove_bad_checksum(path, entry)

    def remove_bad_checksum(self, path: Path, entry: dict) -> None:
        checkpoint()
        if entry.get("sha1") and path.is_file() and path.resolve().is_relative_to(self.shared.resolve()):
            with path.open("rb") as stream:
                digest = hashlib.sha1()
                for chunk in checked_chunks(stream):
                    digest.update(chunk)
            if digest.hexdigest() != entry["sha1"]:
                path.unlink()

    @staticmethod
    def custom_java(value):
        if not value:
            return None
        path = Path(value)
        if not path.is_absolute() or path.name.casefold() not in {"java.exe", "javaw.exe"} or not path.is_file():
            raise LauncherError("Выбранная Java недоступна. Выбери java.exe или javaw.exe в настройках либо очисти путь для автоматического выбора.")
        return str(path)

    @staticmethod
    def validate_launch_settings(nickname: str, ram_mb: int) -> None:
        if not re.fullmatch(r"[A-Za-z0-9_]{3,16}", nickname):
            raise LauncherError("Ник должен содержать 3–16 латинских букв, цифр или знаков подчёркивания.")
        if not 1024 <= ram_mb <= 32768:
            raise LauncherError("Укажи от 1024 до 32768 МБ памяти.")

    def launch(self, profile: Profile, nickname: str, ram_mb: int, callbacks: dict, *,
               world: str | None = None, java_path="", world_copy=None):
        self.validate_launch_settings(nickname, ram_mb)
        custom_java = self.custom_java(java_path)
        version = self.installed_version(profile) or self.install(profile, callbacks, java_path=java_path)
        player_hash = hashlib.md5(f"OfflinePlayer:{nickname}".encode(), usedforsecurity=False).digest()
        options = {
            "username": nickname,
            "uuid": uuid.UUID(bytes=player_hash, version=3).hex,
            "token": "0",
            "gameDirectory": str(profile.directory),
            "launcherName": "MinecraftSoloLauncher",
            "launcherVersion": VERSION,
            "jvmArguments": [f"-Xmx{ram_mb}M"],
            "enableLoggingConfig": True,
        }
        if profile.skin_runtime and profile.loader == "fabric":
            options["jvmArguments"].append(f"-Dfabric.modsFolder={profile.mods_dir.resolve()}")
        quick_play = bool(world and self.quick_play_supported(profile))
        if world_copy is not None and not quick_play:
            raise LauncherError("Быстрый запуск копии мира недоступен.")
        if quick_play:
            (profile.directory / "quickPlay" / "launcher-world.json").unlink(missing_ok=True)
            options.update(quickPlayPath="quickPlay/launcher-world.json", quickPlaySingleplayer=world)
        if custom_java:
            options["executablePath"] = custom_java
        command = minecraft.command.get_minecraft_command(version, self.shared, options)
        if custom_java:
            command[0] = custom_java
        elif command[0] == "java":
            command[0] = shutil.which("java")
            if not command[0]:
                raise LauncherError("Для этой версии выбери Java в настройках. Для старых версий обычно подходит Java 8.")
        log_path = profile.directory / "stdout.log"
        if world_copy is not None:
            callbacks["setStatus"]("Создаю отдельную копию мира…")
        with world_copy if world_copy is not None else nullcontext():
            finish_operation()
            apply_game_defaults(profile)
            with log_path.open("wb") as log:
                process = subprocess.Popen(
                    command, cwd=profile.directory, stdout=log, stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
        self.last_launch = {"profile": profile.id, "java": str(command[0]), "loader": profile.loader, "version": version}
        return process, log_path, quick_play

    def quick_play_supported(self, profile: Profile) -> bool:
        try:
            arguments = read_json(self.version_json(profile.version), {}).get("arguments", {}).get("game", [])
            return any(rule.get("features", {}).get("is_quick_play_singleplayer")
                       for item in arguments if isinstance(item, dict) for rule in item.get("rules", []))
        except (OSError, ValueError, AttributeError, TypeError, RecursionError):
            # Damaged installation metadata must not prevent browsing or backing up saves.
            return False

    def world_version(self, profile: Profile) -> int | None:
        try:
            path = self.version_json(profile.version).with_suffix(".jar")
            stat = path.stat()
            return self._world_version(path, stat.st_mtime_ns, stat.st_size, stat.st_ino)
        except (OSError, KeyError, ValueError, TypeError, RecursionError, zipfile.BadZipFile):
            return None

    @staticmethod
    @lru_cache(maxsize=32)
    def _world_version(path, mtime_ns, size, inode):
        # Opening the client JAR once per save is expensive for large libraries.
        with zipfile.ZipFile(path) as client:
            data = json.loads(client.read("version.json"))
        return int(data["world_version"])


class Modrinth:
    def search(self, profile: Profile, query: str, offset: int, limit: int = 20, *, sort: str | None = None, category="") -> dict:
        self.require_loader(profile)
        facets = [
            ["project_type:mod"], [f"categories:{profile.loader}"], [f"versions:{profile.version}"],
        ]
        facets.extend([[f"environment!={item}"] for item in sorted(SERVER_ENVIRONMENTS)])
        return self.search_projects(facets, query, offset, limit, sort, category)

    @staticmethod
    def search_projects(facets, query, offset, limit, sort, category):
        if sort is not None and sort not in MODRINTH_SORTS:
            raise LauncherError("Неизвестный порядок сортировки.")
        if category:
            if not isinstance(category, str) or not re.fullmatch(r"[a-z0-9_+-]{1,48}", category):
                raise LauncherError("Неизвестная категория.")
            facets = [*facets, [f"categories:{category}"]]
        return fetch_json(
            f"{MODRINTH_API}/search", query=query, facets=json.dumps(facets), limit=limit,
            offset=offset, index=sort or ("relevance" if query else "downloads"),
        )

    @staticmethod
    def require_loader(profile: Profile) -> None:
        if profile.loader == "vanilla":
            raise LauncherError("Для модов выбери Fabric, Forge или NeoForge.")

    def compatible_version(self, profile: Profile, project_id: str, *, accept=None) -> dict:
        compatible = [item for item in self.project_versions(profile, project_id, changelog=False)
                      if accept is None or accept(item)]
        if not compatible:
            raise LauncherError(f"У проекта {project_id} нет клиентской сборки для {profile.version} / {profile.loader}.")
        return max(compatible, key=lambda item: (item.get("version_type") == "release", item["date_published"]))

    def project_versions(self, profile: Profile, project_id: str, *, changelog=True) -> list:
        versions = fetch_json(
            f"{MODRINTH_API}/project/{quote(project_id, safe='')}/version",
            loaders=json.dumps([profile.loader]), game_versions=json.dumps([profile.version]),
            include_changelog="true" if changelog else "false",
        )
        return [item for item in versions if self.is_compatible(profile, item) and item.get("files")]

    @staticmethod
    def is_compatible(profile: Profile, version: dict) -> bool:
        environment = version.get("environment")
        allowed = environment not in SERVER_ENVIRONMENTS
        return (profile.version in version["game_versions"] and profile.loader in version["loaders"]
                and allowed)

    def installed(self, profile: Profile) -> dict:
        try:
            data = read_json(profile.mods_receipt, {})
        except (ValueError, RecursionError):
            data = None
        if not metadata_store.valid(profile.mods_receipt, data):
            raise LauncherError("Повреждён список модов. Открой «Обзор» и нажми «Проверить файлы».")
        return {
            project_id: mod for project_id, mod in data.items()
            if self.file_path(profile, mod["filename"]).is_file()
        }

    @staticmethod
    def file_path(profile: Profile, filename: str) -> Path:
        path = profile.mods_dir / safe_filename(filename)
        disabled = path.with_name(path.name + ".disabled")
        if path.is_file():
            return path
        if disabled.is_file():
            return disabled
        if os.name != "nt" and profile.mods_dir.is_dir():
            for candidate in profile.mods_dir.iterdir():
                if mod_filename(candidate.name) == filename and candidate.is_file():
                    return candidate
        return path

    def list_files(self, profile: Profile, *, installed=None) -> list[tuple[str, str, str]]:
        if installed is None:
            installed = self.installed(profile)
        tracked = {item["filename"].casefold(): item for item in installed.values()}
        files = []
        for path in sorted(profile.mods_dir.glob("*"), key=lambda path: path.name.casefold()):
            name = mod_filename(path.name)
            if name.casefold().endswith(".jar") and path.is_file():
                item = tracked.get(name.casefold(), {})
                files.append((path.name, item.get("title", name), item.get("version", "Версия не определена")))
        return files

    def dependency_checks(self, profile, catalog=None, cache=None):
        from fabric_compat import FabricChecks

        return FabricChecks(profile, self, catalog, cache)

    def plan_install(self, profile: Profile, hit: dict, *, replace_existing=False, checks=None):
        replacing = (hit["project_id"],) if replace_existing else ()
        return self.plan_projects(profile, [hit], replacing=replacing, checks=checks)

    @staticmethod
    def version_data(version_id):
        return fetch_json(f"{MODRINTH_API}/version/{quote(version_id, safe='')}")

    @staticmethod
    def versions_by_hash(digests):
        with get_url(f"{MODRINTH_API}/version_files", timeout=8,
                     json_body={"hashes": digests, "algorithm": "sha512"}) as response:
            data = json.load(response)
        checkpoint()
        if not isinstance(data, dict):
            raise LauncherError("Каталог вернул некорректный список версий.")
        return data

    def read_version(self, version_id, catalog=None):
        if catalog is not None and version_id in catalog:
            return catalog[version_id]
        version = self.version_data(version_id)
        if catalog is not None and version.get("id") == version_id:
            catalog[version_id] = version
        return version

    def version_conflict(self, project, version_id, found, dependent=None, catalog=None, *, profile=None):
        try:
            exact = self.read_version(version_id, catalog)
            if exact.get("id") != version_id or exact.get("project_id") != project:
                exact = None
        except (LauncherError, OSError, ValueError, HTTPError):
            exact = None
        return ModVersionConflict(project, version_id, found, exact, dependent, profile)

    def plan_projects(self, profile, hits, *, replacing=(), known=None, stable_only=False, catalog=None, checks=None,
                      test_dependencies=(), requested_by=None):
        self.require_loader(profile)
        checks = checks or self.dependency_checks(profile, catalog)
        installed = self.installed(profile)
        for project in replacing:
            installed.pop(project, None)
        installed.update(known or {})
        roots = {hit["project_id"]: hit for hit in hits if hit["project_id"] not in installed}
        files = {}
        resolved = {}

        def dependency_title(project, candidate=None):
            cache_key = ("dependency-title", project)
            if catalog is not None and cache_key in catalog:
                return catalog[cache_key]
            title = (candidate or {}).get("name") or project
            try:
                info = fetch_json(f"{MODRINTH_API}/project/{quote(project, safe='')}")
                if isinstance(info, dict) and info.get("id") == project and info.get("title"):
                    title = info["title"]
            except (LauncherError, OSError, ValueError, HTTPError):
                pass
            if catalog is not None:
                catalog[cache_key] = title
            return title

        def jar_files(item):
            return [file for file in item["files"] if file["filename"].lower().endswith(".jar")]

        def approved(update, version):
            return update and (*update, version["project_id"], version["id"]) in test_dependencies

        def choose_dependency(project, dependent, update):
            cache_key = ("dependency-versions", project)
            versions = (catalog or {}).get(cache_key)
            if versions is None:
                versions = self.project_versions(profile, project, changelog=False)
                if catalog is not None:
                    catalog[cache_key] = versions
            candidates = [version for version in versions if version.get("project_id") == project and jar_files(version)]
            current = next((version for version in candidates
                            if version.get("version_type") == "beta" and approved(update, version)), None)
            if current:
                return current
            stable = [version for version in candidates if version.get("version_type") == "release"]
            if stable:
                return max(stable, key=lambda version: version["date_published"])
            beta = max((version for version in candidates if version.get("version_type") == "beta"),
                       key=lambda version: version["date_published"], default=None)
            raise ModDependencyUnavailable(profile, project, dependency_title(project, beta), dependent, update, beta,
                                           alpha=any(version.get("version_type") == "alpha" for version in candidates))

        def selected_version(root):
            selected = self.read_version(root["version_id"], catalog)
            return {"title": root["title"], "version": selected.get("version_number") or root["version_id"],
                    "version_id": root["version_id"]}

        def resolve(project_id: str | None, version_id: str | None = None, dependent=None, update=None) -> str:
            checkpoint()
            root = roots.get(project_id, {})
            selected = root.get("version_id")
            if selected and version_id and selected != version_id:
                candidate = selected_version(root)
                if not checks.allows(dependent, project_id, version_id, candidate):
                    raise self.version_conflict(project_id, version_id, candidate, dependent, catalog, profile=profile)
            version_id = selected or version_id
            existing = (installed.get(project_id) or resolved.get(project_id)) if project_id else None
            if existing:
                if version_id and existing["version_id"] != version_id and not checks.allows(dependent, project_id, version_id, existing):
                    raise self.version_conflict(project_id, version_id, existing, dependent, catalog, profile=profile)
                return project_id
            if version_id:
                version = self.read_version(version_id, catalog)
                if version.get("id") != version_id or (project_id is not None and version.get("project_id") != project_id):
                    raise LauncherError("Запрошенная версия не принадлежит этому проекту.")
            elif stable_only and dependent:
                version = choose_dependency(project_id, dependent, update)
            else:
                filters = {"accept": lambda item: item.get("version_type") == "release"} if stable_only else {}
                version = self.compatible_version(profile, project_id, **filters)
            if not self.is_compatible(profile, version):
                raise LauncherError(f"Зависимость {version['name']} несовместима с этим профилем.")
            project_id = version["project_id"]
            existing = installed.get(project_id) or resolved.get(project_id)
            if existing:
                if version_id and existing["version_id"] != version_id and not checks.allows(dependent, project_id, version_id, existing):
                    raise self.version_conflict(project_id, version_id, existing, dependent, catalog, profile=profile)
                return project_id
            root = roots.get(project_id, {})
            if root.get("version_id") and root["version_id"] != version["id"]:
                candidate = selected_version(root)
                if not checks.allows(dependent, project_id, version["id"], candidate):
                    raise self.version_conflict(project_id, version["id"], candidate, dependent, catalog, profile=profile)
                return resolve(project_id, root["version_id"], dependent, update)
            jars = jar_files(version)
            if not jars:
                raise LauncherError(f"У версии {version['name']} нет JAR-файла.")
            if stable_only and version.get("version_type") != "release":
                if not dependent:
                    raise LauncherError(f"Для «{root.get('title') or version['name']}» нужна тестовая версия. Проверь её через «Сменить версию».")
                beta = version.get("version_type") == "beta"
                if not beta or not approved(update, version):
                    raise ModDependencyUnavailable(profile, project_id, dependency_title(project_id, version), dependent,
                                                   update, version if beta else None,
                                                   alpha=version.get("version_type") == "alpha")
            file = next((file for file in jars if file["primary"]), jars[0])
            files[project_id] = file
            mod = {
                "title": (dependency_title(project_id, version) if stable_only and dependent and version.get("version_type") == "beta"
                          else root.get("title") or version["name"]),
                "filename": safe_filename(file["filename"]),
                "version": version["version_number"], "version_id": version["id"], "requires": [],
                "required_versions": {}, "incompatible": [
                    {key: dep[key] for key in ("project_id", "version_id", "file_name") if dep.get(key)}
                    for dep in version.get("dependencies", []) if dep.get("dependency_type") == "incompatible"
                ],
                "icon_url": root.get("icon_url"), "sha512": file.get("hashes", {}).get("sha512"),
                "date_published": version.get("date_published"),
                "version_type": version.get("version_type"),
            }
            resolved[project_id] = mod
            for dependency in version.get("dependencies", []):
                if dependency["dependency_type"] == "required":
                    dep_project, dep_version = dependency.get("project_id"), dependency.get("version_id")
                    if not dep_project and not dep_version:
                        raise LauncherError(f"У мода есть внешняя зависимость: {dependency.get('file_name') or 'подробности в описании мода'}.")
                    project = resolve(dep_project, dep_version, mod | {"project_id": project_id}, update)
                    mod["requires"].append(project)
                    if dep_version:
                        mod["required_versions"][project] = dep_version
            return project_id

        for project_id, hit in roots.items():
            dependent, update = requested_by or (None, (project_id, hit.get("version_id")))
            resolve(project_id, hit.get("version_id"), dependent, update)
        return resolved, files

    def install(self, profile: Profile, hit: dict, status, *, plan=None) -> int:
        resolved, files = plan if plan is not None else self.plan_install(profile, hit)
        if not resolved:
            return 0
        installed = self.installed(profile)
        enabled, needed = self.plan_enable(profile, [key for mod in resolved.values() for key in mod["requires"]],
                                           resolved=resolved, files=files)
        return self.commit_mods(profile, installed, *needed, changes=enabled, status=status)

    def check_activation(self, profile, installed, resolved, changes):
        """Check both directions of catalog exclusions on the proposed active JARs."""
        from mod_versioning import check_conflicts

        added = {item["filename"] for item in resolved.values()}
        added.update(dst.name for _, dst in changes if dst.name.casefold().endswith(".jar"))
        if not added:
            return
        removed = {src.name for src, _ in changes}
        names = {name for name, _, _ in self.list_files(profile, installed=installed)
                 if name not in removed and name.casefold().endswith(".jar")} | added
        active_names = {name.casefold() for name in names}
        new_names = {name.casefold() for name in added}
        mods = installed | resolved
        active = {key for key, mod in mods.items() if mod["filename"].casefold() in active_names}
        changed = {key for key in active if mods[key]["filename"].casefold() in new_names}
        # A dependency may disappear or be disabled after the plan was confirmed.
        # Only follow the affected chains so unrelated broken mods can still be fixed.
        pending = list(changed)
        visited = set(changed)
        while pending:
            checkpoint()
            project = pending.pop()
            mod = mods[project]
            for requirement in mod.get("requires", ()):
                if requirement not in active:
                    title = mod.get("title") or mod["filename"]
                    dependency = mods.get(requirement, {}).get("title") or requirement
                    raise ModFileConflict(
                        f"Для «{title}» нужен «{dependency}». Зависимость отсутствует или отключена. "
                        "Повтори проверку модов.", projects=(project, requirement))
                if requirement not in visited:
                    visited.add(requirement)
                    pending.append(requirement)
        check_conflicts(mods, active, changed, names, added_files=added)

    def commit_mods(self, profile, installed, resolved, files, *, changes, status, finalize=False):
        if not resolved and not changes:
            return 0
        if resolved:
            self.check_activation(profile, installed, resolved, changes)
        profile.mods_dir.mkdir(parents=True, exist_ok=True)
        names = {mod_filename(path.name).casefold() for path in profile.mods_dir.iterdir()}
        for mod in resolved.values():
            name = mod["filename"].casefold()
            if name in names:
                raise LauncherError(f"В папке mods уже есть файл {mod['filename']}.")
            names.add(name)

        with tempfile.TemporaryDirectory(prefix="mod-download-", dir=profile.directory) as staging:
            stage = Path(staging)
            for project_id, mod in resolved.items():
                status(f"Загрузка {mod['title']}…")
                self.download(files[project_id], stage / mod["filename"])
            # Confirmation and downloads can outlive the files that were previewed.
            if self.installed(profile) != installed:
                raise LauncherError("Список модов изменился. Повтори проверку.")
            self.check_activation(profile, installed, resolved, changes)
            from local_mods import check_mod_changes
            added = {mod["filename"]: stage / mod["filename"] for mod in resolved.values()}
            added.update({target.name: source for source, target in changes})
            check_mod_changes(profile, [source.name for source, _ in changes], added)
            moved = []
            switched = []
            try:
                for mod in resolved.values():
                    checkpoint()
                    filename = mod["filename"]
                    destination = profile.mods_dir / filename
                    if destination.exists() or destination.with_name(filename + ".disabled").exists():
                        raise LauncherError(f"В папке mods уже есть файл {filename}.")
                    (stage / filename).rename(destination)
                    moved.append(destination)
                for source, target in changes:
                    checkpoint()
                    if target.exists():
                        raise LauncherError(f"В папке mods уже есть файл {target.name}.")
                    source.rename(target)
                    switched.append((source, target))
                if finalize:
                    finish_operation()
                else:
                    checkpoint()
                if resolved:
                    write_json(profile.mods_receipt, read_json(profile.mods_receipt, {}) | installed | resolved)
            except Exception:
                for source, target in reversed(switched):
                    target.rename(source)
                for destination in moved:
                    destination.unlink(missing_ok=True)
                raise
        return len(resolved)

    def plan_enable(self, profile, projects, *, resolved=None, files=None, replacing=(), visited=None, stable_only=False,
                    catalog=None, checks=None, test_dependencies=(), updates=None):
        checks = checks or self.dependency_checks(profile, catalog)
        installed = self.installed(profile)
        for project in replacing:
            installed.pop(project, None)
        resolved = dict(resolved or {})
        files = dict(files or {})
        seen = set() if visited is None else visited
        changes = []

        def follow(project, version_id=None, dependent=None, update=None):
            checkpoint()
            entry = installed.get(project) or resolved.get(project)
            if entry is None:
                new, downloads = self.plan_projects(
                    profile, [{"title": project, "project_id": project, "version_id": version_id}],
                    replacing=replacing, known=resolved, stable_only=stable_only, catalog=catalog, checks=checks,
                    test_dependencies=test_dependencies, requested_by=(dependent, update),
                )
                for key, item in new.items():
                    if key in resolved and resolved[key]["version_id"] != item["version_id"]:
                        raise LauncherError(f"Зависимости требуют разные версии {item['title']}.")
                resolved.update(new)
                files.update(downloads)
                entry = resolved[project]
            if version_id and entry["version_id"] != version_id and not checks.allows(dependent, project, version_id, entry):
                raise self.version_conflict(project, version_id, entry, dependent, catalog, profile=profile)
            if project in seen:
                return
            seen.add(project)
            if project in installed:
                path = self.file_path(profile, entry["filename"])
                if path.name.casefold().endswith(".disabled"):
                    changes.append((path, path.with_suffix("")))
            for requirement in entry.get("requires", []):
                follow(requirement, entry.get("required_versions", {}).get(requirement), entry | {"project_id": project}, update)

        for project in projects:
            follow(project, update=(project, updates[project]) if updates else None)
        # Version changes compute their own final set, including disabled downloads.
        if not replacing:
            self.check_activation(profile, installed, resolved, changes)
        return changes, (resolved, files)

    def plan_toggle(self, profile, filename):
        path = profile.mods_dir / safe_filename(filename)
        if not path.is_file() or not mod_filename(filename).casefold().endswith(".jar"):
            raise LauncherError("Файл мода не найден.")
        installed = self.installed(profile)
        tracked = next((key for key, mod in installed.items()
                        if mod["filename"].casefold() == mod_filename(filename).casefold()), None)
        if filename.casefold().endswith(".disabled"):
            if tracked is not None:
                return self.plan_enable(profile, [tracked])
            changes = [(path, path.with_suffix(""))]
            self.check_activation(profile, installed, {}, changes)
            return changes, ({}, {})
        names = [(path, path.with_name(path.name + ".disabled"))]
        if tracked is not None:
            dependents = defaultdict(list)
            for project, mod in installed.items():
                checkpoint()
                active_path = profile.mods_dir / mod["filename"]
                if active_path.is_file():
                    for requirement in mod.get("requires", []):
                        dependents[requirement].append((project, active_path))
            disabled = {tracked}
            queue = deque([tracked])
            while queue:
                checkpoint()
                for project, depend in dependents.get(queue.popleft(), ()):
                    if project in disabled:
                        continue
                    disabled.add(project)
                    queue.append(project)
                    names.append((depend, depend.with_name(depend.name + ".disabled")))
        return names, ({}, {})

    def toggle(self, profile, changes, plan, status):
        return self.commit_mods(profile, self.installed(profile), *plan, changes=changes, status=status, finalize=True)

    @staticmethod
    def download(file: dict, destination: Path) -> None:
        url = file["url"]
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.hostname != "cdn.modrinth.com":
            raise LauncherError("Каталог вернул неожиданный адрес файла.")
        expected = file["hashes"]["sha512"].lower()
        checksum = hashlib.sha512()
        size = 0
        with get_url(url) as source, destination.open("wb") as target, transfer(file.get("filename", destination.name), file["size"]) as received:
            for chunk in checked_chunks(source, 64 * 1024):
                received(len(chunk))
                size += len(chunk)
                if size > file["size"]:
                    raise LauncherError("Полученный файл больше указанного в каталоге.")
                target.write(chunk)
                checksum.update(chunk)
        if size != file["size"] or checksum.hexdigest() != expected:
            raise LauncherError("Контрольная сумма файла мода не совпала. Повтори загрузку.")

    def remove(self, profile: Profile, filename: str) -> None:
        path = profile.mods_dir / safe_filename(filename)
        if not mod_filename(filename).casefold().endswith(".jar") or not path.is_file():
            raise LauncherError("Файл мода не найден.")
        installed = self.installed(profile)
        entry = next((key for key, mod in installed.items()
                      if mod["filename"].casefold() == mod_filename(filename).casefold()), None)
        from local_mods import check_mod_changes
        check_mod_changes(profile, [filename], {})
        if entry is None:
            finish_operation()
            path.unlink()
            return
        dependents = [mod["title"] for mod in installed.values() if entry in mod.get("requires", ())]
        if dependents:
            raise LauncherError("Этот файл нужен модам: " + ", ".join(dependents))
        with tempfile.TemporaryDirectory(prefix="mod-remove-", dir=profile.directory) as staging:
            staged = Path(staging) / filename
            finish_operation()
            path.rename(staged)
            del installed[entry]
            try:
                write_json(profile.mods_receipt, installed)
            except Exception:
                staged.rename(path)
                raise
