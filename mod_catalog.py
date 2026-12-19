from __future__ import annotations

import logging
import threading
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from http.client import HTTPException
from io import BytesIO
from tkinter import ttk
from urllib.parse import quote, urlsplit

from PIL import Image, ImageOps, ImageTk

from build_ui import Form
from file_picker import choose_path
from launcher_core import MODRINTH_API, LauncherError, fetch_json, get_url, mod_filename
from local_mods import MOD_SUFFIXES, export_mods, import_preview, read_mod
from pixel_ui import CARD, EDGE, GOLD, INK, MUTED, STONE, TEXT, TINT, WELL, InlinePanel, button, button_style, face, icon, message_view, raised_panel, show_dialog


PAGE_SIZE = 24
CARD_HEIGHT = 120
CARD_STRIDE = CARD_HEIGHT + 9
CATALOG_SORTS = {
    "Автоматически": None, "По совпадению": "relevance", "По загрузкам": "downloads", "По подпискам": "follows",
    "Сначала новые": "newest", "Недавно обновлены": "updated",
}
INSTALLED_SORTS = ("По названию", "Сначала новые")
ICON_SIZE = (48, 48)
MAX_IMAGE_BYTES = 16 * 1024 * 1024
MAX_IMAGE_PIXELS = 32_000_000


@lru_cache(maxsize=256)
def read_preview(url: str, size: tuple[int, int], fill: bool) -> Image.Image | None:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != "cdn.modrinth.com":
        return None
    try:
        with get_url(url, timeout=9) as source:
            payload = source.read(MAX_IMAGE_BYTES + 1)
        if len(payload) > MAX_IMAGE_BYTES:
            return None
        with Image.open(BytesIO(payload)) as source:
            if source.width * source.height > MAX_IMAGE_PIXELS:
                return None
            image = source.convert("RGBA")
        if fill:
            return ImageOps.fit(image, size, Image.Resampling.LANCZOS)
        return ImageOps.contain(image, size, Image.Resampling.LANCZOS)
    except (OSError, ValueError, HTTPException, LauncherError, Image.DecompressionBombError):
        return None


def gallery_urls(hit: dict) -> list[str]:
    urls = [hit.get("featured_gallery"), *(hit.get("gallery") or [])]
    urls = [item.get("url") if isinstance(item, dict) else item for item in urls]
    return list(dict.fromkeys(url for url in urls if isinstance(url, str) and url))


@lru_cache(maxsize=256)
def project_details(project):
    return fetch_json(f"{MODRINTH_API}/project/{quote(project, safe='')}")


class PreviewPool:
    def __init__(self, post):
        self.post = post
        self.pool = ThreadPoolExecutor(max_workers=5, thread_name_prefix="modrinth-media")

    def request(self, url, size, fill, show):
        if not url:
            return
        future = self.pool.submit(read_preview, url, size, fill)

        def finish(result):
            if not result.cancelled():
                self.post(show, result.result())

        future.add_done_callback(finish)

    def project_icon(self, project, size, show):
        def load():
            try:
                url = project_details(project).get("icon_url")
                return read_preview(url, size, True) if url else None
            except (OSError, ValueError, LauncherError):
                return None

        future = self.pool.submit(load)
        future.add_done_callback(lambda result: self.post(show, result.result()) if not result.cancelled() else None)

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)


class ScrollPane(tk.Frame):
    def __init__(self, parent, viewport_changed, *, virtual=False):
        super().__init__(parent, background=STONE)
        self.viewport_changed = viewport_changed
        self.virtual = virtual
        self.total_height = 0
        self.canvas = tk.Canvas(self, background=STONE, highlightthickness=0, borderwidth=0)
        scroll = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.content = tk.Frame(self.canvas, background=STONE, padx=0, pady=4)
        self.window = self.canvas.create_window(0, 0, window=self.content, anchor="nw")

        def set_position(first, last):
            scroll.set(first, last)
            self.viewport_changed()

        self.canvas.configure(yscrollcommand=set_position, yscrollincrement=24)
        self.canvas.bind("<Configure>", self.resize_canvas)
        if not virtual:
            self.content.bind("<Configure>", self.resize_content)
        root = self.winfo_toplevel()
        if not getattr(root, "_scroll_panes_bound", False):
            root.bind("<MouseWheel>", self.on_wheel, add=True)
            root._scroll_panes_bound = True

    def resize_canvas(self, event):
        self.canvas.itemconfigure(self.window, width=event.width)
        if self.virtual:
            self.set_virtual_height(self.total_height)
        self.viewport_changed()

    def set_virtual_height(self, height):
        self.total_height = height
        self.canvas.configure(scrollregion=(0, 0, self.canvas.winfo_width(), max(height, self.canvas.winfo_height())))

    def place_window(self, y, height):
        self.canvas.coords(self.window, 0, y)
        self.canvas.itemconfigure(self.window, height=height)

    def resize_content(self, _event):
        self.canvas.configure(scrollregion=self.canvas.bbox(self.window))
        self.viewport_changed()

    @staticmethod
    def on_wheel(event):
        widget = event.widget.winfo_containing(event.x_root, event.y_root)
        while widget is not None:
            if isinstance(widget, ScrollPane):
                widget.canvas.yview_scroll(-int(event.delta / 120) * 3, "units")
                return "break"
            widget = widget.master
        return None


class ModCard:
    def __init__(self, catalog, parent, hit):
        self.catalog = catalog
        self.hit = hit
        self.urls = gallery_urls(hit)
        self.media_requested = False
        self.frame, body = raised_panel(parent, CARD)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        icon_well = tk.Frame(body, bg=EDGE, width=ICON_SIZE[0] + 4, height=ICON_SIZE[1] + 4)
        icon_well.grid(row=0, column=0, sticky="n", padx=(12, 12), pady=12)
        icon_well.pack_propagate(False)
        self.icon = tk.Label(icon_well, background=TINT, fg=TEXT, font=face(20, True),
                             text=hit["title"].strip()[:1].upper() or "M", borderwidth=0)
        self.icon.pack(fill="both", expand=True, padx=2, pady=2)

        details = tk.Frame(body, bg=CARD)
        details.grid(row=0, column=1, sticky="nsew", pady=(9, 9))
        title = button(details, hit["title"], lambda: catalog.open_project(hit["project_id"]),
                       "Title.BuildTile", width=1, cursor="hand2")
        title.pack(fill="x")
        owner = hit.get("organization") or hit.get("author")
        if owner:
            ttk.Label(details, text=owner, style="CardAuthor.TLabel").pack(anchor="w", pady=(0, 3))
        summary = hit.get("description") or ""
        if len(summary) > 160:
            summary = summary[:157].rstrip() + "…"
        description = ttk.Label(details, text=summary, style="CardText.TLabel", wraplength=335,
                                justify="left")
        description.pack(fill="x", anchor="w")

        details.bind("<Configure>", lambda event: description.configure(wraplength=max(1, event.width)))
        actions = tk.Frame(body, bg=CARD)
        actions.grid(row=0, column=2, sticky="ne", padx=12, pady=9)
        self.install = button(actions, "  Установить", lambda: catalog.install_mod(hit), "GrassButton",
                              image=icon(actions, "download", 15, INK), compound="left")
        self.install.pack(fill="x")
        if self.urls:
            button(actions, f"Скриншоты · {len(self.urls)}", lambda: catalog.open_gallery(hit, self.urls),
                   "Compact.StoneButton").pack(fill="x", pady=(5, 0))
        if downloads := hit.get("downloads"):
            ttk.Label(actions, text="Загрузки " + f"{downloads:,}".replace(",", " "),
                      style="CardMuted.TLabel").pack(anchor="e", pady=(5, 0))

    def update_action(self, installed, locked):
        if installed:
            self.install.configure(text="Установлен", image="", style=button_style(self.install.master, "GoldButton"))
        else:
            self.install.configure(text="  Установить", image=icon(self.install, "download", 15, INK),
                                   style=button_style(self.install.master, "GrassButton"))
        self.install.state(["disabled" if installed or locked else "!disabled"])

    def load_media(self):
        if self.media_requested:
            return
        self.media_requested = True
        self.catalog.picture(self.icon, self.hit.get("icon_url"), ICON_SIZE)


class ModCatalog:
    def __init__(self, app, parent):
        self.app = app
        self.api = app.modrinth
        self.previews = PreviewPool(app.post)
        self.profile = None
        self.generation = 0
        self.requesting = False
        self.failed = False
        self.started = False
        self.query = ""
        self.offset = 0
        self.total = 0
        self.mode = "installed"
        self.discover = False
        self.content_mode = "installed"
        self.visible = False
        self.scroll_job = None
        self.hits = []
        self.hit_ids = set()
        self.cards = {}
        self.installed_ids = set()
        self.remove_buttons = []
        self.installed_choices = {}
        self.mod_checks = []
        self.search_text = tk.StringVar(master=app.root)
        self.hint = tk.StringVar(master=app.root)
        self.catalog_sort = tk.StringVar(master=app.root, value="Автоматически")
        self.installed_sort = tk.StringVar(master=app.root, value=INSTALLED_SORTS[0])
        self.import_summary = tk.StringVar(master=app.root)

        panel = tk.Frame(parent, bg=STONE)
        panel.pack(fill="both", expand=True)
        bar = self.mode_bar = tk.Frame(panel, bg=STONE)
        bar.pack(fill="x", pady=(0, 9))
        self.installed_tab = button(bar, "Установленные моды", lambda: self.show_mode("installed"))
        self.installed_tab.pack(side="left", padx=(0, 5))
        self.catalog_tab = button(bar, "Найти в каталоге", lambda: self.show_mode("catalog"))
        self.catalog_tab.pack(side="left", padx=(0, 5))
        self.import_tab = button(bar, "Добавить файлы", lambda: self.show_mode("import"))
        self.import_tab.pack(side="left")

        self.toolbar = tk.Frame(panel, bg=STONE)
        self.toolbar.pack(fill="x", pady=(0, 9))
        self.search_bar = tk.Frame(self.toolbar, bg=STONE)
        search_row = tk.Frame(self.search_bar, bg=STONE)
        search_row.pack(fill="x")
        tk.Label(search_row, bg=STONE, borderwidth=0, image=icon(search_row, "search", 18, MUTED)).pack(
            side="left", padx=(0, 6))
        ttk.Label(search_row, text="Поиск модов", style="StoneMuted.TLabel").pack(side="left", padx=(0, 9))
        self.search_entry = ttk.Entry(search_row, textvariable=self.search_text, style="Menu.TEntry")
        self.search_entry.pack(side="left", fill="both", expand=True)
        self.search_entry.bind("<Return>", lambda _event: self.search())
        self.search_button = button(search_row, "Найти", self.search)
        self.search_button.pack(side="left", padx=(6, 0))
        self.reset_button = button(search_row, "Сбросить", self.reset_search, "GhostButton")
        self.reset_button.pack(side="left", padx=(6, 0))
        self.catalog_sort_select = ttk.Combobox(search_row, style="Menu.TCombobox", state="readonly", width=16,
                                               values=list(CATALOG_SORTS), textvariable=self.catalog_sort)
        self.catalog_sort_select.pack(side="left", padx=(8, 0))
        self.catalog_sort_select.bind("<<ComboboxSelected>>", lambda _event: self.search())
        self.installed_bar = tk.Frame(self.toolbar, bg=STONE)
        self.folder_button = button(self.installed_bar, "Папка mods", self.open_mod_folder)
        self.folder_button.pack(side="left")
        button(self.installed_bar, "Обновить", self.refresh_installed).pack(side="left", padx=(6, 0))
        self.installed_sort_select = ttk.Combobox(self.installed_bar, style="Menu.TCombobox", state="readonly", width=17,
                                                 values=INSTALLED_SORTS, textvariable=self.installed_sort)
        self.installed_sort_select.pack(side="right")
        self.installed_sort_select.bind("<<ComboboxSelected>>", lambda _event: self.refresh_installed())

        self.view = tk.Frame(panel, bg=STONE)
        self.scroller = ScrollPane(self.view, self.queue_viewport, virtual=True)
        self.installed_scroller = ScrollPane(self.view, lambda: None)
        self.import_view = self.build_import_view(self.view)
        footer = tk.Frame(panel, bg=STONE, pady=6)
        footer.pack(side="bottom", fill="x")
        self.view.pack(fill="both", expand=True)
        self.more = button(footer, "Показать ещё", self.fetch_page, "Compact.StoneButton")
        self.export_actions = tk.Frame(footer, bg=STONE)
        self.select_all = button(self.export_actions, "Отметить все", lambda: self.set_selection(True), "Compact.StoneButton")
        self.select_all.pack(side="left")
        self.select_none = button(self.export_actions, "Снять отметки", lambda: self.set_selection(False), "Compact.StoneButton")
        self.select_none.pack(side="left", padx=6)
        self.export_button = button(self.export_actions, "Экспорт ZIP с модами", self.export_selected)
        self.export_button.pack(side="left")
        ttk.Label(footer, textvariable=self.hint, style="StoneMuted.TLabel", wraplength=780).pack(side="left", fill="x", expand=True)
        self.show_mode("installed")

    def build_import_view(self, parent):
        outer, content = raised_panel(parent, WELL)
        center = tk.Frame(content, bg=WELL, padx=14, pady=14)
        center.place(relx=0.5, rely=0.48, anchor="center")
        tk.Label(center, text="Добавить файлы в сборку", bg=WELL, fg=TEXT, font=face(15, True)).pack()
        tk.Label(center, text="Перетащи сюда JAR, ZIP, RAR или 7z", bg=WELL, fg=MUTED, font=face(10)).pack(pady=(9, 5))
        ttk.Label(center, text="Перед импортом можно проверить моды и вложенные настройки.",
                  style="WellMuted.TLabel", justify="center", wraplength=425).pack()
        self.import_button = button(center, "Выбрать файлы", self.choose_mod_files, "GrassButton")
        self.import_button.pack(pady=(18, 12))
        ttk.Label(center, textvariable=self.import_summary, style="WellMuted.TLabel", justify="center",
                  wraplength=545).pack()
        return outer

    def activate(self):
        self.visible = True
        if self.mode == "catalog" and not self.started:
            self.fetch_page()
        elif self.mode == "installed":
            self.refresh_installed()
        elif self.mode == "import":
            self.show_import_hint()
        self.queue_viewport()

    def set_profile(self, selected):
        profile = selected if selected and selected.loader != "vanilla" else None
        if (profile and self.profile and profile.id == self.profile.id) or profile == self.profile:
            self.profile = profile
            self.show_search_hint()
            return
        self.profile = profile
        self.content_mode = "installed"
        self.installed_choices.clear()
        self.import_summary.set("")
        self.reset_search()
        self.show_mode("catalog" if self.discover else "installed")

    def set_discover(self, discover):
        self.discover = discover
        if discover:
            self.mode_bar.pack_forget()
            self.show_mode("catalog")
        else:
            self.mode_bar.pack(before=self.toolbar, fill="x", pady=(0, 9))
            self.show_mode(self.content_mode)

    def show_mode(self, mode):
        self.mode = mode
        if not self.discover:
            self.content_mode = mode
        tabs = {"catalog": self.catalog_tab, "installed": self.installed_tab, "import": self.import_tab}
        for key, tab in tabs.items():
            tab.configure(style="GoldButton.TButton" if mode == key else "GhostButton.TButton")
        for widget in (self.search_bar, self.installed_bar, self.scroller, self.installed_scroller, self.import_view, self.export_actions):
            widget.pack_forget()
        if mode == "catalog":
            self.search_bar.pack(fill="x")
            self.scroller.pack(fill="both", expand=True)
            self.show_more_button()
            self.show_search_hint()
            if self.visible and not self.started:
                self.fetch_page()
            self.queue_viewport()
        elif mode == "installed":
            self.installed_bar.pack(fill="x")
            self.installed_scroller.pack(fill="both", expand=True)
            self.more.pack_forget()
            self.export_actions.pack(side="right", padx=(10, 0))
            self.refresh_installed()
        else:
            self.import_view.pack(fill="both", expand=True)
            self.more.pack_forget()
            self.show_import_hint()

    def reset_search(self):
        self.search_text.set("")
        self.search()

    def search(self):
        self.query = self.search_text.get().strip()
        self.generation += 1
        self.requesting = False
        self.failed = False
        self.started = False
        self.offset = self.total = 0
        self.hits.clear()
        self.hit_ids.clear()
        self.more.pack_forget()
        for card in self.cards.values():
            card.frame.destroy()
        self.cards.clear()
        self.scroller.set_virtual_height(0)
        self.scroller.canvas.yview_moveto(0)
        if self.mode == "catalog":
            self.show_search_hint()
            if self.visible:
                self.fetch_page()

    def fetch_page(self):
        if self.profile is None or self.requesting or (self.started and not self.failed and self.offset >= self.total):
            return
        generation, profile, query, offset = self.generation, self.profile, self.query, self.offset
        sort = CATALOG_SORTS[self.catalog_sort.get()]
        self.started = self.requesting = True
        self.failed = False
        self.show_more_button()
        self.show_search_hint()

        def fetch():
            try:
                result = self.api.search(profile, query, offset, PAGE_SIZE, sort=sort)
            except Exception as exc:
                logging.exception("Modrinth catalog request failed")
                self.app.post(receive, exc)
            else:
                self.app.post(receive, result)

        def receive(result):
            if generation != self.generation:
                return
            self.requesting = False
            if isinstance(result, Exception):
                self.failed = True
                self.show_search_hint(str(result))
                self.show_more_button()
                return
            hits = result["hits"]
            self.offset += len(hits)
            self.total = result["total_hits"] if hits else self.offset
            for hit in hits:
                key = hit["project_id"]
                if key not in self.hit_ids:
                    self.hit_ids.add(key)
                    self.hits.append(hit)
            self.scroller.set_virtual_height(len(self.hits) * CARD_STRIDE + 12)
            self.show_more_button()
            self.show_search_hint()
            self.queue_viewport()

        threading.Thread(target=fetch, daemon=True).start()

    def show_more_button(self):
        if self.mode == "catalog" and not self.requesting and (self.failed or self.offset < self.total):
            self.more.configure(text="Повторить" if self.failed else "Показать ещё")
            self.more.pack(side="right", padx=(10, 0))
        else:
            self.more.pack_forget()

    def show_search_hint(self, error=None):
        if self.mode != "catalog":
            return
        if error:
            text = error
        elif not self.profile:
            text = "Для модов выбери или создай сборку с Fabric, Forge или NeoForge."
        elif self.requesting and not self.hits:
            text = "Загрузка каталога модов…"
        elif self.requesting:
            text = f"Модов загружено {len(self.hits)} из {self.total}. Загружаю ещё…"
        elif self.started and not self.hits:
            text = "Для этого профиля подходящих модов не найдено."
        elif self.hits:
            text = f"Модов загружено {len(self.hits)} из {self.total}"
        else:
            text = ""
        self.hint.set(text)

    def queue_viewport(self):
        if self.scroll_job is None and self.visible and self.mode == "catalog":
            self.scroll_job = self.app.root.after(70, self.update_viewport)

    def update_viewport(self):
        self.scroll_job = None
        if not self.visible or self.mode != "catalog":
            return
        canvas = self.scroller.canvas
        top = max(0, int(canvas.canvasy(0)))
        start = max(0, top // CARD_STRIDE - 1)
        stop = min(len(self.hits), (top + canvas.winfo_height()) // CARD_STRIDE + 2)
        visible_ids = {self.hits[index]["project_id"] for index in range(start, stop)}
        for key in self.cards.keys() - visible_ids:
            self.cards.pop(key).frame.destroy()
        self.scroller.place_window(start * CARD_STRIDE, max(1, (stop - start) * CARD_STRIDE + 12))
        locked = self.app.busy or self.app.process is not None
        for index in range(start, stop):
            hit = self.hits[index]
            key = hit["project_id"]
            if key not in self.cards:
                self.cards[key] = ModCard(self, self.scroller.content, hit)
            card = self.cards[key]
            card.frame.place(x=10, y=8 + (index - start) * CARD_STRIDE, relwidth=1, width=-20, height=CARD_HEIGHT)
            card.update_action(key in self.installed_ids, locked)
            if top - CARD_STRIDE < (index + 1) * CARD_STRIDE and index * CARD_STRIDE < top + canvas.winfo_height() + CARD_STRIDE:
                card.load_media()
        if self.hits and not self.failed and stop >= len(self.hits) - 1 and self.offset < self.total:
            self.fetch_page()

    def picture(self, label, url, size):
        def show(image):
            if image is not None and label.winfo_exists():
                label.photo = ImageTk.PhotoImage(image, master=label)
                label.configure(text="", image=label.photo)

        self.previews.request(url, size, True, show)

    def open_gallery(self, hit, urls):
        if not urls:
            return
        dialog = InlinePanel(self.app.root, hit["title"], width=820, height=475)
        controls = tk.Frame(dialog.body, bg=STONE)
        controls.pack(side="bottom", fill="x", pady=(8, 0))
        surface = tk.Frame(dialog.body, bg=WELL)
        surface.pack(fill="both", expand=True)
        image_label = tk.Label(surface, bg=WELL, fg=TEXT, font=face(19))
        image_label.place(relwidth=1, relheight=1)
        position = tk.StringVar(master=dialog)
        ttk.Label(controls, textvariable=position, style="Stone.TLabel").pack(side="left", padx=(0, 10))
        selected = 0

        def load(step=0):
            nonlocal selected
            selected = (selected + step) % len(urls)
            index = selected
            position.set(f"{index + 1} из {len(urls)}")
            image_label.configure(image="", text="Загрузка скриншота…")

            def show(image):
                if not dialog.winfo_exists() or selected != index:
                    return
                if image is None:
                    image_label.configure(text="Скриншот недоступен")
                else:
                    image_label.photo = ImageTk.PhotoImage(image, master=dialog)
                    image_label.configure(text="", image=image_label.photo)

            self.previews.request(urls[index], (max(1, surface.winfo_width()), max(1, surface.winfo_height())),
                                  False, show)

        if len(urls) > 1:
            for label, step in (("←", -1), ("→", 1)):
                arrow = button(controls, label, lambda step=step: load(step))
                arrow.pack(side="left", padx=(0, 4))
                arrow.bind("<Left>", lambda _: load(-1))
                arrow.bind("<Right>", lambda _: load(1))
        close = button(controls, "Закрыть", dialog.destroy)
        close.pack(side="right")
        dialog.open(close)
        dialog.update_idletasks()
        load()

    def refresh_installed(self):
        self.installed_ids = set()
        self.receipts = {}
        if self.profile:
            try:
                self.receipts = self.api.installed(self.profile)
                self.installed_ids = set(self.receipts)
                files = self.api.list_files(self.profile) if self.mode == "installed" else []
            except (OSError, ValueError, LauncherError):
                logging.exception("Could not read the mod list")
                if self.mode == "installed":
                    self.render_installed([], message="Не удалось прочитать список установленных модов.")
                self.update_controls()
                return
        else:
            files = []
        if self.mode == "installed":
            if self.profile and self.installed_sort.get() == INSTALLED_SORTS[1]:
                mods_dir = self.profile.mods_dir

                def newest(item):
                    try:
                        return -(mods_dir / item[0]).stat().st_mtime_ns
                    except OSError:
                        return 0

                files.sort(key=newest)
            else:
                files.sort(key=lambda item: (item[1].casefold(), item[0].casefold()))
            self.render_installed(files)
        self.update_controls()

    def render_installed(self, files, *, message="В этом профиле пока нет модов"):
        content = self.installed_scroller.content
        selected = set(self.selected_names())
        self.installed_choices.clear()
        self.mod_checks.clear()
        for child in content.winfo_children():
            child.destroy()
        self.remove_buttons.clear()
        if not files:
            ttk.Label(content, text=message, style="WellMuted.TLabel").pack(pady=23)
        for filename, title, version in files:
            original = mod_filename(filename)
            active = filename == original
            tracked = next(((key, data) for key, data in self.receipts.items()
                            if data["filename"].casefold() == original.casefold()), None)
            local = None if tracked else read_mod(self.profile.mods_dir / filename)
            row, body = raised_panel(content, CARD)
            row.pack(fill="x", pady=(0, 7))
            choice = tk.BooleanVar(master=self.app.root, value=filename in selected)
            self.installed_choices[filename] = choice
            check = ttk.Checkbutton(body, variable=choice, command=self.update_export_controls, style="Card.TCheckbutton")
            check.pack(side="left", padx=(10, 0))
            self.mod_checks.append(check)
            if tracked or (local and local.icon):
                icon = tk.Label(body, bg=CARD)
                icon.pack(side="left", padx=(7, 0))
                if tracked:
                    if url := tracked[1].get("icon_url"):
                        self.picture(icon, url, (40, 40))
                    else:
                        def show_icon(image, label=icon):
                            if image is not None and label.winfo_exists():
                                label.photo = ImageTk.PhotoImage(image, master=label)
                                label.configure(image=label.photo)

                        self.previews.project_icon(tracked[0], (40, 40), show_icon)
                else:
                    try:
                        with Image.open(BytesIO(local.icon)) as source:
                            if source.width * source.height <= MAX_IMAGE_PIXELS:
                                image = ImageOps.contain(source.convert("RGBA"), (40, 40))
                                icon.photo = ImageTk.PhotoImage(image, master=icon)
                                icon.configure(image=icon.photo)
                    except (OSError, ValueError, Image.DecompressionBombError):
                        pass
            info = tk.Frame(body, bg=CARD, padx=10, pady=8)
            info.pack(side="left", fill="x", expand=True)
            if tracked:
                details = button(info, title, lambda project=tracked[0]: self.open_project(project),
                                 "Compact.StoneButton")
                details.pack(anchor="w")
            else:
                ttk.Label(info, text=local.title, style="CardHeading.TLabel").pack(anchor="w")
            shown_version = local.version if local and local.version else version
            ttk.Label(info, text=f"{shown_version} · {'Включён' if active else 'Отключён'}",
                      style="CardAuthor.TLabel").pack(anchor="w")
            ttk.Label(info, text=original, style="CardMuted.TLabel", wraplength=440).pack(anchor="w")
            remove = button(body, "Удалить", lambda name=filename: self.remove_mod(name), "RemoveButton")
            remove.pack(side="right", padx=10, pady=6)
            self.remove_buttons.append(remove)
            toggle = button(body, "Отключить" if active else "Включить",
                            lambda name=filename: self.toggle_mod(name))
            toggle.pack(side="right", pady=6)
            self.remove_buttons.append(toggle)

    def open_project(self, project):
        def display(payload):
            dialog = InlinePanel(self.app.root, payload["title"], width=720, height=460)
            urls = gallery_urls(payload)
            if urls:
                action = dialog.actions("Скриншоты", lambda: self.open_gallery(payload, urls), cancel="Закрыть")
            else:
                action = dialog.actions("Закрыть", dialog.destroy, cancel=None)
            message_view(dialog.body, payload.get("body") or payload.get("description") or "Описание отсутствует.")
            dialog.open(action)

        self.app.start_job("Загрузка информации о моде…", lambda: project_details(project), display)

    def selected_names(self):
        return [name for name, choice in self.installed_choices.items() if choice.get()]

    def set_selection(self, value):
        for choice in self.installed_choices.values():
            choice.set(value)
        self.update_export_controls()

    def update_export_controls(self):
        if self.mode != "installed":
            return
        selected = len(self.selected_names())
        total = len(self.installed_choices)
        locked = not self.profile or self.app.busy or self.app.process is not None
        self.hint.set(f"Отмечено {selected} из {total}")
        self.select_all.state(["disabled" if locked or selected == total else "!disabled"])
        for control in (self.select_none, self.export_button):
            control.state(["disabled" if locked or not selected else "!disabled"])

    def update_controls(self):
        locked = self.app.busy or self.app.process is not None
        for key, card in self.cards.items():
            card.update_action(key in self.installed_ids, locked)
        for control in self.mod_checks + self.remove_buttons + [self.folder_button, self.import_button]:
            control.state(["disabled" if locked or not self.profile else "!disabled"])
        for control in (self.search_entry, self.search_button, self.reset_button, self.catalog_sort_select, self.installed_sort_select):
            control.state(["!disabled" if self.profile else "disabled"])
        self.update_export_controls()

    def export_selected(self):
        profile = self.profile
        names = self.selected_names()
        if not profile or not names or self.app.busy or self.app.process is not None:
            return
        def save(destination):
            def action():
                return export_mods(profile, names, destination, self.app.callbacks()["setStatus"])

            def done(count):
                self.app.status.set(f"Сохранён архив {destination.name}. Модов: {count}.")

            self.app.start_job("Подготовка ZIP…", action, done)

        choose_path(self.app.root, "Сохранить сборку модов", save, mode="save", extensions=(".zip",),
                    filename=f"minecraft-{profile.version}-{profile.loader}-mods.zip")

    def show_import_hint(self):
        self.hint.set("Моды и настройки будут добавлены в выбранную сборку." if self.profile else
                      "Для импорта выбери сборку с Fabric, Forge или NeoForge.")

    def choose_mod_files(self):
        choose_path(self.app.root, "Импорт модов", self.import_files, mode="multiple", extensions=MOD_SUFFIXES)

    def import_files(self, paths):
        profile = self.profile
        if not profile:
            self.app.status.set("Сначала выбери сборку с загрузчиком модов.")
            return False
        if self.app.busy or self.app.process is not None:
            self.app.status.set("Дождись завершения текущей операции или выхода из игры.")
            return False
        self.import_summary.set("Проверяю файлы…")

        def action():
            try:
                return import_preview(profile, paths, self.app.callbacks()["setStatus"])
            except Exception:
                self.app.post(self.import_summary.set, "Импорт не завершён.")
                raise

        self.app.start_job("Подготовка импорта модов…", action, self.confirm_local_import)
        return True

    def confirm_local_import(self, plan):
        form = Form(self.app, "Проверка импорта модов", 650)
        form.label(f"{plan.profile.name} · {plan.profile.edition}")
        scroller = ScrollPane(form.body, lambda: None)
        scroller.canvas.configure(height=270)
        scroller.pack(fill="both", expand=True)
        choices = []
        labels = {"ok": "Добавить", "warn": "Добавить после предупреждения", "block": "Заблокировано",
                  "conflict": "Заменить существующий файл", "skip": "Пропустить"}
        for entry in plan.entries:
            row, body = raised_panel(scroller.content, CARD)
            row.pack(fill="x", pady=3, padx=4)
            box = tk.Frame(body, bg=CARD, padx=8, pady=5)
            box.pack(fill="x")
            ttk.Label(box, text=entry.relative.as_posix(), style="CardText.TLabel",
                      wraplength=560).pack(anchor="w")
            if entry.reason:
                ttk.Label(box, text=entry.reason, style="CardMuted.TLabel", wraplength=560).pack(anchor="w")
            selected = tk.BooleanVar(master=form.window, value=entry.state == "ok")
            choices.append(selected)
            if entry.state in {"ok", "warn", "conflict"}:
                ttk.Checkbutton(box, text=labels[entry.state], variable=selected,
                                style="Card.TCheckbutton").pack(anchor="w")
                if entry.state == "conflict":
                    ttk.Label(box, text="Без галочки сохранятся текущие настройки.",
                              style="CardMuted.TLabel").pack(anchor="w")
            else:
                ttk.Label(box, text=labels[entry.state], style="CardAuthor.TLabel").pack(anchor="w")

        def finish(count):
            self.refresh_installed()
            summary = f"Импортировано файлов: {count}."
            self.import_summary.set(summary)
            self.app.status.set(summary)

        confirmed = False

        def submit():
            nonlocal confirmed
            selected = [choice.get() for choice in choices]
            confirmed = True
            form.window.destroy()
            self.app.start_job("Импорт модов и настроек…", lambda: self.app.protected(plan.profile, lambda: plan.apply(selected)), finish)

        def cancel(event):
            if event.widget is form.window and not confirmed:
                plan.close()
                self.import_summary.set("Импорт отменён.")

        form.window.bind("<Destroy>", cancel, add=True)
        form.actions("Импортировать", submit)

    def install_mod(self, hit):
        profile = self.profile
        if not profile:
            return

        def done(count):
            self.refresh_installed()
            self.app.status.set(f"{hit['title']} установлен. Файлов добавлено: {count}." if count else "Мод уже установлен.")

        def prepare():
            resolved, files = self.api.plan_install(profile, hit)
            changes, plan = self.api.plan_enable(profile, [key for mod in resolved.values() for key in mod["requires"]],
                                                 resolved=resolved, files=files)
            return changes, plan

        def confirm(result):
            changes, plan = result
            resolved, _files = plan
            if not resolved:
                done(0)
                return
            form = Form(self.app, "Установить мод")
            form.label(f"{profile.name} · {profile.edition}")
            form.label(hit["title"])
            dependencies = [f"{item['title']} · {item['version']}" for key, item in resolved.items()
                            if key != hit["project_id"]]
            if dependencies:
                form.label("Обязательные зависимости для загрузки\n" + "\n".join(dependencies))
            if changes:
                form.label("Будут включены зависимости\n" + "\n".join(target.name for _, target in changes))

            def submit():
                form.window.destroy()
                self.app.start_job("Установка мода…", lambda: self.app.protected(profile, lambda: self.api.toggle(
                    profile, changes, plan, self.app.callbacks()["setStatus"],
                )), done)

            form.actions("Установить", submit)

        self.app.start_job(f"Подбор версии {hit['title']}…", prepare, confirm)

    def toggle_mod(self, filename):
        profile = self.profile
        if not profile:
            return
        enabling = filename.casefold().endswith(".disabled")
        action = "Включить" if enabling else "Отключить"

        def confirm(result):
            changes, plan = result
            resolved, _files = plan
            def finish(_count):
                self.refresh_installed()
                self.app.status.set("Состояние модов сохранено.")

            def apply():
                self.app.start_job(f"{action} моды…", lambda: self.app.protected(profile, lambda: self.api.toggle(
                    profile, changes, plan, self.app.callbacks()["setStatus"],
                )), finish)

            if len(changes) > 1 or resolved:
                names = "\n".join(mod_filename(target.name) for _, target in changes)
                downloads = "\n".join(item["title"] for item in resolved.values())
                message = f"{profile.name}\n\n{names}" + (f"\n\nФайлы для загрузки\n{downloads}" if downloads else "")
                show_dialog(self.app.root, f"{action} моды", message, accept=action, on_accept=apply)
            else:
                apply()

        self.app.start_job("Проверка обязательных зависимостей…", lambda: self.api.plan_toggle(profile, filename), confirm)

    def remove_mod(self, filename):
        profile = self.profile
        if not profile:
            return

        def done(_result):
            self.refresh_installed()
            self.app.status.set("Мод удалён из выбранного профиля.")

        def remove():
            self.app.start_job("Удаление мода…", lambda: self.app.protected(profile, lambda: self.api.remove(profile, filename)), done)

        show_dialog(self.app.root, "Удалить мод", f"Удалить {filename} из профиля?", accept="Удалить",
                    on_accept=remove, destructive=True)

    def open_mod_folder(self):
        if self.profile:
            self.app.open_folder(self.profile.mods_dir)
