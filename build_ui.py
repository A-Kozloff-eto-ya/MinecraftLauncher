from __future__ import annotations

import tkinter as tk
from collections import Counter
from dataclasses import replace
from tkinter import ttk

from build_archives import export_build, import_build, inspect_build
from build_profiles import BuildStore
from file_picker import choose_path
from launcher_core import LOADERS, LauncherError
from pixel_ui import CARD, INK, MOSS, MUTED, STONE, TEXT, TINT, InlinePanel, build_icon, button, face, icon, message_view, raised_panel, show_dialog


class Form:
    def __init__(self, app, title, size=580):
        self.window = InlinePanel(app.root, title, width=size)
        self.body = self.window.body

    def label(self, value):
        if value.count("\n") > 6:
            message_view(self.body, value, lines=7)
        else:
            ttk.Label(self.body, text=value, wraplength=self.window.width - 55, justify="left",
                      style="StoneMuted.TLabel").pack(anchor="w", pady=(1, 5))

    def entry(self, label, value):
        self.label(label)
        variable = tk.StringVar(master=self.window, value=value)
        field = ttk.Entry(self.body, textvariable=variable, style="Menu.TEntry")
        field.pack(fill="x", pady=(0, 10))
        if self.window.preferred_focus is None:
            self.window.preferred_focus = field
        return variable

    def check(self, label):
        variable = tk.BooleanVar(master=self.window)
        ttk.Checkbutton(self.body, text=label, variable=variable).pack(anchor="w", pady=6)
        return variable

    def actions(self, label, submit, *, cancel="Отмена"):
        primary = self.window.actions(label, submit, cancel=cancel)
        self.window.open(self.window.preferred_focus or primary)

    def finish(self, validate):
        try:
            result = validate()
        except (OSError, ValueError, LauncherError) as exc:
            show_dialog(self.window, "Проверь данные", str(exc))
            return None
        self.window.destroy()
        return result


def edition(profile):
    return f"{profile.version} · Без модов" if profile.loader == "vanilla" else profile.edition


def setting_field(parent, label, column=0, row=0, *, surface="Stone"):
    options = {"textvariable": label} if isinstance(label, tk.StringVar) else {"text": label}
    ttk.Label(parent, style=f"{surface}Muted.TLabel", **options).grid(row=row, column=column, sticky="w", padx=(0, 10))
    variable = tk.StringVar(master=parent)
    entry = ttk.Entry(parent, textvariable=variable, style="Menu.TEntry")
    entry.grid(row=row + 1, column=column, sticky="ew", padx=(0, 10), pady=(3, 7))
    return variable, entry


class BuildsPage:
    def __init__(self, app, parent):
        self.app = app
        self.tab = "overview"
        self.form_profile = None

        self.page = tk.Frame(parent, bg=STONE)
        heading = tk.Frame(self.page, bg=STONE)
        heading.pack(fill="x", pady=(0, 17))
        self.cover = tk.Label(heading, bg=STONE, borderwidth=0)
        self.cover.pack(side="left", padx=(0, 14))
        self.header_actions = tk.Frame(heading, bg=STONE)
        self.header_actions.pack(side="right", padx=(10, 0))
        self.play = button(self.header_actions, "  Играть", app.play, "Launch.GrassButton",
                           image=icon(heading, "play", 18, INK), compound="left")
        self.play.pack(side="right")
        self.folder = button(self.header_actions, "Папка сборки",
                             lambda: app.open_folder(app.current_profile().directory))
        self.folder.pack(side="right", padx=(0, 8))
        self.target_choice = tk.StringVar(master=app.root)
        self.target_menu = ttk.Combobox(self.header_actions, width=30, state="readonly",
                                        style="Menu.TCombobox", textvariable=self.target_choice)
        self.target_menu.bind("<<ComboboxSelected>>", self.choose_discover_target)
        self.discover_targets = []
        title_block = tk.Frame(heading, bg=STONE)
        title_block.pack(side="left", fill="x", expand=True)
        self.title = ttk.Label(title_block, style="Heading.TLabel", justify="left")
        self.title.pack(fill="x")
        self.title.bind("<Configure>", lambda event: self.title.configure(wraplength=event.width))
        self.edition = ttk.Label(title_block, style="StoneMuted.TLabel")
        self.edition.pack(anchor="w", pady=(3, 0))
        self.tab_bar = tk.Frame(self.page, bg=STONE)
        self.tab_bar.pack(fill="x")
        self.tabs = {
            key: button(self.tab_bar, label, lambda key=key: self.show_tab(key), "GhostButton")
            for key, label in (("overview", "Обзор"), ("mods", "Контент"), ("profile", "Настройки"))
        }
        for item in self.tabs.values():
            item.pack(side="left", padx=(0, 5))
        ttk.Separator(self.tab_bar, orient="horizontal").pack(side="bottom", fill="x", pady=(7, 0))
        self.content = tk.Frame(self.page, bg=STONE)
        self.content.pack(fill="both", expand=True, pady=(16, 0))

        self.overview = tk.Frame(self.content, bg=STONE)
        launch_card, launch_content = raised_panel(self.overview, CARD)
        launch_card.pack(fill="x")
        launch = tk.Frame(launch_content, bg=CARD, padx=17, pady=16)
        launch.pack(fill="x")
        self.overview_title = tk.Label(launch, bg=CARD, fg=TEXT, font=face(14, True), anchor="w")
        self.overview_title.pack(fill="x")
        self.info = tk.Label(launch, bg=CARD, fg=MUTED, font=face(10), justify="left", anchor="w")
        self.info.pack(fill="x", pady=(4, 10))
        self.overview_actions = tk.Frame(launch, bg=CARD)
        button(self.overview_actions, "Настройки сборки", lambda: self.show_tab("profile")).pack(side="left")
        self.overview_mods = button(self.overview_actions, "Установленные моды", lambda: self.open_content("installed"))
        self.overview_mods.pack(side="left", padx=(7, 0))
        self.empty_actions = tk.Frame(launch, bg=CARD)
        button(self.empty_actions, "Создать сборку", self.open_create, "GrassButton").pack(side="left")
        button(self.empty_actions, "Импортировать сборку", self.open_import).pack(side="left", padx=(7, 0))

        self.mods_page = tk.Frame(self.content, bg=STONE)
        self.vanilla_page = tk.Frame(self.content, bg=STONE)
        ttk.Label(self.vanilla_page, text="Нужна сборка с загрузчиком", style="Section.TLabel").pack(anchor="w")
        ttk.Label(self.vanilla_page, text="Выбери сборку с Fabric, Forge или NeoForge в библиотеке либо создай новую.",
                  style="StoneMuted.TLabel", wraplength=530).pack(anchor="w", pady=(5, 12))
        actions = tk.Frame(self.vanilla_page, bg=STONE)
        actions.pack(anchor="w")
        self.create_modded = button(actions, "Создать сборку с модами",
                                    lambda: self.open_create(modded=True), "GrassButton")
        self.create_modded.pack(side="left", padx=(0, 7))
        button(actions, "Открыть библиотеку", lambda: app.show_page("library")).pack(side="left")
        self.settings_page = tk.Frame(self.content, bg=STONE)
        self.build_settings()

    def render_details(self):
        profile = self.app.current_profile()
        if self.app.active_page == "discover":
            self.cover.configure(image=icon(self.cover, "compass", 52, MOSS, TINT))
            self.title.configure(text="Каталог модов")
            self.edition.configure(text="Моды из каталога для выбранной сборки")
            self.play.pack_forget()
            self.folder.pack_forget()
            targets = sorted((item for item in self.app.profiles.values() if item.loader != "vanilla"),
                             key=lambda item: (item.name.casefold(), item.id))
            self.discover_targets = [item.id for item in targets]
            labels = [f"{item.name} · {item.edition}" for item in targets]
            counts = Counter(labels)
            self.target_menu.configure(values=[label if counts[label] == 1 else f"{label} [{item.id[:8]}]"
                                               for item, label in zip(targets, labels)])
            if self.discover_targets:
                if profile and profile.id in self.discover_targets:
                    self.target_menu.current(self.discover_targets.index(profile.id))
                else:
                    self.target_choice.set("Выбрать сборку")
                self.target_menu.pack(side="right")
            else:
                self.target_menu.pack_forget()
        else:
            self.target_menu.pack_forget()
            self.cover.configure(image=build_icon(self.cover, profile.loader if profile else "vanilla", 68))
            self.title.configure(text=profile.name if profile else "Сборок пока нет")
            self.edition.configure(text=edition(profile) if profile else "")
            if profile:
                self.play.pack(side="right")
                self.folder.pack(side="right", padx=(0, 8))
            else:
                self.play.pack_forget()
                self.folder.pack_forget()
        if profile:
            if self.app.process is not None and profile.id == self.app.running_build_id:
                title, info = "Minecraft запущен", "После выхода из игры можно запустить другую сборку."
            elif self.app.game.installed_version(profile):
                title, info = "Готова к запуску", "Кнопка «Играть» откроет главное меню Minecraft."
            else:
                title, info = "Первый запуск", "Лаунчер скачает файлы игры и установит нужный загрузчик."
            self.overview_title.configure(text=title)
            self.info.configure(text=info)
            self.empty_actions.pack_forget()
            self.overview_actions.pack(anchor="w")
            if profile.loader == "vanilla":
                self.overview_mods.pack_forget()
            else:
                self.overview_mods.pack(side="left", padx=(7, 0))
        else:
            self.overview_title.configure(text="Создай сборку для игры")
            self.info.configure(text="Можно начать с новой сборки или импортировать архив.")
            self.overview_actions.pack_forget()
            self.empty_actions.pack(anchor="w")
        if self.tab == "profile" and profile:
            self.load_settings(profile)
        self.update_controls()

    def choose_discover_target(self, _event):
        index = self.target_menu.current()
        if 0 <= index < len(self.discover_targets):
            self.app.select_build(self.discover_targets[index], show_overview=False)
            self.app.show_page("discover")

    def open_content(self, mode):
        self.app.mods.content_mode = mode
        self.show_tab("mods")

    def show_tab(self, tab, *, discover=False):
        profile = self.app.current_profile()
        if discover:
            self.tab_bar.pack_forget()
            self.content.pack_configure(pady=0)
        else:
            self.tab = tab if profile else "overview"
            tab = self.tab
            self.tab_bar.pack(before=self.content, fill="x")
            self.content.pack_configure(pady=(13, 0))
        self.app.mods.visible = False
        for widget in (self.overview, self.mods_page, self.vanilla_page, self.settings_page):
            widget.pack_forget()
        for key, control in self.tabs.items():
            control.configure(style="GoldButton.TButton" if key == tab else "GhostButton.TButton")
        if tab == "mods":
            if not profile or profile.loader == "vanilla":
                self.vanilla_page.pack(fill="both", expand=True)
            else:
                self.mods_page.pack(fill="both", expand=True)
                self.app.mods.set_discover(discover)
                self.app.mods.activate()
        elif tab == "profile":
            self.settings_page.pack(fill="both", expand=True)
        else:
            self.overview.pack(fill="both", expand=True)
        self.render_details()

    def update_controls(self):
        profile = self.app.current_profile()
        locked = self.app.locked
        self.create_modded.state(["disabled" if locked else "!disabled"])
        self.play.state(["!disabled" if profile and not locked else "disabled"])
        self.folder.state(["!disabled" if profile else "disabled"])
        self.target_menu.state(["disabled"] if locked else ["!disabled", "readonly"])
        for control in self.tabs.values():
            control.state(["!disabled" if profile else "disabled"])
        for control in self.settings_controls:
            control.state(["!disabled" if profile and not locked else "disabled"])
        if profile and not locked and not (profile.directory / "stdout.log").is_file():
            self.log_button.state(["disabled"])

    def build_settings(self):
        parent = self.settings_page
        fields = tk.Frame(parent, bg=CARD, padx=14, pady=12)
        fields.pack(fill="x", pady=(0, 13))
        fields.columnconfigure((0, 1), weight=1, uniform="build-settings")
        ttk.Label(fields, text="Параметры сборки", style="CardHeading.TLabel").grid(
            row=0, columnspan=2, sticky="w", pady=(0, 9))
        self.profile_name, name_entry = setting_field(fields, "Название", 0, 1, surface="Card")
        self.profile_memory_label = tk.StringVar(master=fields)
        self.profile_memory, memory_entry = setting_field(fields, self.profile_memory_label, 1, 1, surface="Card")
        save = button(fields, "Сохранить настройки сборки", self.save_profile, "GrassButton")
        save.grid(row=3, columnspan=2, sticky="w", pady=(4, 0))
        card, actions = raised_panel(parent, CARD)
        card.pack(fill="x")
        content = tk.Frame(actions, bg=CARD, padx=12, pady=10)
        content.pack(fill="x")
        ttk.Label(content, text="Файлы и перенос сборки", style="CardHeading.TLabel").pack(anchor="w")
        primary = tk.Frame(content, bg=CARD)
        primary.pack(fill="x", pady=(7, 5))
        misc = tk.Frame(content, bg=CARD)
        misc.pack(fill="x")
        self.settings_controls = [save, name_entry, memory_entry]

        def add(container, label, command):
            control = button(container, label, command)
            control.pack(side="left", padx=(0, 5))
            self.settings_controls.append(control)
            return control

        add(primary, "Скопировать сборку", lambda: self.open_copy(self.app.current_profile()))
        add(primary, "Экспортировать сборку", lambda: self.open_export(self.app.current_profile()))
        add(misc, "Проверить файлы", self.app.install_game)
        add(misc, "Открыть папку", lambda: self.app.open_folder(self.app.current_profile().directory))
        self.log_button = add(misc, "Открыть лог игры", lambda:
                              self.app.open_game_log(self.app.current_profile().directory / "stdout.log"))
        delete = button(parent, "Удалить сборку", lambda: self.delete(self.app.current_profile()), "RemoveButton")
        delete.pack(anchor="w", pady=(12, 0))
        self.settings_controls.append(delete)

    def load_settings(self, profile):
        self.profile_memory_label.set(f"Память в МБ (общая — {self.app.memory.get()})")
        if self.form_profile != profile:
            self.profile_name.set(profile.name)
            self.profile_memory.set(profile.memory if profile.memory is not None else "")
            self.form_profile = profile

    def save_profile(self):
        profile = self.app.current_profile()
        if profile is None or self.app.locked:
            return
        try:
            raw = self.profile_memory.get().strip()
            memory = int(raw) if raw else None
        except ValueError:
            show_dialog(self.app.root, "Память сборки", "Укажи объём памяти целым числом в МБ.")
            return
        try:
            updated = self.app.store.save(replace(profile, name=BuildStore.build_name(self.profile_name.get()), memory=memory))
        except (OSError, LauncherError) as exc:
            show_dialog(self.app.root, "Настройки сборки", str(exc))
            return
        self.app.add_build(updated, status="Настройки сборки сохранены.")

    def open_create(self, *, modded=False):
        if self.app.locked:
            return
        if not self.app.catalog or not self.app.loader_catalog:
            self.app.refresh_catalog(done=lambda: self.create_form(modded=modded))
        else:
            self.create_form(modded=modded)

    def create_form(self, *, modded=False):
        form = Form(self.app, "Создать сборку")
        name = form.entry("Название сборки", "Новая сборка")
        form.label("Версия Minecraft и загрузчик")
        pairs = {}
        supported = {key: set(versions) for key, versions in self.app.loader_catalog.items()}
        for version in self.app.catalog:
            for label, key in LOADERS.items():
                if key == "vanilla" and modded:
                    continue
                if key == "vanilla" or version["id"] in supported.get(key, ()):
                    shown = "Без модов (Vanilla)" if key == "vanilla" else label
                    pairs[f"{version['id']} · {shown}"] = (version["id"], key)
        box = ttk.Combobox(form.body, style="Menu.TCombobox", height=17, values=list(pairs))
        box.pack(fill="x")
        if pairs:
            box.current(0)

        def filter_pairs(event):
            if event.keysym not in {"Up", "Down", "Return", "Escape"}:
                words = box.get().casefold().split()
                box.configure(values=[label for label in pairs if all(word in label.casefold() for word in words)])

        box.bind("<KeyRelease>", filter_pairs)
        form.label("Версия и загрузчик закрепятся за новой сборкой.")
        if len(supported) < 3:
            form.label("Некоторые списки загрузчиков недоступны. Их можно обновить в общих настройках.")

        def validate():
            if box.get() not in pairs:
                raise LauncherError("Выбери доступное сочетание версии Minecraft и загрузчика из списка.")
            return BuildStore.build_name(name.get()), pairs[box.get()]

        def submit():
            result = form.finish(validate)
            if result is None:
                return
            title, (version, loader) = result

            def create():
                pinned = self.app.game.select_loader_version(version, loader)
                return self.app.store.create(name=title, version=version, loader=loader, loader_version=pinned)

            self.app.start_job("Создание сборки…", create, self.app.add_build)

        form.actions("Создать сборку", submit)

    def open_copy(self, profile):
        form = Form(self.app, "Копировать сборку")
        form.label(f"{profile.name} · {profile.edition}")
        name = form.entry("Название копии", f"{profile.name[:70]} — копия")
        worlds = form.check("Копировать миры")

        def submit():
            include = worlds.get()
            if title := form.finish(lambda: BuildStore.build_name(name.get())):
                self.app.start_job("Копирование сборки…", lambda: self.app.store.copy(profile, title, include),
                                   self.app.add_build)

        form.actions("Копировать", submit)

    def delete(self, profile):
        def remove():
            self.app.start_job("Удаление сборки…", lambda: self.app.protected(
                profile, lambda: self.app.store.delete(profile), "Перед удалением сборки"),
                               lambda _: self.app.remove_build(profile))

        show_dialog(self.app.root, "Удалить сборку",
                    f"{profile.name}\n{profile.edition}\n\n"
                    "Сборка перейдёт в корзину. Восстановить её можно в общих настройках нового интерфейса.", accept="В корзину", on_accept=remove, destructive=True)

    def open_export(self, profile):
        form = Form(self.app, "Экспортировать сборку")
        form.label(f"{profile.name} · {profile.edition}")
        form.label("Архив включает моды, их состояния, ресурспаки и настройки.")
        worlds = form.check("Включить миры")

        def save(output):
            include = worlds.get()
            form.window.destroy()
            self.app.start_job("Экспорт сборки…", lambda: export_build(
                profile, output, include, self.app.callbacks()["setStatus"],
            ), lambda _: self.app.status.set(f"Сборка сохранена в {output.name}."))

        form.actions("Сохранить ZIP", lambda: choose_path(
            form.window, "Сохранить сборку", save, mode="save", extensions=(".zip",), filename="Minecraft.zip"))

    def open_import(self):
        if self.app.locked:
            return

        def load(source):
            self.app.start_job("Проверка архива сборки…", lambda: inspect_build(source), self.confirm_import)

        choose_path(self.app.root, "Импортировать сборку", load, extensions=(".zip", ".mrpack"))

    def confirm_import(self, preview):
        form = Form(self.app, "Импортировать сборку")
        used_names = {profile.name.casefold() for profile in self.app.profiles.values()}
        proposed = preview.name[:80]
        index = 2
        while proposed.casefold() in used_names:
            suffix = f" ({index})"
            proposed = preview.name[:80 - len(suffix)] + suffix
            index += 1
        name = form.entry("Название новой сборки", proposed)
        meta = preview.metadata
        form.label(f"Minecraft {meta['version']} · {meta['loader']} {meta.get('loader_version') or ''}")
        form.label(preview.summary)

        def submit():
            if title := form.finish(lambda: BuildStore.build_name(name.get())):
                self.app.start_job("Импорт сборки…", lambda: import_build(
                    self.app.store, preview, title, self.app.callbacks()["setStatus"],
                ), self.app.add_build)

        form.actions("Импортировать", submit)
