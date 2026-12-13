from __future__ import annotations

import logging
import math
import tkinter as tk
from tkinter import ttk

from appearance import AppearanceStore
from avatar_preview import AvatarPreview
from file_picker import choose_path
from launcher_core import LauncherError
from pixel_ui import CARD, STONE, WELL, button, icon, raised_panel, show_dialog


MODEL_LABELS = {"Обычные": "default", "Тонкие": "slim"}


class AvatarPage:
    def __init__(self, app, parent, store: AppearanceStore):
        self.app = app
        self.store = store
        self.skin = self.cape = None
        self.arms_out = False
        self.model = tk.StringVar(master=app.root, value=next(iter(MODEL_LABELS)))
        self.file_labels = {kind: tk.StringVar(master=app.root) for kind in ("skin", "cape")}
        self.summary = tk.StringVar(master=app.root)
        self.publication = ""
        self.load_buttons = {}
        self.clear_buttons = {}

        layout = tk.Frame(parent, bg=STONE)
        layout.pack(fill="both", expand=True)
        layout.columnconfigure(0, weight=6, uniform="character_columns")
        layout.columnconfigure(1, weight=5, uniform="character_columns")
        ttk.Label(layout, text="Персонаж", style="Heading.TLabel").grid(row=0, columnspan=2, sticky="w")
        ttk.Label(layout, text="Скин, плащ и предпросмотр твоего персонажа Minecraft",
                  style="StoneMuted.TLabel").grid(row=1, columnspan=2, sticky="w", pady=(3, 17))
        layout.rowconfigure(2, weight=1)

        stage, inside = raised_panel(layout, WELL)
        stage.grid(row=2, column=0, sticky="nsew", padx=(0, 11))
        ttk.Label(inside, text="Предпросмотр", style="Well.TLabel").pack(anchor="w", padx=13, pady=(10, 0))
        self.preview = AvatarPreview(inside, WELL)
        self.preview.pack(fill="both", expand=True, padx=10, pady=(7, 0))
        controls = tk.Frame(inside, bg=WELL, padx=10, pady=8)
        controls.pack(fill="x")
        angles = tk.Frame(controls, bg=WELL)
        angles.pack(anchor="center")
        button(angles, "←", lambda: self.preview.rotate(-0.4), "Compact.StoneButton", width=3).pack(side="left", padx=2)
        button(angles, "→", lambda: self.preview.rotate(0.4), "Compact.StoneButton", width=3).pack(side="left", padx=2)
        button(angles, "Вид сзади", self.show_back, "Compact.StoneButton").pack(side="left", padx=2)
        button(angles, "Сброс", self.preview.reset, "Compact.StoneButton").pack(side="left", padx=2)

        settings = tk.Frame(layout, bg=STONE)
        settings.grid(row=2, column=1, sticky="nsew")
        self.build_texture_item(settings, "skin", "Скин", "PNG · 64×64 или 64×32")
        self.build_texture_item(settings, "cape", "Плащ", "PNG · любой рисунок")
        ttk.Label(settings, text="Модель рук", style="StoneMuted.TLabel").pack(anchor="w", pady=(1, 4))
        model_row = tk.Frame(settings, bg=STONE)
        model_row.pack(fill="x")
        self.model_select = ttk.Combobox(model_row, textvariable=self.model, values=list(MODEL_LABELS),
                                         state="readonly", width=7, style="Menu.TCombobox")
        self.model_select.bind("<<ComboboxSelected>>", lambda _event: self.change_model())
        self.arms_button = button(model_row, "Показать руки", self.toggle_arms, "Compact.StoneButton")
        self.arms_button.pack(side="right", padx=(6, 0))
        self.model_select.pack(side="left", fill="x", expand=True)
        summary = ttk.Label(settings, textvariable=self.summary, style="StoneMuted.TLabel", wraplength=230, justify="left")
        summary.pack(anchor="w", fill="x", pady=(9, 6))
        summary.bind("<Configure>", lambda event: summary.configure(wraplength=event.width))
        self.apply = button(settings, "Применить внешность", self.apply_changes, "GrassButton")
        self.apply.pack(anchor="w")
        self.refresh_textures()
        if self.cape is not None:
            self.show_back()

    def build_texture_item(self, parent, kind, title, formats):
        panel, content = raised_panel(parent, CARD)
        panel.pack(fill="x", pady=(0, 8))
        item = tk.Frame(content, bg=CARD, padx=11, pady=7)
        item.pack(fill="x")
        heading = tk.Frame(item, bg=CARD)
        heading.pack(fill="x")
        ttk.Label(heading, text=title, style="CardHeading.TLabel").pack(side="left")
        ttk.Label(heading, text=formats, style="CardMuted.TLabel").pack(side="right")
        name = ttk.Label(item, textvariable=self.file_labels[kind], style="CardAuthor.TLabel", wraplength=200)
        name.pack(anchor="w", fill="x", pady=(1, 4))
        name.bind("<Configure>", lambda event: name.configure(wraplength=event.width))
        actions = tk.Frame(item, bg=CARD)
        actions.pack(fill="x")
        self.load_buttons[kind] = button(actions, "  Загрузить PNG", lambda: self.choose_texture(kind),
                                         "Compact.StoneButton", image=icon(actions, "download", 14), compound="left")
        self.load_buttons[kind].pack(side="left")
        self.clear_buttons[kind] = button(actions, "Убрать", lambda: self.clear_texture(kind), "Compact.StoneButton")
        self.clear_buttons[kind].pack(side="left", padx=(5, 0))

    def refresh_textures(self):
        settings = self.store.read_settings()
        for kind in ("skin", "cape"):
            try:
                image = self.store.texture(kind)
            except LauncherError:
                logging.exception("Could not load saved avatar texture %s", kind)
                image = None
            setattr(self, kind, image)
            name = settings.get(f"{kind}_name", self.store.texture_path(kind).name)
            self.file_labels[kind].set((name[:55] + "…" if len(name) > 56 else name) if image is not None else "Файл не выбран")
        model = settings.get("model", "default")
        self.model.set(next((label for label, key in MODEL_LABELS.items() if key == model), next(iter(MODEL_LABELS))))
        self.update_preview()
        self.update_controls()

    def update_preview(self):
        self.preview.set_textures(self.skin, self.cape, MODEL_LABELS[self.model.get()] == "slim", self.arms_out)

    def toggle_arms(self):
        self.arms_out = not self.arms_out
        self.arms_button.configure(text="Опустить руки" if self.arms_out else "Показать руки")
        self.update_preview()

    def show_back(self):
        self.preview.yaw = math.pi + 0.30
        self.preview.queue_render()

    def choose_texture(self, kind):
        choose_path(self.app.root, "Выбрать PNG", lambda path: self.load_texture(kind, path), extensions=(".png",))

    def load_texture(self, kind, path):
        try:
            self.store.set_texture(kind, path)
        except (OSError, LauncherError) as exc:
            show_dialog(self.app.root, "Не удалось загрузить внешний вид", str(exc))
        else:
            self.refresh_textures()
            if kind == "cape":
                self.show_back()

    def clear_texture(self, kind):
        try:
            self.store.clear_texture(kind)
        except OSError as exc:
            show_dialog(self.app.root, "Не удалось убрать файл", str(exc))
        else:
            self.refresh_textures()

    def change_model(self):
        try:
            self.store.set_model(MODEL_LABELS[self.model.get()])
        except OSError as exc:
            show_dialog(self.app.root, "Не удалось сохранить модель", str(exc))
            self.refresh_textures()
        else:
            self.update_preview()

    def update_controls(self):
        locked = self.app.busy or self.app.process is not None
        for kind, control in self.load_buttons.items():
            control.state(["disabled" if locked else "!disabled"])
            self.clear_buttons[kind].state(["!disabled" if not locked and getattr(self, kind) is not None else "disabled"])
        legacy = self.skin is not None and self.skin.width != self.skin.height
        self.model_select.state(["disabled" if locked or legacy else "!disabled"])
        if self.store.shared_source:
            profile = self.app.current_profile()
            detail = "Скин и плащ публикуются по общему игровому нику."
            if profile:
                hint = ("Для Vanilla может использоваться совместимый Fabric или Forge."
                        if profile.loader == "vanilla" else "В игре используется CustomSkinLoader.")
                detail += f"\n{profile.name}: {hint}"
            self.summary.set(f"{self.publication}\n{detail}" if self.publication else detail)
            self.apply.state(["disabled" if locked else "!disabled"])
            return
        profile = self.app.current_profile()
        editable = profile if profile and profile.loader != "vanilla" else None
        selected = self.skin is not None or self.cape is not None
        try:
            enabled = self.store.enabled(profile)
            loaded = editable and enabled and self.store.has_skin_loader(editable)
        except (OSError, ValueError):
            logging.exception("Could not read the avatar launch setting")
            enabled = loaded = False
        self.apply.configure(text="Отключить в профиле" if loaded else "Применять в игре")
        self.apply.state(["!disabled" if not locked and editable and (loaded or selected) else "disabled"])
        if profile:
            profile_name = profile.name
            detail = (("Включено для одиночной игры" if loaded else "Использует CustomSkinLoader")
                      if editable else "Для локальной внешности выбери сборку с загрузчиком.")
            self.summary.set(f"Профиль {profile_name}\n{detail}")
        else:
            self.summary.set("Выбери сборку для локальной внешности.")

    def apply_changes(self):
        if not self.store.shared_source:
            self.toggle_in_game()
            return
        nickname = self.app.nickname.get().strip()

        def publish():
            try:
                self.store.publish(nickname, self.app.callbacks()["setStatus"], force=True)
            except Exception:
                self.app.post(self.set_publication, "Публикация не завершена.")
                raise

        key = self.store.consent_key(nickname)

        def confirm():
            self.app.saved_settings["skin_consent"] = key
            self.app.save_settings()
            self.app.start_job("Публикация внешности…", publish,
                               lambda _: self.set_publication(f"Внешность применена для {nickname}."))

        if self.app.saved_settings.get("skin_consent") == key:
            confirm()
        else:
            show_dialog(self.app.root, "Опубликовать образ?",
                        f"Ник {nickname}, скин и плащ будут доступны в общей галерее. "
                        "Другие игроки смогут скачать PNG. При запуске игры изменения будут публиковаться автоматически.",
                        accept="Опубликовать", on_accept=confirm)

    def set_publication(self, message):
        self.publication = message
        self.app.status.set(message)
        self.update_controls()

    def toggle_in_game(self):
        profile = self.app.current_profile()
        if not profile or profile.loader == "vanilla":
            return
        enable = not (self.store.enabled(profile) and self.store.has_skin_loader(profile))

        def action():
            if enable and not self.store.has_skin_loader(profile):
                try:
                    self.store.ensure_skin_loader(profile, self.app.modrinth, self.app.callbacks()["setStatus"],
                                                  enable_disabled=True)
                except LauncherError as exc:
                    raise LauncherError(f"Не удалось включить локальную внешность для {profile.version}. {exc}") from exc
            self.store.set_enabled(profile, enable)

        def done(_result):
            self.app.mods.refresh_installed()
            self.app.status.set("Внешность применится при следующем запуске игры." if enable else "Внешность отключена для выбранного профиля.")

        self.app.start_job("Настройка внешности для игры…", action, done)
