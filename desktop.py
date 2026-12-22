"""Windows launcher with a local WebView2 interface."""
from __future__ import annotations

import json
import logging
from logging.handlers import RotatingFileHandler
import msvcrt
import os
import sys
import time
import threading
import uuid
import webbrowser
from ctypes import Structure, byref, c_ulong, c_ulonglong, sizeof, windll
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

import metadata_store
import portable
from appearance import AppearanceStore
from desktop_appearance import AppearanceCommands, SKIN_ERRORS
from desktop_packs import PackManager
from desktop_covers import Covers, CoverCommands, cover_summary
from desktop_tools import BuildTools
from world_backups import find_world
from worlds import world_compatibility
from build_archives import export_build, import_build, inspect_build
from build_profiles import BuildStore
from game_diagnostics import diagnose, diagnose_game
from desktop_files import browse, destination, directory, open_file, places, save_target
from launcher_core import Game, LauncherError, Modrinth, read_json, write_json
from launcher_update import LauncherUpdater, RELEASES_URL, apply_portable_update, installation_running, installed_directory
from desktop_mods import ModCommands
from mod_versioning import ModVersionChanges
from operation import Operation, OperationCancelled, checkpoint, finish_operation, operation_context
from skin_library import SkinLibrary
from preferences import THEMES, export_preferences, import_preferences, launcher_theme

PROJECT = Path(__file__).resolve().parent
WINDOW_ICON = PROJECT / "assets" / "launcher.ico"
PORTABLE = portable.portable_root()
DATA_DIR = PROJECT / "data"
if PORTABLE:
    DATA_DIR = PORTABLE / "data"
elif getattr(sys, "frozen", False):
    DATA_DIR = Path(os.environ["LOCALAPPDATA"]) / "MinecraftLauncher"


def memory_mib():
    class MemoryStatus(Structure):
        _fields_ = [("length", c_ulong), ("load", c_ulong),
                    ("total", c_ulonglong), ("other", c_ulonglong * 6)]
    status = MemoryStatus()
    status.length = sizeof(status)
    return status.total // 1024**2 if windll.kernel32.GlobalMemoryStatusEx(byref(status)) else 0


def recommended_memory(total):
    return min(4096, max(1024, (total // 512) * 256)) if total else 4096


class Desktop(CoverCommands, AppearanceCommands, BuildTools, PackManager, ModCommands):
    def __init__(self, base: Path, service_config=PROJECT / "skin-service.json"):
        self.base = base
        self.updater = LauncherUpdater(base, PORTABLE or installed_directory(), portable_mode=bool(PORTABLE))
        self.update_closing = False
        self.game = Game(base)
        self.store = BuildStore(base)
        self.api = Modrinth()
        self.appearance = AppearanceStore(base, service_config)
        self.looks = SkinLibrary(self.appearance, self.game.shared / "versions")
        self.look_previews = {}
        self.settings_path = base / "settings.json"
        try:
            metadata_store.recover(self.settings_path)
            data = read_json(self.settings_path, {})
        except (OSError, ValueError):
            logging.exception("Could not load preferences")
            data = {}
        self.settings = data if isinstance(data, dict) else {}
        self.physical_memory = memory_mib()
        if not isinstance(self.settings.get("nickname"), str):
            self.settings["nickname"] = "Player"
        memory = str(self.settings.get("memory", ""))
        if not (memory.isascii() and memory.isdigit() and len(memory) <= 5 and 1024 <= int(memory) <= 32768):
            self.settings["memory"] = str(recommended_memory(self.physical_memory))
        if not isinstance(self.settings.get("java_path"), str):
            self.settings["java_path"] = ""
        overrides = self.settings.get("build_java")
        if not isinstance(overrides, dict) or not all(isinstance(v, str) for v in overrides.values()):
            self.settings["build_java"] = {}
        if PORTABLE:
            self.settings = portable.java_settings(self.settings, base, loading=True)
        self.profiles = {item.id: item for item in self.store.scan()}
        self.recovered = []
        for item in self.profiles.values():
            try:
                if ModVersionChanges(item, self.api).recover():
                    self.recovered.append(item.name)
            except (LauncherError, OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
                self.store.warn(item.directory, exc)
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
        self.running_backup = None
        self.process_lock = threading.Lock()
        self.exit_notice = None
        self.window = None
        self.maximized = False
        self.gate = threading.Lock()
        self.operation = None
        self.searches = {}
        self.search_lock = threading.Lock()
        self.library_lock = threading.Lock()
        self.mod_caches = {}
        self.pack_projects = {}
        self.pack_details = {}
        self.pending = None
        self.pending_lock = threading.Lock()
        self.mod_update_scan = None
        self.mod_test_offers = {}
        self._init_tools()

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
        except LauncherError as exc:
            logging.info("Desktop action declined (%s): %s", action, exc)
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            logging.exception("Desktop action failed: %s", action)
            return {"ok": False, "error": str(exc) or type(exc).__name__}

    def _profile(self, identifier):
        profile = self.profiles.get(identifier)
        if profile is None:
            raise LauncherError("Сборка не найдена.")
        return profile

    def _save(self, **changes):
        settings = self.settings | changes
        write_json(self.settings_path, portable.java_settings(settings, self.base) if PORTABLE else settings)
        self.settings.update(changes)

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
        outcome = "Ошибка"
        started = time.monotonic()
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
                    outcome = "Готово"
                    return result
                except Exception:
                    checkpoint()
                    raise
        finally:
            if operation is not None:
                if operation.state() == "cancelling":
                    outcome = "Отменено"
                operation.close()
                self.downloads.insert(0, dict(title=text, detail=self.status, outcome=outcome,
                                              date=int(time.time()), seconds=round(time.monotonic()-started),
                                              transfers=operation.transfers()))
                del self.downloads[40:]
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
            if last:
                self._track(last, start=False)
            self.status = "" if code == 0 else f"Minecraft завершился с кодом {code}."
            if code != 0:
                self.exit_notice = {"failed": last, "exitMessage": self.status}
                if self.running_backup:
                    self.exit_notice["worldBackup"], self.exit_notice["worldFolder"] = self.running_backup
            self.running_backup = None

    def _cmd_activity(self):
        with self.process_lock:
            self._reap_game()
            notice, self.exit_notice = self.exit_notice, None
            result = self._activity() | (notice or {})
        if notice and notice["failed"] in self.profiles:
            try:
                identifier = notice["failed"]
                result["diagnosis"] = diagnose_game(
                    self._profile(identifier).directory, self._cmd_log(identifier),
                    self.stats.get(identifier, {}).get("date"))
            except OSError:
                result["diagnosis"] = diagnose("")
        return result

    def _activity(self):
        operation = self.operation
        state = operation.state() if operation else None
        maximum = self.maximum
        return {"status": self.status, "busy": self.gate.locked(), "running": self.running,
                "progress": self.progress / maximum if maximum else None,
                "operation": operation.id if state in {"working", "cancelling"} else None,
                "transfers": operation.transfers() if operation else None,
                "cancelling": state == "cancelling"}

    def _runtime(self, profile, *, repair=False):
        if profile.loader == "vanilla" and self.appearance.shared_source:
            candidates = profile.skin_runtimes()
            for candidate in candidates:
                if self.game.installed_version(candidate) and self.appearance.has_skin_loader(candidate):
                    return candidate
            for candidate in candidates:
                if self.game.installed_version(candidate) or (repair and candidate.receipt.is_file()):
                    return candidate
        return profile

    def _profile_view(self, profile):
        runtime = self._runtime(profile)
        last = self.stats.get(profile.id, {}).get("last") or getattr(self.game, "last_launch", {})
        return {"id": profile.id, "name": profile.name, "version": profile.version,
                "cover": cover_summary(profile),
                "loader": profile.loader, "edition": profile.edition, "memory": profile.memory,
                "installed": bool(self.game.installed_version(runtime)), "runtime": runtime.loader,
                "javaOverride": self.settings.get("build_java", {}).get(profile.id),
                "lastLaunch": last if last.get("profile") == profile.id else None,
                "log": (profile.directory / "stdout.log").is_file()}

    def _cmd_snapshot(self):
        profiles = list(self.profiles.values())
        views = [self._profile_view(p) for p in profiles]
        recent = self.settings["recent_builds"]
        featured = (recent[0] if recent else None) or self.settings.get("selected_build")
        if views:
            i = next((i for i, p in enumerate(profiles) if p.id == featured), 0)
            profile = profiles[i]
            views[i]["lastPlayed"] = self.stats.get(profile.id, {}).get("date")
            if profile.loader != "vanilla":
                views[i]["modCount"] = self._active_mod_count(profile)
        return {"profiles": views, "face": self._profile_face(),
            "nickname": self.settings["nickname"], "memory": self.settings["memory"],
            "java": self.settings["java_path"], "selected": self.settings.get("selected_build"),
            "physicalMemory": self.physical_memory, "recommendedMemory": recommended_memory(self.physical_memory),
            "reduceMotion": bool(self.settings.get("reduce_motion")),
            "theme": launcher_theme(self.settings),
            "portable": bool(PORTABLE), "canCreatePortable": bool(getattr(sys, "frozen", False)),
            "autoUpdate": bool(self.settings.get("auto_update", True)),
            "launcherUpdate": self.updater.snapshot(),
            "skinService": bool(self.appearance.shared_source),
            "recovered": self.recovered,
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
            failed = []
            if refresh or not versions:
                try:
                    versions = self.game.refresh_catalog()
                except (LauncherError, OSError, ValueError):
                    if not versions:
                        raise
                    logging.exception("Using the cached Minecraft catalog")
                    failed.append("Minecraft")
            if refresh or not loaders:
                loaders, unavailable = self.game.refresh_loaders()
                failed.extend(unavailable)
            supported = {key: set(items) for key, items in loaders.items()}
            selectable = [{"id": item["id"], "type": item["type"]}
                          for item in versions if item.get("type") in {"release", "snapshot"}]
            return {"versions": selectable, "failed": failed,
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
        self._job("Сохраняю настройки…", lambda: self._save(auto_update=bool(enabled)), allow_running=True)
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
                raise LauncherError("Не удалось запустить обновление. Проверь launcher.log или повтори вручную.") from None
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

    def _cmd_theme(self, theme):
        if not isinstance(theme, str) or theme not in THEMES:
            raise LauncherError("Неизвестная тема лаунчера.")
        self._job("Сохраняю тему…", lambda: self._save(theme=theme), allow_running=True)
        return theme

    def _cmd_settings(self, nickname, memory, java="", reduce_motion=None):
        def save():
            ram = int(memory)
            self.game.validate_launch_settings(nickname.strip(), ram)
            self.game.custom_java(java)
            changes = dict(nickname=nickname.strip(), memory=str(ram), java_path=java)
            if reduce_motion is not None:
                changes["reduce_motion"] = bool(reduce_motion)
            self._save(**changes)
        return self._job("Сохраняю настройки…", save)

    def _cmd_create_portable(self, path, identifiers):
        if not getattr(sys, "frozen", False):
            raise LauncherError("Создать переносную копию можно из собранного лаунчера.")
        if not path or not isinstance(identifiers, list):
            raise LauncherError("Выбери папку для копии.")

        def copy():
            profiles = [self._profile(key) for key in dict.fromkeys(identifiers)]
            try:
                return portable.create_copy(Path(sys.executable).parent, self.base, self.settings,
                                            profiles, directory(path), self._callbacks())
            except OSError as exc:
                raise LauncherError(f"Не удалось создать копию. Проверь доступ к папке и место на диске. {exc}") from exc

        return self._job("Создаю переносную копию…", copy, cancellable=True)

    def _cmd_export_preferences(self, path, overwrite=False):
        target = destination("prefs_export", path, overwrite)
        if target.resolve().is_relative_to(self.base.resolve()):
            raise LauncherError("Сохрани настройки за пределами папки данных лаунчера.")
        return self._job("Экспортирую настройки…", lambda: export_preferences(self.settings, target, overwrite))

    def _cmd_import_preferences(self, path):
        prefs = import_preferences(open_file("prefs_import", path))

        def apply(_):
            finish_operation()
            self._save(**prefs)

        return self._confirm(apply, title="Восстановить настройки", label="Восстановить", lines=[
            f"Ник — {prefs['nickname']}", f"Память — {prefs['memory']} МБ",
            "Автообновление " + ("включено" if prefs["auto_update"] else "выключено"),
            "Анимации " + ("сокращены" if prefs["reduce_motion"] else "включены"),
            *([f"Тема — {THEMES[prefs['theme']]}"] if "theme" in prefs else []),
            "Сборки, скины и путь к Java останутся без изменений.",
        ])

    def _cmd_pick_java(self, path):
        result = open_file("java", path)
        if result.name.casefold() not in {"java.exe", "javaw.exe"}:
            raise LauncherError("Выбери java.exe или javaw.exe.")
        return str(result)

    def _cmd_copy(self, identifier, name, worlds):
        def duplicate():
            source = self._profile(identifier)
            copied = self.store.copy(source, name, worlds)
            try:
                Covers(source).copy_to(copied)
            except (OSError, LauncherError):
                logging.warning("Could not copy optional profile artwork", exc_info=True)
            return self._changes(copied)
        return self._job("Копирую сборку…", duplicate, cancellable=True)

    def _cmd_delete(self, identifier):
        def remove():
            self._protect(self._profile(identifier), "Перед удалением сборки")
            finish_operation()
            self.store.delete(self._profile(identifier))
            self.profiles.pop(identifier)
            self.settings["recent_builds"] = [key for key in self.settings["recent_builds"] if key != identifier]
            if self.settings["selected_build"] == identifier:
                self.settings["selected_build"] = next(iter(self.profiles), None)
            self._save()
        return self._job("Удаляю сборку…", remove, cancellable=True)

    def _cmd_trash(self):
        return [{"id": p.id, "name": p.name, "edition": p.edition} for p in self.store.deleted_profiles().values()]

    def _cmd_restore_build(self, identifier):
        def restore():
            if identifier in self.profiles:
                raise LauncherError("В библиотеке уже есть эта сборка.")
            return self._changes(self.store.from_trash(identifier))
        return self._job("Восстанавливаю сборку…", restore)

    def _cmd_purge_build(self, identifier):
        def purge():
            profile = self.store.deleted_profiles().get(identifier)
            if not profile:
                raise LauncherError("Сборка не найдена в корзине.")
            self.backups.protect(profile, self._status, "Перед очисткой корзины", purge=True)
            finish_operation()
            self.store.from_trash(identifier, purge=True)
            self.mod_caches.pop(identifier, None)
            self.settings["build_java"].pop(identifier, None)
            self.stats.pop(identifier, None)
            try:
                write_json(self.stats_path, self.stats)
                self._save()
                (self.base / "mod-cache" / (identifier + ".json")).unlink(missing_ok=True)
            except OSError:
                logging.exception("Could not remove cached build data")
        return self._job("Удаляю сборку из корзины…", purge, cancellable=True)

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
        pinned = self.store.save(replace(profile, loader_version=version))
        self.profiles[profile.id] = pinned
        return pinned

    def _cmd_repair(self, identifier):
        def repair():
            profile = self._pin(self._profile(identifier))
            runtime = self._runtime(profile, repair=True)
            messages = []
            for path in dict.fromkeys((profile.receipt, profile.mods_receipt, runtime.receipt, runtime.mods_receipt)):
                if message := metadata_store.recover(path):
                    messages.append(message)
            self.game.install(runtime, self._callbacks(), java_path=self._java(profile), repair=True)
            finish_operation()
            self._changes(profile)
            return {"runtime": runtime.loader, "messages": messages}
        return self._job("Проверяю файлы игры…", repair, cancellable=True)

    def _skin_runtime(self, profile, java):
        preferred = self._runtime(profile)
        candidates = [profile] if profile.loader != "vanilla" else sorted(
            profile.skin_runtimes(), key=lambda item: item != preferred,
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

    def _cmd_play(self, identifier, skin_service=True, world=None, world_mode=None):
        def launch():
            profile = self._pin(self._profile(identifier))
            ModVersionChanges(profile, self.api).recover()
            nickname, java = self.settings["nickname"], self._java(profile)
            backup = None
            launch_world = world
            if world is not None:
                saved = find_world(profile, world)
                state, message = world_compatibility(self.game, profile, saved)
                if state == "block" or not self.game.quick_play_supported(profile):
                    raise LauncherError(message or "Быстрый запуск мира недоступен.")
                if world_mode not in (None, "original", "copy") or (state == "warn" and world_mode is None):
                    raise LauncherError("Выбери запуск копии или подтверди открытие оригинала.")
                backup = self.backups.save(profile, saved, "Перед быстрым запуском", self._status,
                                           self.backups.list(), verify=True)
            ram = profile.memory if profile.memory is not None else int(self.settings["memory"])
            self.game.validate_launch_settings(nickname, ram)
            self.game.custom_java(java)
            runtime = profile
            warnings = []
            if skin_service and self.appearance.shared_source:
                try:
                    if self._needs_skin_consent():
                        if any(self.appearance.texture_path(k).is_file() for k in ("skin", "cape")):
                            warnings.append("Для публикации под этим ником открой «Персонаж» и нажми «Применить».")
                    else:
                        self.appearance.publish(nickname, self._status, timeout=5)
                        self.settings["skin_sync"] = None
                except SKIN_ERRORS as exc:
                    logging.exception("Could not publish appearance")
                    self.settings["skin_sync"] = str(exc)
                    warnings.append(f"Внешность не опубликована. {exc}")
                try:
                    runtime = self._skin_runtime(profile, java)
                    self.appearance.sync_game(runtime, nickname)
                except SKIN_ERRORS:
                    logging.exception("Could not apply shared appearance")
                    warnings.append("Общие скины недоступны. Игра запущена с исходным загрузчиком.")
                    runtime = profile
            else:
                try:
                    self.appearance.sync_game(profile, nickname, include_shared=False)
                except SKIN_ERRORS:
                    logging.exception("Could not apply local appearance")
            options = {}
            if backup and world_mode == "copy":
                base = world[:80]
                launch_world = base + " (копия)"
                index = 2
                while (saved.directory.parent / launch_world).exists():
                    checkpoint()
                    launch_world = f"{base} (копия {index})"
                    index += 1
                options["world_copy"] = self.backups.publish_world(self.game, profile, backup, launch_world)
            if launch_world:
                options["world"] = launch_world
            process, _, quick_play = self.game.launch(runtime, nickname, ram, self._callbacks(), java_path=java,
                                                      **options)
            with self.process_lock:
                self.process = process
                self.running = profile.id
                self.running_backup = (backup, world) if quick_play and backup else None
                self._track(profile.id, start=True)
            self.status = ""
            self.settings["recent_builds"] = list(dict.fromkeys([profile.id, *self.settings["recent_builds"]]))[:8]
            self._changes(profile)
            return {"warnings": warnings, "runtime": runtime.loader}
        return self._job("Запускаю Minecraft…", launch, cancellable=True)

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

def prepare_webview():
    """Defer WebView2 controller creation until WinForms can dispatch messages.

    pywebview 6.2.1 starts initialization inside the BrowserForm constructor.
    Scope the adapter to its WebView2 factory, including the second-instance notice.
    """
    from webview.platforms import edgechromium
    from System import Action
    control = edgechromium.WebView2
    if getattr(control, "_launcher_deferred", False):
        return

    class DeferredWebView(control):
        _launcher_deferred = True

        def EnsureCoreWebView2Async(self, environment):
            def start():
                if not self.IsDisposed:
                    control.EnsureCoreWebView2Async(self, environment)
            self.BeginInvoke(Action(start))

    edgechromium.WebView2 = DeferredWebView


def fit_work_area(window):
    """Clamp the startup size after WinForms has scaled it to the monitor DPI."""
    from System.Windows.Forms import Cursor, Screen

    form = window.native
    area = Screen.FromPoint(Cursor.Position).WorkingArea
    if form.Width > area.Width:
        form.Width = area.Width
    if form.Height > area.Height:
        form.Height = area.Height


class WebViewStartup(logging.Handler):
    """pywebview logs asynchronous controller failures instead of raising them."""
    def __init__(self, window):
        super().__init__(logging.ERROR)
        self.window = window
        self.failed = threading.Event()

    def emit(self, record):
        if record.getMessage().startswith("WebView2 initialization failed") and not self.failed.is_set():
            self.failed.set()
            threading.Thread(target=self.window.destroy, daemon=True).start()


def webview_error(data_dir):
    windll.user32.MessageBoxW(
        None, "Не удалось запустить интерфейс лаунчера. Установи или восстанови "
              "Microsoft Edge WebView2 Runtime и запусти лаунчер снова.\n\n"
              f"Журнал ошибок — {data_dir / 'launcher.log'}",
        "Minecraft Launcher", 0x10)


def main(data_dir=DATA_DIR):
    import webview
    from webview.dom import DOMEventHandler

    if PORTABLE:
        try:
            portable.check_writable(PORTABLE)
        except OSError:
            windll.user32.MessageBoxW(None, "Не удаётся записать данные Portable. Распакуй лаунчер "
                                      "в папку с правом записи и запусти снова.", "Minecraft Launcher", 0x10)
            return
    data_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(handlers=[RotatingFileHandler(data_dir / "launcher.log", maxBytes=2 * 1024**2,
                                                     backupCount=3, encoding="utf-8", delay=True)],
                        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if (PORTABLE or installed_directory()) and installation_running(data_dir):
        return
    try:
        prepare_webview()
    except (ImportError, OSError, RuntimeError):
        logging.exception("Could not load WebView2")
        return webview_error(data_dir)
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
        if (PORTABLE or installed_directory()) and installation_running(data_dir):
            return
        desktop = Desktop(data_dir)
        desktop.window = webview.create_window(
            "Minecraft Launcher", str(PROJECT / "desktop_ui" / "index.html"),
            width=1280, height=840, min_size=(860, 600), frameless=True, easy_drag=False,
            background_color="#17181b", text_select=True,
        )
        desktop.window.expose(desktop.invoke)
        desktop.window.events.before_show += fit_work_area
        desktop.window.events.closing += desktop._can_close

        def drop(event):
            paths = [item["pywebviewFullPath"] for item in event["dataTransfer"].get("files", [])
                     if item.get("pywebviewFullPath")]
            if paths:
                desktop.window.run_js(f"window.launcherDrop?.({json.dumps(paths)})")

        def bind_drop():
            desktop.window.dom.document.events.drop += DOMEventHandler(drop, prevent_default=True)

        desktop.window.events.loaded += bind_drop
        startup = WebViewStartup(desktop.window)
        logger = logging.getLogger("pywebview")
        logger.addHandler(startup)
        try:
            webview.start(gui="edgechromium", icon=str(WINDOW_ICON), storage_path=str(data_dir / "webview"))
        except webview.errors.WebViewException:
            logging.exception("WebView2 could not start")
            startup.failed.set()
        finally:
            logger.removeHandler(startup)
            desktop._discard()
    if startup.failed.is_set():
        webview_error(data_dir)


if __name__ == "__main__":
    if PORTABLE and len(sys.argv) == 3 and sys.argv[1] == "--apply-portable-update":
        apply_portable_update(PORTABLE, int(sys.argv[2]))
    else:
        main()
