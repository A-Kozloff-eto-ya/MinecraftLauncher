"""Windows launcher with a local WebView2 interface."""
from __future__ import annotations

import base64
import json
import logging
import math
import msvcrt
import os
import sys
import threading
import uuid
import webbrowser
from ctypes import Structure, byref, c_ulong, c_ulonglong, sizeof, windll
from dataclasses import replace
from functools import lru_cache
from http.client import HTTPException
from io import BytesIO
from pathlib import Path
from urllib.parse import quote, urlsplit

from minecraft_launcher_lib.exceptions import ExternalProgramError, InvalidChecksum
from PIL import Image, ImageOps

from appearance import AppearanceStore, adapt_skin_arms, open_texture
from avatar_preview import avatar_surfaces, project_avatar, sample_skin
from build_archives import export_build, import_build, inspect_build
from build_profiles import BuildStore
from desktop_files import browse, destination, open_file, places, save_target
from launcher_core import (Game, LOADERS, MODRINTH_API, LauncherError, ModDependencyUnavailable, ModFileConflict, ModVersionConflict, Modrinth,
                           display_mod_version, fetch_json, read_json, write_json)
from launcher_update import LauncherUpdater, RELEASES_URL, installation_running, installed_directory
from local_mods import export_mods, import_preview, read_mod
from mod_sources import recognize_local_mods
from mod_versioning import ModVersionChanges
from operation import Operation, OperationCancelled, checkpoint, finish_operation, operation_context
from skin_library import GAME_LOOK, SkinLibrary

PROJECT = Path(__file__).resolve().parent
WINDOW_ICON = PROJECT / "assets" / "launcher.ico"
DATA_DIR = Path(os.environ["LOCALAPPDATA"]) / "MinecraftLauncher" if getattr(sys, "frozen", False) else PROJECT / "data"
SKIN_ERRORS = (LauncherError, OSError, ValueError, HTTPException, ExternalProgramError, InvalidChecksum)


@lru_cache(maxsize=128)
def inspect_mod_file(path, _modified, _size):
    mod = read_mod(path)
    if not mod.icon:
        return mod
    try:
        with Image.open(BytesIO(mod.icon)) as source:
            if source.width > 1024 or source.height > 1024:
                return replace(mod, icon=None)
            icon = ImageOps.contain(source.convert("RGBA"), (64, 64), Image.Resampling.LANCZOS)
        output = BytesIO()
        icon.save(output, "PNG", compress_level=1)
        return replace(mod, icon=output.getvalue())
    except (OSError, ValueError, Image.DecompressionBombError):
        return replace(mod, icon=None)


def memory_mib():
    class MemoryStatus(Structure):
        _fields_ = [("length", c_ulong), ("load", c_ulong),
                    ("total", c_ulonglong), ("other", c_ulonglong * 6)]
    status = MemoryStatus()
    status.length = sizeof(status)
    return status.total // 1024**2 if windll.kernel32.GlobalMemoryStatusEx(byref(status)) else 0


def recommended_memory(total):
    return min(4096, max(1024, (total // 512) * 256)) if total else 4096


def texture_key(path):
    try:
        info = path.stat()
        return path, info.st_mtime_ns, info.st_size
    except FileNotFoundError:
        return None


@lru_cache(maxsize=4)
def preview_texture(kind, signature):
    if isinstance(signature, bytes):
        with Image.open(BytesIO(signature)) as file:
            image = file.convert("RGBA")
    else:
        image = open_texture(signature[0], kind) if signature else None
    if image is not None and image.width > 256:
        image = image.resize((256, image.height * 256 // image.width), Image.Resampling.NEAREST)
    return image


@lru_cache(maxsize=6)
def preview_surfaces(skin, cape, slim, arms):
    return avatar_surfaces(preview_texture("skin", skin), preview_texture("cape", cape), slim, arms)


def image_data(content):
    return "data:image/png;base64," + base64.b64encode(content).decode("ascii")


@lru_cache(maxsize=384)
def skin_thumbnail(skin, slim):
    preview = project_avatar(preview_surfaces(skin, None, slim, False), 176, 200, -.32, .12, 1.04)
    preview = preview.crop((25, 8, 151, 131))
    buffer = BytesIO()
    preview.save(buffer, "PNG", compress_level=1)
    return image_data(buffer.getvalue())


@lru_cache(maxsize=24)
def avatar_textures(skin, cape, slim):
    skin_image = preview_texture("skin", skin)
    if skin_image is None:
        skin_image = sample_skin(3 if slim else 4)
    legacy = skin_image.width != skin_image.height
    slim = slim and not legacy
    skin_image = adapt_skin_arms(skin_image, "slim" if slim else "default")

    def encode(image):
        if image is None:
            return None
        buffer = BytesIO()
        image.save(buffer, "PNG", compress_level=1)
        return image_data(buffer.getvalue())

    return {"skin": encode(skin_image), "cape": encode(preview_texture("cape", cape)),
            "legacy": legacy, "slim": slim}


class Desktop:
    def __init__(self, base: Path, service_config=PROJECT / "skin-service.json"):
        self.base = base
        self.updater = LauncherUpdater(base, installed_directory())
        self.update_closing = False
        self.game = Game(base)
        self.store = BuildStore(base)
        self.api = Modrinth()
        self.appearance = AppearanceStore(base, service_config)
        self.looks = SkinLibrary(self.appearance, self.game.shared / "versions")
        self.look_previews = {}
        self.settings_path = base / "settings.json"
        try:
            data = read_json(self.settings_path, {})
        except (OSError, ValueError):
            logging.exception("Could not load preferences")
            data = {}
        self.settings = data if isinstance(data, dict) else {}
        self.physical_memory = memory_mib()
        self.settings.setdefault("nickname", "Player")
        self.settings.setdefault("memory", str(recommended_memory(self.physical_memory)))
        self.settings.setdefault("java_path", "")
        self.profiles = {item.id: item for item in self.store.scan()}
        selected = self.settings.get("selected_build")
        if not isinstance(selected, str) or selected not in self.profiles:
            self.settings["selected_build"] = next(iter(self.profiles), None)
        recent = self.settings.get("recent_builds", [])
        self.settings["recent_builds"] = list(dict.fromkeys(
            item for item in recent if isinstance(item, str) and item in self.profiles
        ))[:8] if isinstance(recent, list) else []
        self.status = "Часть старых данных требует проверки. Подробности в launcher.log." if self.store.warnings else ""
        self.progress = 0
        self.maximum = 0
        self.process = None
        self.running = None
        self.process_lock = threading.Lock()
        self.exit_notice = None
        self.window = None
        self.maximized = False
        self.gate = threading.Lock()
        self.operation = None
        self.searches = {}
        self.search_lock = threading.Lock()
        self.pending = None
        self.pending_lock = threading.Lock()
        self.mod_update_scan = None
        self.mod_test_offers = {}

    def invoke(self, action, args=None):
        """The bridge exposes launcher commands only, not filesystem or process primitives."""
        try:
            if not isinstance(action, str) or not action.isascii() or not action.isidentifier():
                raise LauncherError("Неизвестная команда.")
            handler = getattr(self, "_cmd_" + action, None)
            if handler is None:
                raise LauncherError("Неизвестная команда.")
            return {"ok": True, "data": handler(**(args or {}))}
        except OperationCancelled as exc:
            return {"ok": False, "cancelled": True, "error": str(exc)}
        except Exception as exc:
            logging.exception("Desktop action failed: %s", action)
            return {"ok": False, "error": str(exc) or type(exc).__name__}

    def _profile(self, identifier):
        profile = self.profiles.get(identifier)
        if profile is None:
            raise LauncherError("Сборка не найдена.")
        return profile

    def _save(self):
        write_json(self.settings_path, self.settings)

    def _status(self, message):
        checkpoint()
        self.status = str(message)

    def _max(self, value):
        checkpoint()
        self.maximum = max(0, int(value))

    def _progress(self, value):
        checkpoint()
        self.progress = int(value)

    def _callbacks(self):
        operation = self.operation

        def guarded(callback):
            def report(value):
                # The Minecraft installer invokes callbacks on its download workers.
                if operation is not None:
                    operation.check()
                callback(value)
            return report

        return {"setStatus": guarded(self._status), "setMax": guarded(self._max),
                "setProgress": guarded(self._progress)}

    def _job(self, text, action, *, cancellable=False, allow_running=False):
        if not self.gate.acquire(blocking=False):
            raise LauncherError("Дождись завершения текущей операции.")
        operation = Operation() if cancellable else None
        try:
            if self.update_closing:
                raise LauncherError("Лаунчер закрывается для обновления.")
            if not allow_running:
                with self.process_lock:
                    self._reap_game()
                    if self.process is not None:
                        raise LauncherError("Закрой Minecraft, чтобы продолжить.")
            self.status, self.progress, self.maximum = text, 0, 0
            self.operation = operation
            with operation_context(operation):
                try:
                    checkpoint()
                    result = action()
                    finish_operation()
                    return result
                except Exception:
                    checkpoint()
                    raise
        finally:
            if operation is not None:
                operation.close()
            self.operation = None
            self.status = ""
            self.progress, self.maximum = 0, 0
            self.gate.release()

    def _changes(self, profile):
        self.profiles[profile.id] = profile
        self.settings["selected_build"] = profile.id
        self._save()
        return profile.id

    def _cmd_file_places(self):
        return places(self.base)

    def _cmd_file_browse(self, purpose, path=None):
        return browse(purpose, path)

    def _cmd_file_target(self, purpose, path, filename):
        result = save_target(purpose, path, filename)
        return {"path": str(result), "exists": result.exists()}

    def _take_pending(self, token=None):
        with self.pending_lock:
            plan = self.pending
            if plan is not None and (token is None or token == plan[0]):
                self.pending = None
                return plan
        return None

    def _discard(self):
        plan = self._take_pending()
        if plan and plan[2]:
            plan[2]()

    def _confirm(self, apply, *, cleanup=None, **view):
        try:
            finish_operation()
        except OperationCancelled:
            if cleanup:
                cleanup()
            raise
        token = uuid.uuid4().hex
        with self.pending_lock:
            previous, self.pending = self.pending, (token, apply, cleanup)
        if previous and previous[2]:
            previous[2]()
        return {"confirm": True, "token": token, **view}

    def _cmd_commit(self, token, values=None):
        def finish():
            plan = self._take_pending(token) if isinstance(token, str) else None
            if not plan:
                raise LauncherError("Подтверждение устарело. Открой действие снова.")
            _, apply, cleanup = plan
            try:
                return apply(values or {})
            finally:
                if cleanup:
                    cleanup()

        return self._job("Выполняю операцию…", finish, cancellable=True)

    def _cmd_cancel(self, token):
        plan = self._take_pending(token) if isinstance(token, str) else None
        if plan and plan[2]:
            plan[2]()

    def _cmd_cancel_operation(self, identifier):
        operation = self.operation
        if operation is not None and operation.id == identifier:
            operation.request_cancel()
        return self._activity()

    def _reap_game(self):
        # Called with process_lock held so overlapping polls can't clear a newer process.
        if self.process is not None and (code := self.process.poll()) is not None:
            self.process = None
            last = self.running
            self.running = None
            self.status = "" if code == 0 else f"Minecraft завершился с кодом {code}."
            if code != 0:
                self.exit_notice = {"failed": last, "exitMessage": self.status}

    def _cmd_activity(self):
        with self.process_lock:
            self._reap_game()
            notice, self.exit_notice = self.exit_notice, None
            return self._activity() | (notice or {})

    def _activity(self):
        operation = self.operation
        state = operation.state() if operation else None
        maximum = self.maximum
        return {"status": self.status, "busy": self.gate.locked(), "running": self.running,
                "progress": self.progress / maximum if maximum else None,
                "operation": operation.id if state in {"working", "cancelling"} else None,
                "cancelling": state == "cancelling"}

    def _cmd_snapshot(self):
        return {"profiles": [
            {"id": p.id, "name": p.name, "version": p.version, "loader": p.loader, "edition": p.edition,
             "memory": p.memory, "installed": bool(self.game.installed_version(p)),
             "log": (p.directory / "stdout.log").is_file()}
            for p in list(self.profiles.values())
        ], "nickname": self.settings["nickname"], "memory": self.settings["memory"],
            "java": self.settings["java_path"], "selected": self.settings.get("selected_build"),
            "physicalMemory": self.physical_memory, "recommendedMemory": recommended_memory(self.physical_memory),
            "reduceMotion": bool(self.settings.get("reduce_motion")),
            "autoUpdate": bool(self.settings.get("auto_update", True)),
            "launcherUpdate": self.updater.snapshot(),
            "skinService": bool(self.appearance.shared_source),
            "recent": self.settings["recent_builds"], "activity": self._activity()}

    def _cmd_select(self, identifier):
        profile = self._profile(identifier)
        if self.settings["selected_build"] != profile.id:
            self._job("Выбираю сборку…", lambda: self._changes(profile))

    def _cmd_window(self, control):
        if control == "minimize":
            self.window.minimize()
        elif control == "maximize":
            self.window.restore() if self.maximized else self.window.maximize()
            self.maximized = not self.maximized
        elif control == "close" and self._can_close():
            self.window.destroy()

    def _can_close(self, *_):
        with self.process_lock:
            self._reap_game()
            return self.process is None and (self.update_closing or not self.gate.locked())

    def _cmd_versions(self, refresh=False):
        def load():
            versions, loaders = self.game.cached_catalog(), self.game.loader_catalog()
            if refresh or not versions:
                try:
                    versions = self.game.refresh_catalog()
                except (LauncherError, OSError, ValueError):
                    if not versions:
                        raise
                    logging.exception("Using the cached Minecraft catalog")
            if refresh or not loaders:
                loaders, _ = self.game.refresh_loaders()
            supported = {key: set(items) for key, items in loaders.items()}
            selectable = [{"id": item["id"], "type": item["type"]}
                          for item in versions if item.get("type") in {"release", "snapshot"}]
            return {"versions": selectable,
                    "loaders": {key: [item["id"] for item in selectable if item["id"] in values]
                                for key, values in supported.items()}}
        return self._job("Получаю версии Minecraft и загрузчиков…", load, cancellable=True)

    def _cmd_update_check(self):
        return self.updater.check()

    def _cmd_update_download(self):
        return self.updater.download()

    def _cmd_update_status(self):
        return self.updater.snapshot()

    def _cmd_update_cancel(self):
        return self.updater.cancel()

    def _cmd_update_release(self, latest=False):
        os.startfile(RELEASES_URL if latest else self.updater.release_url())

    def _cmd_update_log(self):
        log = self.updater.directory / "install.log"
        if not log.is_file():
            raise LauncherError("Установщик ещё не создал журнал обновления.")
        os.startfile(str(log))

    def _cmd_auto_update(self, enabled):
        if self.updater.install_dir is None:
            raise LauncherError("Автообновление доступно только после установки лаунчера.")
        self.settings["auto_update"] = bool(enabled)
        self._save()
        return self.settings["auto_update"]

    def _cmd_update_install(self):
        if not self.gate.acquire(blocking=False):
            raise LauncherError("Дождись завершения текущей операции лаунчера.")
        try:
            with self.process_lock:
                self._reap_game()
                if self.process is not None:
                    raise LauncherError("Закрой Minecraft перед обновлением лаунчера.")
            self.updater.schedule_install()
            self.update_closing = True
            try:
                self.updater.launch_scheduled()
            except Exception:
                logging.exception("Could not start launcher installer")
                self.update_closing = False
                self.updater.reset_install()
                raise LauncherError("Не удалось запустить установщик. Проверь launcher.log или повтори вручную.") from None
            self.window.destroy()
        finally:
            self.gate.release()

    def _cmd_create(self, name, version, loader):
        def create():
            pin = self.game.select_loader_version(version, loader)
            return self._changes(self.store.create(name=name, version=version, loader=loader, loader_version=pin))
        return self._job("Создаю сборку…", create, cancellable=True)

    def _cmd_edit(self, identifier, name, memory=None):
        def change():
            profile = self._profile(identifier)
            limit = int(memory) if memory not in {None, ""} else None
            if limit is not None:
                self.game.validate_launch_settings(str(self.settings["nickname"]), limit)
            return self._changes(self.store.save(replace(profile, name=self.store.build_name(name), memory=limit)))
        return self._job("Сохраняю настройки сборки…", change)

    def _cmd_settings(self, nickname, memory, java="", reduce_motion=None):
        def save():
            ram = int(memory)
            self.game.validate_launch_settings(nickname.strip(), ram)
            path = Path(java) if java else None
            if path and (not path.is_absolute() or not path.is_file() or path.name.lower() not in {"java.exe", "javaw.exe"}):
                raise LauncherError("Укажи существующий java.exe или javaw.exe.")
            self.settings.update(nickname=nickname.strip(), memory=str(ram), java_path=java)
            if reduce_motion is not None:
                self.settings["reduce_motion"] = bool(reduce_motion)
            self._save()
        return self._job("Сохраняю настройки…", save)

    def _cmd_pick_java(self, path):
        result = open_file("java", path)
        if result.name.casefold() not in {"java.exe", "javaw.exe"}:
            raise LauncherError("Выбери java.exe или javaw.exe.")
        return str(result)

    def _cmd_copy(self, identifier, name, worlds):
        return self._job("Копирую сборку…",
                         lambda: self._changes(self.store.copy(self._profile(identifier), name, worlds)),
                         cancellable=True)

    def _cmd_delete(self, identifier):
        def remove():
            self.store.delete(self._profile(identifier))
            self.profiles.pop(identifier)
            self.settings["recent_builds"] = [key for key in self.settings["recent_builds"] if key != identifier]
            if self.settings["selected_build"] == identifier:
                self.settings["selected_build"] = next(iter(self.profiles), None)
            self._save()
        return self._job("Удаляю сборку…", remove)

    def _cmd_folder(self, identifier=None, mods=False):
        profile = self._profile(identifier) if identifier else None
        directory = (profile.mods_dir if mods else profile.directory) if profile else self.base
        directory.mkdir(parents=True, exist_ok=True)
        os.startfile(directory)

    def _cmd_log(self, identifier):
        path = self._profile(identifier).directory / "stdout.log"
        if not path.is_file():
            return "Журнал пока пуст."
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 400_000))
            return stream.read().decode("utf-8", errors="replace")

    def _cmd_import_build(self, path):
        source = open_file("build_import", path)
        def inspect():
            pack = inspect_build(source)
            return self._confirm(
                lambda values: self._changes(import_build(self.store, pack, values["name"], self._status)),
                title="Импортировать сборку", name=pack.name, lines=pack.summary.splitlines(), label="Импортировать",
            )
        return self._job("Проверяю архив…", inspect, cancellable=True)

    def _cmd_export_build(self, identifier, worlds, path, overwrite=False):
        profile = self._profile(identifier)
        target = destination("build_export", path, overwrite)
        self._job("Экспортирую сборку…", lambda: export_build(profile, target, worlds, self._status, overwrite=overwrite),
                  cancellable=True)
        return target.name

    def _pin(self, profile):
        if profile.loader == "vanilla" or profile.loader_version:
            return profile
        version = self.game.select_loader_version(profile.version, profile.loader)
        checkpoint()
        return self.store.save(replace(profile, loader_version=version))

    def _cmd_repair(self, identifier):
        def repair():
            profile = self._pin(self._profile(identifier))
            self.game.install(profile, self._callbacks(), java_path=self.settings["java_path"], repair=True)
            finish_operation()
            self._changes(profile)
        return self._job("Проверяю файлы игры…", repair, cancellable=True)

    def _skin_runtime(self, profile, java):
        candidates = [profile] if profile.loader != "vanilla" else sorted(
            profile.skin_runtimes(), key=lambda item: not bool(self.game.installed_version(item)),
        )
        for runtime in candidates:
            checkpoint()
            try:
                installed = self.game.installed_version(runtime)
                if profile.loader == "vanilla" and not installed and not self.game.supports_loader(runtime):
                    continue
                self.appearance.ensure_skin_loader(runtime, self.api, self._status)
                if profile.loader == "vanilla" and not installed:
                    self.game.install(runtime, self._callbacks(), java_path=java)
                return runtime
            except SKIN_ERRORS:
                logging.exception("Could not prepare skin runtime")
        raise LauncherError(f"Внешность недоступна для Minecraft {profile.version}.")

    def _cmd_play(self, identifier, skin_service=True):
        def launch():
            profile = self._pin(self._profile(identifier))
            nickname, java = self.settings["nickname"], self.settings["java_path"]
            ram = profile.memory if profile.memory is not None else int(self.settings["memory"])
            self.game.validate_launch_settings(nickname, ram)
            runtime = profile
            if skin_service and self.appearance.shared_source:
                try:
                    self.appearance.publish(nickname, self._status, timeout=5)
                except SKIN_ERRORS:
                    logging.exception("Could not publish appearance")
                try:
                    runtime = self._skin_runtime(profile, java)
                    self.appearance.sync_game(runtime, nickname)
                except SKIN_ERRORS:
                    logging.exception("Could not apply shared appearance")
                    runtime = profile
            else:
                try:
                    self.appearance.sync_game(profile, nickname, include_shared=False)
                except SKIN_ERRORS:
                    logging.exception("Could not apply local appearance")
            process, _, _ = self.game.launch(runtime, nickname, ram, self._callbacks(), java_path=java)
            with self.process_lock:
                self.process = process
                self.running = profile.id
            self.status = ""
            self.settings["recent_builds"] = list(dict.fromkeys([profile.id, *self.settings["recent_builds"]]))[:8]
            self._changes(profile)
        return self._job("Запускаю Minecraft…", launch, cancellable=True)

    def _cmd_search(self, identifier, query="", offset=0, sort="relevance", request=None):
        operation = Operation() if request else None
        if operation is not None:
            with self.search_lock:
                self.searches[request] = operation
        try:
            with operation_context(operation):
                profile = self._profile(identifier)
                self.api.require_loader(profile)
                results = self.api.search(profile, query, max(0, int(offset)), limit=20, sort=sort)
                installed = list(self.api.installed(profile))
                finish_operation()
                return results | {"installed": installed}
        finally:
            if operation is not None:
                operation.close()
                with self.search_lock:
                    if self.searches.get(request) is operation:
                        self.searches.pop(request)

    def _cmd_cancel_search(self, request):
        with self.search_lock:
            operation = self.searches.get(request)
            return bool(operation and operation.request_cancel())

    def _cmd_project(self, project):
        return self._job("Загружаю страницу мода…",
                         lambda: fetch_json(f"{MODRINTH_API}/project/{quote(project, safe='')}"),
                         cancellable=True, allow_running=True)

    def _cmd_open_catalog_link(self, url):
        if (not isinstance(url, str) or not 1 <= len(url) <= 4096 or "\\" in url or
                any(ord(char) <= 32 or ord(char) == 127 for char in url)):
            raise LauncherError("Не удалось открыть ссылку из описания.")
        address = urlsplit(url)
        if (address.scheme not in {"https", "http"} or not address.hostname or
                address.username is not None or address.password is not None):
            raise LauncherError("Ссылка из описания должна вести на веб-страницу.")
        if not webbrowser.open(url, new=2):
            raise LauncherError("Не удалось открыть браузер.")

    def _cmd_install(self, identifier, project, title):
        profile = self._profile(identifier)

        def plan():
            checks = self.api.dependency_checks(profile)
            resolved, files = self.api.plan_install(profile, {"project_id": project, "title": title}, checks=checks)
            changes, install_plan = self.api.plan_enable(
                profile, [key for mod in resolved.values() for key in mod["requires"]], resolved=resolved, files=files,
                checks=checks,
            )
            if not resolved:
                return None
            install_mods, install_files = install_plan
            installed = self.api.installed(profile)
            checks.validates_local_changes(
                (name for name, _, _ in self.api.list_files(profile, installed=installed)), installed, (),
                [(source.name, target.name) for source, target in changes],
                {mod["filename"]: install_files[key] for key, mod in install_mods.items()},
            )

            def install(_):
                self.api.toggle(profile, changes, install_plan, self._status)
                return list(self.api.installed(profile))

            return self._confirm(
                install,
                title="Установить " + title, label="Установить",
                lines=[f"{profile.name} · {profile.edition}"] +
                [f"{item['title']} · {display_mod_version(item['version'], profile)}" for item in install_mods.values()] +
                ["Включить: " + target.name for _, target in changes] + sorted(checks.accepted | checks.notices),
            )
        return self._job("Подбираю совместимую версию и зависимости…", plan, cancellable=True)

    def _cmd_mods(self, identifier, include_undo=False):
        profile = self._profile(identifier)
        if profile.loader == "vanilla":
            return []
        installed = self.api.installed(profile)
        by_file = {item["filename"].casefold(): (key, item) for key, item in installed.items()}
        result = []
        for filename, title, version in self.api.list_files(profile, installed=installed):
            path = profile.mods_dir / filename
            original = filename.removesuffix(".disabled")
            try:
                info = path.stat()
                local = inspect_mod_file(path, info.st_mtime_ns, info.st_size)
            except FileNotFoundError:
                continue
            project, remote = by_file.get(original.casefold(), (None, {}))
            result.append({"file": filename, "name": remote.get("title") or (local.title if local else title),
                           "version": display_mod_version((local.version if local else None) or version, profile), "enabled": filename == original,
                           "icon": remote.get("icon_url") or (image_data(local.icon)
                                                            if local and local.icon and len(local.icon) < 500_000 else None),
                           "project": project, "versioned": bool(remote.get("version_id"))})
        return {"mods": result, "undo": ModVersionChanges(profile, self.api).undo_info()} if include_undo else result

    def _cmd_mod_versions(self, identifier, project):
        changes = ModVersionChanges(self._profile(identifier), self.api)
        return self._job("Получаю совместимые версии мода…", lambda: changes.versions(project), cancellable=True)

    def _cmd_mod_recognize(self, identifier, filename):
        profile = self._profile(identifier)
        self.api.require_loader(profile)
        return self._job("Ищу исходную версию файла в каталоге…",
                         lambda: recognize_local_mods(profile, self.api, filename=filename), cancellable=True)

    def _cmd_mod_version_plan(self, identifier, project, version):
        profile = self._profile(identifier)
        changes = ModVersionChanges(profile, self.api)

        def preview():
            plan = changes.plan(project, version)
            lines = [f"Сборка «{profile.name}» · {profile.edition}"]
            if not plan["enabled"]:
                lines.append("Мод останется отключённым.")
            lines.extend(f"Добавить{' отключённую' if not plan['enabled'] else ''} зависимость: {name}"
                         for name in plan["dependencies"])
            lines.extend(f"Включить зависимость: {target}" for _, target in plan["switches"])
            lines.extend(plan["fabric_checks"])
            lines.append("Лаунчер меняет только файлы модов. Миры и конфиги не входят в откат.")
            return self._confirm(lambda _: changes.apply(plan, self._status),
                                 title=f"Сменить версию «{plan['title']}»", label="Применить версию",
                                 modVersion={"old": plan["old"], "new": plan["new"]}, lines=lines)

        return self._job("Проверяю версию, зависимости и конфликты…", preview, cancellable=True)

    def _cmd_mod_version_undo(self, identifier):
        changes = ModVersionChanges(self._profile(identifier), self.api)
        return self._job("Готовлю откат мода…", lambda: changes.undo(self._status), cancellable=True)

    def _cmd_mod_updates(self, identifier):
        profile = self._profile(identifier)
        changes = ModVersionChanges(profile, self.api)

        def scan():
            self.mod_update_scan = None
            self.mod_test_offers.clear()

            def progress(done, total):
                self._max(total)
                self._progress(done)
                if total:
                    self._status(f"Проверяю установленные моды · {done} из {total}")

            def identify(done, total):
                self._max(total)
                self._progress(done)
                self._status(f"Распознаю файлы модов · {done} из {total}" if total else "Проверяю связь модов с каталогом…")

            sources = recognize_local_mods(profile, self.api, progress=identify)
            catalog = {}
            results = changes.updates(progress, catalog=catalog)
            if sources["duplicateProjects"]:
                ambiguous = set(sources["duplicateProjects"])
                results["updates"] = [row for row in results["updates"] if row["project"] not in ambiguous]
            finish_operation()
            token = uuid.uuid4().hex
            self.mod_update_scan = (token, identifier, {row["project"]: row for row in results["updates"]}, catalog, {})
            return {**results, "token": token, "sources": sources}

        return self._job("Проверяю обновления модов…", scan, cancellable=True)

    def _mod_update_options(self, identifier, scan):
        current = self.mod_update_scan
        if current is None or current[:2] != (scan, identifier):
            raise LauncherError("Список обновлений устарел. Проверь обновления ещё раз.")
        return current[2], current[3], current[4]

    def _cmd_mod_update_notes(self, identifier, scan, project, version):
        options, _, _ = self._mod_update_options(identifier, scan)
        row = options.get(project)
        if row is None or not any(choice["id"] == version for choice in row["choices"]):
            raise LauncherError("Эта версия не входит в список найденных обновлений.")
        info = self.api.version_data(version)
        if info.get("project_id") != project or info.get("id") != version:
            raise LauncherError("Выбранная версия не принадлежит этому моду.")
        return (info.get("changelog") or "")[:8000]

    def _mod_update_selection(self, identifier, scan, selected):
        options, catalog, manifest_cache = self._mod_update_options(identifier, scan)
        if not isinstance(selected, dict):
            raise LauncherError("Некорректный выбор обновлений.")
        expected = {}
        for project, version in selected.items():
            row = options.get(project)
            if row is None or not any(choice["id"] == version for choice in row["choices"]):
                raise LauncherError("В выборе есть версия вне списка обновлений. Проверь обновления ещё раз.")
            expected[project] = row["currentId"]
        return options, catalog, manifest_cache, {key: selected[key] for key in options if key in selected}, expected

    def _mod_test_permissions(self, scan, selected, test_dependencies):
        if test_dependencies is None:
            return frozenset()
        if not isinstance(test_dependencies, list) or len(test_dependencies) > 100:
            raise LauncherError("Некорректное разрешение на бета-версию.")
        permitted = set()
        for token in test_dependencies:
            offer = self.mod_test_offers.get(token) if isinstance(token, str) else None
            if not offer or offer[0] != scan or selected.get(offer[1]) != offer[2]:
                raise LauncherError("Разрешение на бета-версию устарело. Проверь выбранные обновления ещё раз.")
            permitted.add(offer[1:])
        return frozenset(permitted)

    def _cmd_mod_updates_preflight(self, identifier, scan, selected, test_dependencies=None):
        options, catalog, manifest_cache, ordered, expected = self._mod_update_selection(identifier, scan, selected)
        permitted = self._mod_test_permissions(scan, ordered, test_dependencies)
        changes = ModVersionChanges(self._profile(identifier), self.api, manifest_cache)
        betas = []
        try:
            if ordered:
                plan = changes.plan_updates(ordered, expected, catalog=catalog, test_dependencies=permitted)
                checked = plan["fabric_checks"]
                betas = [item["name"] for item in plan["extras"] if item["channel"] == "beta"]
            else:
                checked = changes.check_installed(catalog)
        except ModDependencyUnavailable as exc:
            update = exc.update if exc.update and ordered.get(exc.update[0]) == exc.update[1] else None
            owner = exc.dependent.get("project_id")
            actions = self._mod_conflict_actions(changes.profile, ordered, (update[0],) if update else (owner,),
                                                 show_projects=(owner, update[0]) if update else (owner,))
            if exc.beta and update:
                # The UI can authorize only a version actually offered for the current scan and update.
                offer = (scan, *update, exc.project, exc.beta["id"])
                token = next((token for token, value in self.mod_test_offers.items() if value == offer), None)
                if token is None:
                    token = uuid.uuid4().hex
                    self.mod_test_offers[token] = offer
                actions["beta"] = {"token": token, "project": update[0], "version": update[1], "title": exc.title,
                                   "number": display_mod_version(exc.beta["version_number"], changes.profile)}
            return {"problem": str(exc), "hint": "", **actions}
        except ModVersionConflict as exc:
            repair, hint = changes.suggest(exc, options, catalog)
            preserve = (exc.project, exc.dependent_project) if repair and repair["keep"] else (
                exc.dependent_project, exc.project)
            focus = (exc.project, exc.dependent_project) if exc.dependent_project in ordered and exc.project not in ordered else (
                exc.dependent_project, exc.project)
            actions = self._mod_conflict_actions(changes.profile, ordered, preserve,
                                                 show_projects=focus)
            return {"problem": str(exc), "details": exc.details, "repair": repair, "hint": hint, **actions}
        except ModFileConflict as exc:
            return {"problem": str(exc), "repair": None, "hint": "",
                    **self._mod_conflict_actions(changes.profile, ordered, exc.projects, files=exc.files)}
        except LauncherError as exc:
            return {"problem": str(exc), "repair": None, "hint": ""}
        return {"problem": None, "fabricChecks": checked, "testDependencies": betas}

    def _mod_conflict_actions(self, profile, selected, projects, *, files=(), show_projects=None):
        installed = self.api.installed(profile)
        keep = next((key for key in projects if key in selected and key in installed), None)
        result = {}
        if keep:
            entry = installed[keep]
            result["keep"] = {"project": keep, "title": entry["title"],
                              "version": display_mod_version(entry["version"], profile)}
        filename = None
        if files:
            existing = {name.casefold(): name for name, _, _ in self.api.list_files(profile, installed=installed)}
            filename = next((existing[name.casefold()] for name in files if name.casefold() in existing), None)
        if filename is None:
            for key in projects if show_projects is None else show_projects:
                if key in installed:
                    filename = self.api.file_path(profile, installed[key]["filename"]).name
                    break
        if filename is not None:
            result["targetFile"] = filename
        return result

    def _cmd_mod_updates_plan(self, identifier, scan, selected, test_dependencies=None):
        profile = self._profile(identifier)
        def preview():
            _, catalog, manifest_cache, ordered, expected = self._mod_update_selection(identifier, scan, selected)
            changes = ModVersionChanges(profile, self.api, manifest_cache)
            permitted = self._mod_test_permissions(scan, ordered, test_dependencies)
            plan = changes.plan_updates(ordered, expected, catalog=catalog, test_dependencies=permitted)
            lines = [f"Сборка «{profile.name}» · {profile.edition}"]
            lines.extend(f"Добавить{' отключённую' if not item['enabled'] else ''} зависимость: {item['name']}"
                         f"{' (бета, разрешена для этого обновления)' if item['channel'] == 'beta' else ''}"
                         for item in plan["extras"])
            lines.extend(f"Включить зависимость: {target}" for _, target in plan["switches"])
            lines.extend(plan["fabric_checks"])
            lines.append("Будут применены все выбранные версии вместе. Миры и конфиги не меняются.")

            def apply(_):
                self._max(len(plan["downloads"]))
                changes.apply(plan, self._status, self._progress)
                self.mod_update_scan = None
                self.mod_test_offers.clear()

            return self._confirm(apply, title="Применить обновления модов", label="Обновить выбранные",
                                 modUpdates=plan["versions"], lines=lines)

        return self._job("Проверяю выбранные версии и зависимости…", preview, cancellable=True)

    def _cmd_toggle_mod(self, identifier, filename):
        profile = self._profile(identifier)

        def plan():
            changes, actions = self.api.plan_toggle(profile, filename)
            checks = self.api.dependency_checks(profile)
            if filename.endswith(".disabled"):
                installed = self.api.installed(profile)
                checks.validates_local_changes(
                    (name for name, _, _ in self.api.list_files(profile, installed=installed)), installed, (),
                    [(source.name, target.name) for source, target in changes],
                    {mod["filename"]: actions[1][key] for key, mod in actions[0].items()},
                )
            if len(changes) <= 1 and not actions[0] and not checks.notices:
                self.api.toggle(profile, changes, actions, self._status)
                return None
            return self._confirm(
                lambda _: self.api.toggle(profile, changes, actions, self._status),
                title="Изменить состояние модов", label="Применить",
                lines=[target.name for _, target in changes] + [item["title"] for item in actions[0].values()] + sorted(checks.notices),
            )
        return self._job("Проверяю зависимости…", plan, cancellable=True)

    def _cmd_remove_mod(self, identifier, filename):
        return self._job("Удаляю мод…", lambda: self.api.remove(self._profile(identifier), filename))

    def _cmd_import_mods(self, identifier, paths):
        profile = self._profile(identifier)
        self.api.require_loader(profile)
        files = [open_file("mod_import", path) for path in paths or ()]
        if not files:
            return None

        def plan():
            pending = import_preview(profile, files, self._status)
            return self._confirm(lambda values: pending.apply(values["selected"]), cleanup=pending.close,
                                 title="Проверка импорта модов", label="Импортировать",
                                 entries=[{"name": e.relative.as_posix(), "reason": e.reason, "state": e.state}
                                          for e in pending.entries])
        return self._job("Проверяю файлы…", plan, cancellable=True)

    def _cmd_export_mods(self, identifier, names, path, overwrite=False):
        profile = self._profile(identifier)
        if not names:
            raise LauncherError("Укажи моды для экспорта.")
        target = destination("mod_export", path, overwrite)
        self._job("Экспортирую моды…", lambda: export_mods(profile, names, target, self._status, overwrite=overwrite),
                  cancellable=True)
        return target.name

    def _cmd_appearance(self, identifier=None):
        data = self.appearance.read_settings()
        state, stock = self.looks.state(), self.looks.stock_textures()
        saved, defaults = self.looks.entries(state, stock)
        custom = {item["id"] for item in saved}
        previews, available = {}, []
        for entry in saved + defaults:
            ident, slim = entry["id"], entry["model"] == "slim"
            skin, cape = self.looks.assets(ident, state, stock)
            try:
                thumb = skin_thumbnail(skin, slim)
            except SKIN_ERRORS:
                logging.exception("Could not render saved skin thumbnail")
                skin, thumb = None, skin_thumbnail(None, slim)
            previews[ident] = skin, cape, slim
            available.append(entry | {"thumbnail": thumb, "custom": ident in custom})
        self.look_previews = previews
        return data | {"shared": bool(self.appearance.shared_source), "looks": available,
                       "skin": self.appearance.texture_path("skin").is_file(),
                       "cape": self.appearance.texture_path("cape").is_file(),
                       "active": state["active"] if state["active"] in previews else GAME_LOOK,
                       "enabled": self.appearance.enabled(self._profile(identifier)) if identifier else False}

    def _cmd_avatar(self, yaw=-0.42, pitch=0.16, zoom=1, arms=False, model=None, moving=False, look=None):
        def bound(value, low, high, fallback):
            value = float(value)
            return max(low, min(high, value)) if math.isfinite(value) else fallback
        if look in self.look_previews:
            skin, cape, slim = self.look_previews[look]
            if model in {"default", "slim"}:
                slim = model == "slim"
        else:
            skin, cape, slim = (texture_key(self.appearance.texture_path("skin")),
                                texture_key(self.appearance.texture_path("cape")), model == "slim")
        surfaces = preview_surfaces(skin, cape, slim, bool(arms))
        width, height = (208, 240) if moving else (360, 414)
        preview = project_avatar(surfaces, width, height, bound(yaw, -60, 60, -.42), bound(pitch, -.65, .65, .16),
                                 bound(zoom, .65, 1.65, 1))
        buffer = BytesIO()
        preview.save(buffer, "PNG", compress_level=1)
        return image_data(buffer.getvalue())

    def _cmd_avatar_textures(self, look, model=None):
        if look not in self.look_previews:
            raise LauncherError("Этот скин больше не доступен для предпросмотра.")
        skin, cape, slim = self.look_previews[look]
        if model in {"default", "slim"}:
            slim = model == "slim"
        return avatar_textures(skin, cape, slim)

    def _cmd_texture(self, kind, remove=False, path=None):
        if kind not in {"skin", "cape"}:
            raise LauncherError("Неизвестный тип текстуры.")
        if remove:
            return self._job("Сохраняю внешность…", lambda: self.appearance.clear_texture(kind))
        source = open_file("texture", path)
        self._job("Сохраняю внешность…", lambda: self.appearance.set_texture(kind, source))

    def _cmd_skin_add(self, path):
        source = open_file("texture", path)
        return self._job("Добавляю скин…", lambda: self.looks.add(source))

    def _cmd_skin_copy_default(self, look):
        return self._job("Добавляю образ…", lambda: self.looks.save_default(look))

    def _cmd_skin_edit(self, look, name, model):
        return self._job("Сохраняю образ…", lambda: self.looks.edit(look, name, model))

    def _cmd_skin_cape(self, look, path=None):
        source = open_file("texture", path) if path is not None else None
        return self._job("Сохраняю плащ…", lambda: self.looks.set_cape(look, source))

    def _cmd_skin_delete(self, look):
        return self._job("Удаляю скин…", lambda: self.looks.delete(look))

    def _cmd_skin_equip(self, look, identifier=None, enabled=False):
        def apply():
            profile = self._profile(identifier) if identifier else None
            self.looks.equip(look)
            if self.appearance.shared_source:
                try:
                    self.appearance.publish(self.settings["nickname"], self._status)
                except SKIN_ERRORS:
                    logging.exception("Could not publish equipped skin")
                    return {"synced": False}
            elif profile:
                self.appearance.set_enabled(profile, bool(enabled))
            return {"synced": True}
        return self._job("Применяю скин…", apply)

    def _cmd_save_appearance(self, model, identifier=None, enabled=False):
        if model not in {"default", "slim"}:
            raise LauncherError("Неизвестная модель рук.")
        def apply():
            self.appearance.set_model(model)
            if self.appearance.shared_source:
                self.appearance.publish(self.settings["nickname"], self._status, force=True)
            elif identifier:
                self.appearance.set_enabled(self._profile(identifier), bool(enabled))
        return self._job("Применяю внешность…", apply)


def main(data_dir=DATA_DIR):
    import webview
    from webview.dom import DOMEventHandler

    data_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=data_dir / "launcher.log", encoding="utf-8", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    if installed_directory() and installation_running(data_dir):
        return
    with (data_dir / ".launcher.lock").open("a+b") as lock:
        try:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            notice = webview.create_window(
                "Minecraft Launcher", str(PROJECT / "desktop_ui" / "already-open.html"),
                width=440, height=258, resizable=False, frameless=True, easy_drag=False,
                background_color="#242529",
            )

            def close_notice():
                notice.destroy()

            notice.expose(close_notice)
            webview.start(gui="edgechromium", icon=str(WINDOW_ICON))
            return
        if installed_directory() and installation_running(data_dir):
            return
        desktop = Desktop(data_dir)
        desktop.window = webview.create_window(
            "Minecraft Launcher", str(PROJECT / "desktop_ui" / "index.html"),
            width=1280, height=800, min_size=(860, 600), frameless=True, easy_drag=False,
            background_color="#17181b", text_select=True,
        )
        desktop.window.expose(desktop.invoke)
        desktop.window.events.closing += desktop._can_close

        def drop(event):
            paths = [item["pywebviewFullPath"] for item in event["dataTransfer"].get("files", [])
                     if item.get("pywebviewFullPath")]
            if paths:
                desktop.window.run_js(f"window.launcherDrop?.({json.dumps(paths)})")

        def bind_drop():
            desktop.window.dom.document.events.drop += DOMEventHandler(drop, prevent_default=True)

        desktop.window.events.loaded += bind_drop
        try:
            webview.start(gui="edgechromium", icon=str(WINDOW_ICON))
        finally:
            desktop._discard()


if __name__ == "__main__":
    main()
