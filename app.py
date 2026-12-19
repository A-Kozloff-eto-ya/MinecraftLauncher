from __future__ import annotations

import logging
import msvcrt
import os
import queue
import sys
import threading
import tkinter as tk
from dataclasses import replace
from http.client import HTTPException
from pathlib import Path
from tkinter import ttk

from minecraft_launcher_lib.exceptions import ExternalProgramError, InvalidChecksum
from PIL import Image, ImageTk
from tkinterdnd2 import COPY, DND_FILES, REFUSE_DROP, TkinterDnD

from appearance import AppearanceStore
from avatar_page import AvatarPage
from build_profiles import BuildStore
from build_ui import BuildsPage, Form, setting_field
from file_picker import choose_path
from launcher_core import Game, LOADERS, LauncherError, Modrinth, read_json, write_json
from library_ui import LibraryPage
from local_mods import MOD_SUFFIXES
from mod_catalog import ModCatalog
from pixel_ui import (
    CARD, EDGE, INK, MOSS, MUTED, RAIL, SOIL, STONE, TINT, InlinePanel, build_icon, button, button_style, configure_theme, face, icon,
    message_view, raised_panel, show_dialog,
)


PROJECT_DIR = Path(__file__).resolve().parent
LAUNCHER_ICON = PROJECT_DIR / "assets" / "launcher.ico"
DATA_DIR = (Path(os.environ["LOCALAPPDATA"]) / "MinecraftLauncher"
            if getattr(sys, "frozen", False) else PROJECT_DIR / "data")
APP_TITLE = "Лаунчер Minecraft"
SKIN_SETUP_ERRORS = (LauncherError, OSError, ValueError, HTTPException, ExternalProgramError, InvalidChecksum)


class LauncherWindow:
    def __init__(self, root: tk.Tk, data_dir: Path):
        self.root = root
        self.game = Game(data_dir)
        self.store = BuildStore(data_dir)
        self.modrinth = Modrinth()
        self.appearance = AppearanceStore(data_dir, PROJECT_DIR / "skin-service.json")
        self.settings_path = data_dir / "settings.json"
        try:
            settings = read_json(self.settings_path, {})
        except (OSError, ValueError):
            logging.exception("Settings could not be loaded")
            settings = {}
        self.saved_settings = settings if isinstance(settings, dict) else {}
        settings = self.saved_settings
        self.events = queue.Queue()
        self.catalog = self.game.cached_catalog()
        self.loader_catalog = self.game.loader_catalog()
        self.busy = False
        self.process = None
        self.running_build_id = None
        self.active_page = None
        self.profiles = {profile.id: profile for profile in self.store.scan()}
        recent = settings.get("recent_builds")
        self.recent_builds = []
        if isinstance(recent, list):
            self.recent_builds = list(dict.fromkeys(
                item for item in recent if isinstance(item, str) and item in self.profiles
            ))[:8]
        self.selected_id = settings.get("selected_build")
        if not isinstance(self.selected_id, str) or self.selected_id not in self.profiles:
            loader = settings.get("loader")
            legacy = next((profile.id for profile in self.profiles.values()
                           if (profile.version, profile.loader) ==
                           (settings.get("version"), LOADERS.get(loader) if isinstance(loader, str) else None)), None)
            self.selected_id = legacy or next(iter(self.profiles), None)
        self.nickname = tk.StringVar(value=settings.get("nickname", "Player"))
        self.memory = tk.StringVar(value=settings.get("memory", "4096"))
        self.java_path = tk.StringVar(value=settings.get("java_path", ""))
        self.status = tk.StringVar(value="Готово")
        self.root.title(APP_TITLE)
        self.root.geometry("1180x760")
        self.root.minsize(910, 640)
        self.root.configure(bg=SOIL)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        configure_theme(root)
        self.build_widgets()
        self.refresh_activity()
        self.select_build(self.selected_id, show_overview=False)
        self.show_page("library")
        if self.store.warnings:
            self.status.set("Часть старых данных требует проверки. Подробности в launcher.log.")
        if isinstance(self.root, TkinterDnD.Tk):
            self.root.drop_target_register(DND_FILES)
            self.root.dnd_bind("<<Drop>>", self.on_drop)
            self.mods.import_view.drop_target_register(DND_FILES)
            self.mods.import_view.dnd_bind("<<Drop>>", self.on_drop)
        self.root.after(55, self.poll_events)

    @property
    def locked(self):
        return self.busy or self.process is not None

    def build_widgets(self):
        workspace = tk.Frame(self.root, bg=STONE)
        workspace.pack(side="top", fill="both", expand=True)
        sidebar = tk.Frame(workspace, bg=RAIL, padx=12, pady=14, width=202)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        tk.Frame(workspace, bg=EDGE, width=1).pack(side="left", fill="y")
        brand = tk.Frame(sidebar, bg=RAIL)
        brand.pack(fill="x", padx=3, pady=(0, 22))
        try:
            with Image.open(LAUNCHER_ICON) as artwork:
                artwork.size = (32, 32)
                self.brand_icon = ImageTk.PhotoImage(artwork, master=brand)
        except (OSError, ValueError):
            self.brand_icon = icon(brand, "cube", 35, INK, MOSS)
        tk.Label(brand, bg=RAIL, image=self.brand_icon, borderwidth=0).pack(side="left", padx=(0, 9))
        brand_text = tk.Frame(brand, bg=RAIL)
        brand_text.pack(side="left")
        ttk.Label(brand_text, text="Minecraft", style="Rail.TLabel", font=face(11, True)).pack(anchor="w")
        ttk.Label(brand_text, text="Лаунчер", style="RailCaption.TLabel").pack(anchor="w")
        ttk.Label(sidebar, text="НАВИГАЦИЯ", style="RailCaption.TLabel").pack(
            anchor="w", padx=10, pady=(0, 5))

        self.navigation = {}
        self.nav_icons = {}
        self.page_titles = {"library": "Играть", "discover": "Каталог модов",
                            "avatar": "Персонаж", "settings": "Настройки"}
        for page, glyph in (("library", "play"), ("discover", "compass"),
                            ("avatar", "shirt"), ("settings", "settings")):
            normal = icon(sidebar, glyph, 19, MUTED)
            self.nav_icons[page] = normal, icon(sidebar, glyph, 19, "#72eba4")
            control = button(sidebar, f"   {self.page_titles[page]}",
                             lambda page=page: self.show_page(page), "RailButton", image=normal, compound="left")
            control.pack(side="bottom" if page == "settings" else "top", fill="x", pady=(0, 4))
            self.navigation[page] = control
        add = button(sidebar, "   Новая сборка", lambda: self.builds.open_create(), "RailButton",
                     image=icon(sidebar, "plus", 19, MUTED), compound="left")
        add.pack(side="bottom", fill="x", pady=(0, 4))
        ttk.Separator(sidebar, orient="horizontal").pack(fill="x", pady=(13, 12))
        ttk.Label(sidebar, text="БЫСТРЫЙ ДОСТУП", style="RailCaption.TLabel").pack(
            anchor="w", padx=10, pady=(0, 5))
        self.shortcuts = tk.Frame(sidebar, bg=RAIL)
        self.shortcuts.pack(fill="x")

        work = tk.Frame(workspace, bg=STONE)
        work.pack(side="left", fill="both", expand=True)
        header = tk.Frame(work, bg=RAIL, padx=23, pady=7)
        header.pack(fill="x")
        self.breadcrumb = ttk.Label(header, style="Rail.TLabel", font=face(10, True))
        self.breadcrumb.pack(side="left")
        button(header, "", lambda: self.show_page("settings"), "RailButton", textvariable=self.nickname,
               image=icon(header, "person", 24, "#83f2b1", TINT), compound="left").pack(side="right")
        ttk.Separator(work, orient="horizontal").pack(fill="x")

        footer = tk.Frame(work, bg=RAIL, padx=24, pady=7)
        footer.pack(side="bottom", fill="x")
        ttk.Separator(work, orient="horizontal").pack(side="bottom", fill="x")
        self.progress = ttk.Progressbar(footer, length=152)
        self.status_marker = tk.Label(footer, text="●", bg=RAIL, fg=MOSS, borderwidth=0, font=face(8))
        self.status_marker.pack(side="left", padx=(0, 7))
        ttk.Label(footer, textvariable=self.status, style="RailMuted.TLabel").pack(side="left", fill="x", expand=True)

        content = tk.Frame(work, bg=STONE)
        content.pack(fill="both", expand=True)
        main = tk.Frame(content, bg=STONE, padx=24, pady=20)
        self.builds = BuildsPage(self, main)
        self.mods = ModCatalog(self, self.builds.mods_page)
        self.library = LibraryPage(self, content)
        self.avatar_page = tk.Frame(main, bg=STONE)
        self.avatar = AvatarPage(self, self.avatar_page, self.appearance)
        self.general_page = tk.Frame(main, bg=STONE)
        self.build_general_settings()
        self.pages = {"library": self.library.page, "game": self.builds.page,
                      "avatar": self.avatar_page, "settings": self.general_page}
        self.content_frame = main
        self.sidebar_create = add
        self.status.trace_add("write", self.refresh_activity)

    def refresh_activity(self, *_):
        self.status_marker.configure(fg=MOSS if self.locked else MUTED)
        if self.busy and not self.progress.winfo_manager():
            self.progress.pack(side="right", padx=(12, 0), before=self.status_marker)
        elif not self.busy:
            self.progress.pack_forget()

    def refresh_shortcuts(self):
        for child in self.shortcuts.winfo_children():
            child.destroy()
        keys = dict.fromkeys([self.selected_id, *self.recent_builds])
        available = [self.profiles[key] for key in keys if key in self.profiles][:3]
        for profile in available:
            name = profile.name if len(profile.name) <= 15 else profile.name[:14] + "…"
            style = "ActiveRailButton" if profile.id == self.selected_id and self.active_page in {"game", "mods"} else "RailButton"
            control = button(self.shortcuts, f"   {name}", lambda key=profile.id: self.select_build(key),
                             style, image=build_icon(self.shortcuts, profile.loader, 23), compound="left")
            control.pack(fill="x", pady=(0, 3))
        if not available:
            ttk.Label(self.shortcuts, text="Пока нет сборок", style="RailMuted.TLabel").pack(anchor="w", padx=10)

    def show_page(self, name):
        target = "game" if name in {"mods", "discover"} else name
        self.active_page = name
        active_nav = "library" if name in {"game", "mods"} else name
        for key, nav in self.navigation.items():
            active = key == active_nav
            nav.configure(style=button_style(nav.master, "ActiveRailButton" if active else "RailButton"),
                          image=self.nav_icons[key][active])
        for page in self.pages.values():
            page.pack_forget()
        if target == "library":
            self.content_frame.pack_forget()
        else:
            self.content_frame.pack(fill="both", expand=True)
        self.mods.visible = False
        self.pages[target].pack(fill="both", expand=True)
        self.refresh_breadcrumb()
        self.refresh_shortcuts()
        if name in {"mods", "discover"}:
            self.builds.show_tab("mods", discover=name == "discover")
        elif name == "game":
            self.builds.show_tab(self.builds.tab)
        elif name == "library":
            self.library.render()
        elif name == "avatar":
            self.avatar.update_controls()

    def refresh_breadcrumb(self):
        profile = self.current_profile()
        name = self.page_titles.get(self.active_page, "Играть")
        if self.active_page in {"game", "mods"} and profile:
            short = profile.name if len(profile.name) < 37 else profile.name[:35] + "…"
            name = f"Сборки   /   {short}"
        self.breadcrumb.configure(text=name)

    def current_profile(self):
        return self.profiles.get(self.selected_id)

    def select_build(self, identifier, *, show_overview=True):
        changed = identifier != self.selected_id
        self.selected_id = identifier
        if show_overview:
            self.builds.tab = "overview"
        if show_overview or changed:
            self.mods.visible = False
        profile = self.current_profile()
        self.mods.set_profile(profile)
        if show_overview and profile:
            self.show_page("game")
        elif show_overview:
            self.show_page("library")
        else:
            self.builds.render_details()
            self.refresh_breadcrumb()
            self.refresh_shortcuts()
        self.avatar.update_controls()
        self.save_settings()

    def add_build(self, profile, *, status=None):
        created = profile.id not in self.profiles
        self.profiles[profile.id] = profile
        if created and self.library.search.get():
            self.library.search.set("")
        self.select_build(profile.id, show_overview=created)
        self.status.set(status or f"Сборка «{profile.name}» готова.")

    def remove_build(self, profile):
        self.profiles.pop(profile.id)
        if profile.id in self.recent_builds:
            self.recent_builds.remove(profile.id)
        self.select_build(next(iter(self.profiles), None))
        self.status.set(f"Сборка «{profile.name}» удалена.")

    def on_drop(self, event):
        if isinstance(self.root.grab_current(), InlinePanel):
            return REFUSE_DROP
        try:
            paths = [Path(path) for path in self.root.tk.splitlist(event.data)]
        except tk.TclError:
            return REFUSE_DROP
        profile = self.current_profile()
        if self.locked or not profile or profile.loader == "vanilla":
            self.status.set("Выбери сборку с загрузчиком модов.")
            return REFUSE_DROP
        if not paths or any(path.suffix.casefold() not in MOD_SUFFIXES for path in paths):
            self.status.set("Перетащи JAR или архив ZIP, RAR, 7z.")
            return REFUSE_DROP
        self.show_page("mods")
        self.mods.show_mode("import")
        return COPY if self.mods.import_files(paths) else REFUSE_DROP

    def build_general_settings(self):
        parent = self.general_page
        ttk.Label(parent, text="Настройки", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(parent, text="Значения по умолчанию для всех сборок Minecraft",
                  style="StoneMuted.TLabel").pack(anchor="w", pady=(3, 18))
        fields = tk.Frame(parent, bg=CARD, padx=16, pady=14)
        fields.pack(fill="x", pady=(0, 12))
        fields.columnconfigure((0, 1), weight=1, uniform="general-settings")
        ttk.Label(fields, text="Параметры игры", style="CardHeading.TLabel").grid(
            row=0, columnspan=2, sticky="w", pady=(0, 11))
        nick, nick_entry = setting_field(fields, "Ник в игре", 0, 1, surface="Card")
        memory, memory_entry = setting_field(fields, "Память по умолчанию (МБ)", 1, 1, surface="Card")
        java, java_entry = setting_field(fields, "Путь к Java", 0, 3, surface="Card")
        nick.set(self.nickname.get())
        memory.set(self.memory.get())
        java.set(self.java_path.get())
        choose = button(fields, "Выбрать Java", lambda: choose_path(
            parent, "Выбрать Java", lambda path: java.set(str(path)), extensions=(".exe",)))
        choose.grid(row=4, column=1, sticky="w", pady=(3, 7))
        ttk.Label(fields, text="Оставь путь пустым, чтобы лаунчер подобрал Java автоматически.",
                  style="CardMuted.TLabel").grid(row=5, columnspan=2, sticky="w", pady=(0, 7))

        def save():
            if self.locked:
                return
            chosen = java.get().strip()
            try:
                if chosen and (not Path(chosen).is_absolute() or not Path(chosen).is_file()
                               or Path(chosen).name.lower() not in {"java.exe", "javaw.exe"}):
                    raise LauncherError("Укажи существующий java.exe или javaw.exe.")
                try:
                    allocated = int(memory.get())
                except ValueError as exc:
                    raise LauncherError("Укажи объём памяти целым числом в МБ.") from exc
                nickname = nick.get().strip()
                self.game.validate_launch_settings(nickname, allocated)
            except (OSError, LauncherError) as exc:
                show_dialog(self.root, "Общие настройки", str(exc))
                return
            self.nickname.set(nickname)
            self.memory.set(str(allocated))
            self.java_path.set(chosen)
            if self.save_settings():
                self.status.set("Общие настройки сохранены.")

        submit = button(fields, "Сохранить настройки", save, "GrassButton")
        submit.grid(row=6, columnspan=2, sticky="w", pady=(6, 0))
        sources = tk.Frame(parent, bg=CARD, padx=16, pady=13)
        sources.pack(fill="x")
        refresh = button(sources, "Обновить список версий", self.refresh_catalog)
        refresh.pack(side="right")
        ttk.Label(sources, text="Версии Minecraft", style="CardHeading.TLabel").pack(anchor="w")
        ttk.Label(sources, text="Каталог игры и загрузчиков модов", style="CardMuted.TLabel").pack(anchor="w")
        self.general_controls = (nick_entry, memory_entry, java_entry, choose, submit, refresh)

    def update_controls(self):
        self.sidebar_create.state(["disabled" if self.locked else "!disabled"])
        self.refresh_activity()
        for control in self.general_controls:
            control.state(["disabled" if self.locked else "!disabled"])
        self.builds.update_controls()
        self.library.update_controls()
        self.mods.update_controls()
        self.avatar.update_controls()

    def post(self, callback, result):
        self.events.put(("callback", (callback, result)))

    def start_job(self, text, action, done, *, quiet=False, log=None):
        if self.locked:
            return
        self.busy = True
        self.update_controls()
        self.status.set(text)
        self.progress.configure(value=0, maximum=100)

        def run():
            try:
                self.events.put(("done", (done, action())))
            except Exception as exc:
                logging.exception("Launcher operation failed: %s", text)
                self.events.put(("error", (text, str(exc) or type(exc).__name__, quiet, log)))

        threading.Thread(target=run, daemon=True).start()

    def poll_events(self):
        for _ in range(500):
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "callback":
                callback, result = value
                callback(result)
            elif kind == "status":
                self.status.set(value)
            elif kind in {"maximum", "value"}:
                self.progress.configure(**{kind: max(1, value) if kind == "maximum" else value})
            else:
                self.busy = False
                self.progress.configure(value=0)
                if kind == "done":
                    done, result = value
                    done(result)
                else:
                    stage, error, quiet, log = value
                    self.status.set(error)
                    if not quiet:
                        self.show_error(stage, error, log)
                self.update_controls()
        if self.process is not None and (code := self.process.poll()) is not None:
            self.process = None
            self.running_build_id = None
            self.builds.render_details()
            self.update_controls()
            self.status.set("Игра закрыта." if code == 0 else f"Игра завершилась с кодом {code}.")
            if code != 0:
                self.show_error("Minecraft завершился с ошибкой", f"Код завершения: {code}.", self.game_log)
        self.root.after(55, self.poll_events)

    def show_error(self, stage, error, log=None):
        if log is not None and log.is_file():
            form = Form(self, "Ошибка запуска")
            form.label(stage)
            form.label(error)
            form.actions("Открыть лог игры", lambda: (form.window.destroy(), self.open_game_log(log)), cancel="Закрыть")
        else:
            show_dialog(self.root, stage, error)

    def callbacks(self):
        return {
            "setStatus": lambda value: self.events.put(("status", value)),
            "setMax": lambda value: self.events.put(("maximum", value)),
            "setProgress": lambda value: self.events.put(("value", value)),
        }

    def refresh_catalog(self, *, quiet=False, done=None):
        def load():
            try:
                versions = self.game.refresh_catalog()
            except (LauncherError, OSError, ValueError):
                logging.exception("Could not refresh Minecraft catalog")
                versions = self.game.cached_catalog()
                if not versions:
                    raise
            catalog, failed = self.game.refresh_loaders()
            return versions, catalog, failed

        def finish(result):
            self.catalog, self.loader_catalog, failed = result
            self.status.set("Список версий обновлён." if not failed else
                            "Не удалось обновить версии для " + ", ".join(failed) + ".")
            if done:
                done()

        self.start_job("Обновление списка Minecraft и загрузчиков…", load, finish, quiet=quiet)

    def pin_profile(self, profile):
        if profile.loader == "vanilla" or profile.loader_version:
            return profile
        pinned = self.game.select_loader_version(profile.version, profile.loader)
        fixed = self.store.save(replace(profile, loader_version=pinned))
        self.post(lambda item: self.profiles.update({item.id: item}), fixed)
        return fixed

    def protected(self, profile, action, reason="Перед изменением модов"):
        from world_backups import WorldBackups
        WorldBackups(self.game.data_dir).protect(profile, self.callbacks()["setStatus"], reason)
        return action()

    def build_java(self, profile):
        paths = self.saved_settings.get("build_java")
        if profile and isinstance(paths, dict) and isinstance(paths.get(profile.id), str):
            return paths[profile.id]
        return self.java_path.get()

    def install_game(self):
        profile = self.current_profile()
        java = self.build_java(profile)
        if not profile:
            return

        def action():
            fixed = self.pin_profile(profile)
            self.game.install(fixed, self.callbacks(), java_path=java, repair=True)
            return fixed

        self.start_job("Проверка файлов Minecraft…", action,
                       lambda fixed: self.add_build(fixed, status="Файлы сборки проверены."))

    def prepare_skin_profile(self, profile, callbacks, java):
        if profile.loader != "vanilla":
            self.appearance.ensure_skin_loader(profile, self.modrinth, callbacks["setStatus"])
            return profile
        candidates = [(candidate, self.game.installed_version(candidate)) for candidate in profile.skin_runtimes()]
        candidates.sort(key=lambda pair: not bool(pair[1]))
        for candidate, installed in candidates:
            try:
                if not installed and not self.game.supports_loader(candidate):
                    continue
                self.appearance.ensure_skin_loader(candidate, self.modrinth, callbacks["setStatus"])
                if not installed:
                    self.game.install(candidate, callbacks, java_path=java)
                return candidate
            except SKIN_SETUP_ERRORS:
                logging.exception("Could not prepare %s on %s", candidate.loader, profile.version)
        raise LauncherError(f"Внешность недоступна для Minecraft {profile.version}.")

    def play(self):
        profile = self.current_profile()
        if self.locked or not profile:
            return
        try:
            memory = profile.memory if profile.memory is not None else int(self.memory.get())
            nickname = self.nickname.get().strip()
            self.game.validate_launch_settings(nickname, memory)
        except (ValueError, LauncherError) as exc:
            show_dialog(self.root, "Настройки запуска", str(exc))
            return
        java = self.build_java(profile)

        def action():
            fixed = self.pin_profile(profile)
            callbacks = self.callbacks()
            warnings = []
            runtime = fixed
            if self.appearance.shared_source:
                try:
                    if self.saved_settings.get("skin_consent") == self.appearance.consent_key(nickname):
                        self.appearance.publish(nickname, callbacks["setStatus"])
                    elif any(self.appearance.texture_path(k).is_file() for k in ("skin", "cape")):
                        warnings.append("Подтверди публикацию в разделе «Персонаж».")
                except SKIN_SETUP_ERRORS as exc:
                    logging.exception("Could not publish shared skins")
                    warnings.append(f"Внешность не опубликована. {exc}")
                try:
                    runtime = self.prepare_skin_profile(fixed, callbacks, java)
                    self.appearance.sync_game(runtime, nickname)
                    if runtime.skin_runtime:
                        warnings.append(f"Для внешности используется {runtime.loader}.")
                except SKIN_SETUP_ERRORS:
                    logging.exception("Could not configure shared skins")
                    runtime = fixed
                    warnings.append("Общие скины недоступны.")
            else:
                try:
                    self.appearance.sync_game(runtime, nickname)
                except SKIN_SETUP_ERRORS:
                    logging.exception("Could not configure local skins")
                    warnings.append("Локальная внешность недоступна.")
            process, log, _quick_play = self.game.launch(runtime, nickname, memory, callbacks, java_path=java)
            return process, log, fixed, warnings

        def done(result):
            self.process, self.game_log, fixed, warnings = result
            self.running_build_id = profile.id
            self.profiles[profile.id] = fixed
            self.recent_builds = list(dict.fromkeys([profile.id, *self.recent_builds]))[:8]
            self.save_settings()
            self.refresh_shortcuts()
            if self.active_page == "library":
                self.library.render()
            self.builds.render_details()
            self.status.set(" ".join(["Minecraft запущен.", *warnings]))

        self.start_job(f"Запуск «{profile.name}»…", action, done, log=profile.directory / "stdout.log")

    def play_build(self, identifier):
        if self.locked or identifier not in self.profiles:
            return
        self.select_build(identifier, show_overview=False)
        if self.active_page == "library":
            self.library.render()
        self.play()

    def open_path(self, path):
        try:
            os.startfile(path)
        except OSError as exc:
            show_dialog(self.root, "Не удалось открыть", str(exc))

    def open_game_log(self, path):
        try:
            with path.open("rb") as stream:
                stream.seek(max(0, path.stat().st_size - 512 * 1024))
                content = stream.read().decode("utf-8", errors="replace")
        except OSError as exc:
            show_dialog(self.root, "Не удалось открыть лог", str(exc))
            return
        panel = InlinePanel(self.root, "Лог игры", width=820, height=457)
        panel.actions("Закрыть", panel.destroy, cancel=None)
        body = message_view(panel.body, content or "Журнал пока пуст.")
        body.see("end")
        panel.open(body)

    def open_folder(self, path):
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            show_dialog(self.root, "Не удалось открыть папку", str(exc))
            return
        self.open_path(path)

    def save_settings(self):
        try:
            write_json(self.settings_path, self.saved_settings | {
                "selected_build": self.selected_id, "nickname": self.nickname.get(),
                "memory": self.memory.get(), "java_path": self.java_path.get(),
                "recent_builds": self.recent_builds,
            })
        except OSError:
            logging.exception("Settings could not be saved")
            self.status.set("Не удалось сохранить настройки.")
            return False
        return True

    def close(self):
        if self.locked:
            self.status.set("Лаунчер можно закрыть после завершения операции или выхода из игры.")
            return
        self.save_settings()
        self.mods.previews.close()
        self.root.destroy()

def main(data_dir=DATA_DIR):
    data_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=data_dir / "launcher.log", encoding="utf-8", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    try:
        root = TkinterDnD.Tk()
    except RuntimeError:
        # A failed Tcl extension load can leave the Tk root alive.
        if tk._default_root is not None:
            tk._default_root.destroy()
        logging.exception("Tk drag-and-drop could not start")
        root = tk.Tk()
    if LAUNCHER_ICON.is_file():
        root.iconbitmap(default=str(LAUNCHER_ICON))
    with (data_dir / ".launcher.lock").open("a+b") as lock:
        try:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            root.title(APP_TITLE)
            root.geometry("480x190")
            configure_theme(root)
            shell, panel = raised_panel(root)
            shell.pack(fill="both", expand=True, padx=14, pady=14)
            ttk.Label(panel, text="Лаунчер уже открыт", style="Heading.TLabel").pack(pady=18)
            button(panel, "Закрыть", root.destroy).pack()
            root.mainloop()
            return
        app = LauncherWindow(root, data_dir)
        if not app.catalog:
            root.after(100, lambda: app.refresh_catalog(quiet=True))
        root.mainloop()


if __name__ == "__main__":
    main()
