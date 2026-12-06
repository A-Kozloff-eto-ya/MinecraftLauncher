from __future__ import annotations

import tkinter as tk
from tkinter import font, ttk

from pixel_ui import CARD, INK, MUTED, STONE, TEXT, TINT, build_icon, button, face, icon, raised_panel


class ScrollPage(tk.Frame):
    """A full page viewport, including its heading and sections."""

    def __init__(self, parent):
        super().__init__(parent, bg=STONE)
        self.canvas = tk.Canvas(self, bg=STONE, highlightthickness=0, takefocus=False, yscrollincrement=24)
        self.canvas.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        scroll.pack(side="right", fill="y")
        self.canvas.configure(yscrollcommand=scroll.set)
        self.body = tk.Frame(self.canvas, bg=STONE, padx=24, pady=20)
        self.window = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda _: self.canvas.configure(scrollregion=self.canvas.bbox(self.window)))
        self.canvas.bind("<Configure>", lambda event: self.canvas.itemconfigure(self.window, width=event.width))
        root = self.winfo_toplevel()
        root.bind("<MouseWheel>", self.on_wheel, add=True)

    @staticmethod
    def on_wheel(event):
        widget = event.widget.winfo_containing(event.x_root, event.y_root)
        while widget is not None:
            if isinstance(widget, ScrollPage):
                widget.canvas.yview_scroll(-int(event.delta / 120) * 3, "units")
                return "break"
            widget = widget.master
        return None

    def reveal(self, widget):
        top = self.canvas.canvasy(0)
        y = widget.winfo_rooty() - self.canvas.winfo_rooty() + top
        viewport = self.canvas.winfo_height()
        height = self.body.winfo_height()
        if height <= viewport:
            return
        if y < top:
            self.canvas.yview_moveto(y / height)
        elif y + widget.winfo_height() > top + viewport:
            self.canvas.yview_moveto((y + widget.winfo_height() - viewport) / height)


class BuildCard(tk.Frame):
    def __init__(self, parent, app, profile, *, quick=False):
        accent = quick and profile.id == app.selected_id
        bg = TINT if accent else CARD
        super().__init__(parent, bg=STONE, borderwidth=0)
        self.profile = profile
        self.name_font = font.nametofont("TkDefaultFont", root=parent).copy()
        self.name_font.configure(family=face(10)[0], size=10, weight="bold")
        self.meta_font = self.name_font.copy()
        self.meta_font.configure(size=9, weight="normal")
        surface, inner = raised_panel(self, bg)
        surface.pack(fill="both", expand=True)
        row = tk.Frame(inner, bg=bg, padx=6, pady=4)
        row.pack(fill="x")
        row.columnconfigure(1, weight=1)
        self.play = button(row, "  Играть" if accent else "Играть",
                           lambda: app.play_build(profile.id),
                           "GrassButton" if accent else "Compact.StoneButton",
                           image=icon(row, "play", 15, INK if accent else TEXT),
                           compound="left" if accent else "none")
        self.play.grid(row=0, column=2, rowspan=2, padx=(6, 0))
        cover = tk.Label(row, bg=bg, borderwidth=0, image=build_icon(row, profile.loader, 42), cursor="hand2")
        cover.grid(row=0, column=0, rowspan=2, padx=(0, 7))
        self.details = button(row, profile.name, lambda: app.select_build(profile.id),
                              "ActiveBuildTile" if accent else "BuildTile", width=1, cursor="hand2")
        self.details.grid(row=0, column=1, sticky="sew")
        self.meta = tk.Label(row, bg=bg, fg=MUTED, font=self.meta_font, width=1, anchor="w", borderwidth=0)
        self.meta.grid(row=1, column=1, sticky="new", padx=4)
        self.details.bind("<Configure>", self.fit)
        cover.bind("<Button-1>", lambda _: self.details.invoke())
        self.meta.bind("<Button-1>", lambda _: self.details.invoke())

    def fit(self, event):
        available = max(14, event.width - 9)

        def shorten(value, typeface):
            if typeface.measure(value) <= available:
                return value
            while value and typeface.measure(value + "…") > available:
                value = value[:-1]
            return value.rstrip() + "…"

        self.details.configure(text=shorten(self.profile.name, self.name_font))
        self.meta.configure(text=shorten(self.profile.edition, self.meta_font))


class LibraryPage:
    def __init__(self, app, parent):
        self.app = app
        self.page = ScrollPage(parent)
        body = self.page.body
        self.search = tk.StringVar(master=parent)
        self.sort = tk.StringVar(master=parent, value="По названию")
        self.tiles = []
        self.quick_tiles = []

        header = tk.Frame(body, bg=STONE)
        header.pack(fill="x", pady=(0, 21))
        self.import_button = button(header, "  Импорт", app.builds.open_import,
                                    image=icon(header, "download", 16), compound="left")
        self.import_button.pack(side="right")
        self.create = button(header, "  Создать сборку", app.builds.open_create, "GrassButton",
                             image=icon(header, "plus", 17, INK), compound="left")
        self.create.pack(side="right", padx=(0, 8))
        ttk.Label(header, text="Играть", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(header, text="Быстрый запуск и библиотека сборок Minecraft",
                  style="StoneMuted.TLabel").pack(anchor="w", pady=(1, 0))

        self.quick = tk.Frame(body, bg=STONE)
        self.quick.pack(fill="x", pady=(0, 23))
        ttk.Label(self.quick, text="Быстрый запуск", style="Section.TLabel").pack(anchor="w", pady=(0, 9))
        self.quick_grid = tk.Frame(self.quick, bg=STONE)
        self.quick_grid.pack(fill="x")
        self.welcome, welcome_body = raised_panel(body, CARD)
        welcome = tk.Frame(welcome_body, bg=CARD, padx=22, pady=24)
        welcome.pack(fill="x")
        tk.Label(welcome, bg=CARD, image=icon(body, "cube", 56, "#78efac", TINT), borderwidth=0).pack()
        ttk.Label(welcome, text="Первая сборка", style="CardHeading.TLabel").pack(pady=(10, 4))
        ttk.Label(welcome, text="Выбери версию Minecraft или импортируй готовую сборку.",
                  style="CardMuted.TLabel").pack()
        self.empty_create = button(welcome, "Создать сборку", app.builds.open_create, "GrassButton")
        self.empty_create.pack(pady=(14, 0))

        self.library = tk.Frame(body, bg=STONE)
        self.library.pack(fill="x")
        section = tk.Frame(self.library, bg=STONE)
        section.pack(fill="x", pady=(0, 9))
        ttk.Label(section, text="Библиотека", style="Section.TLabel").pack(side="left")
        self.count = ttk.Label(section, style="StoneMuted.TLabel")
        self.count.pack(side="left", padx=10)

        toolbar = tk.Frame(self.library, bg=STONE)
        toolbar.pack(fill="x", pady=(0, 10))
        search_icon = tk.Label(toolbar, bg=STONE, image=icon(toolbar, "search", 18, MUTED), borderwidth=0)
        search_icon.pack(side="left", padx=(0, 6))
        ttk.Label(toolbar, text="Поиск сборок", style="StoneMuted.TLabel").pack(side="left", padx=(0, 9))
        search = ttk.Entry(toolbar, textvariable=self.search, style="Menu.TEntry")
        search.pack(side="left", fill="x", expand=True)
        self.clear = button(toolbar, "Сбросить", lambda: self.search.set(""), "GhostButton")
        self.clear.pack(side="left", padx=(3, 5))
        order = ttk.Combobox(toolbar, textvariable=self.sort, state="readonly", style="Menu.TCombobox",
                             values=("По названию", "Недавно запущенные"), width=20)
        order.pack(side="right")
        order.bind("<<ComboboxSelected>>", lambda _: self.render_tiles())
        search.bind("<FocusIn>", lambda _: self.page.reveal(search))
        self.grid = tk.Frame(self.library, bg=STONE)
        self.grid.pack(fill="x")
        self.empty = tk.Label(self.grid, text="Сборки не найдены.", bg=CARD, fg=TEXT,
                              font=face(10), padx=15, pady=18, anchor="w")
        self.search.trace_add("write", lambda *_: self.render_tiles())
        body.bind("<Configure>", self.resize, add=True)
        self.columns = 0

    def resize(self, _event=None):
        columns = min(3, max(1, (self.page.body.winfo_width() - 48) // 280))
        if columns != self.columns:
            self.columns = columns
            self.position(self.grid, self.tiles)
            self.position(self.quick_grid, self.quick_tiles)
            if self.empty.winfo_manager():
                self.empty.grid_configure(columnspan=columns)

    def position(self, parent, tiles):
        columns = max(1, self.columns)
        for column in range(3):
            active = column < columns
            parent.columnconfigure(column, weight=int(active), uniform="builds" if active else "")
        for index, tile in enumerate(tiles):
            row, column = divmod(index, columns)
            tile.grid(row=row, column=column, sticky="ew", padx=(0, 0 if column == columns - 1 else 8),
                      pady=(0, 8))

    def fill_cards(self, parent, tiles, profiles, *, quick=False):
        for tile in tiles:
            tile.destroy()
        tiles[:] = [BuildCard(parent, self.app, profile, quick=quick) for profile in profiles]
        for tile in tiles:
            for control in (tile.play, tile.details):
                control.bind("<FocusIn>", lambda _, card=tile: self.page.reveal(card))
        self.position(parent, tiles)

    def render(self):
        profiles = self.app.profiles
        selected = self.app.selected_id
        recent = list(dict.fromkeys([selected, *self.app.recent_builds]))
        quick = [profiles[key] for key in recent if key in profiles][:3]
        self.fill_cards(self.quick_grid, self.quick_tiles, quick, quick=True)
        if profiles:
            self.welcome.pack_forget()
            self.library.pack(fill="x")
            self.quick.pack(before=self.library, fill="x", pady=(0, 15))
        else:
            self.quick.pack_forget()
            self.library.pack_forget()
            self.welcome.pack(fill="x")
        self.render_tiles()

    def render_tiles(self):
        needle = self.search.get().strip().casefold()
        self.clear.state(["!disabled" if self.search.get() else "disabled"])
        profiles = sorted(self.app.profiles.values(), key=lambda item: (item.name.casefold(), item.id))
        if self.sort.get() == "Недавно запущенные":
            order = {identifier: index for index, identifier in enumerate(self.app.recent_builds)}
            profiles.sort(key=lambda item: order.get(item.id, len(order)))
        visible = [item for item in profiles if needle in f"{item.name} {item.edition}".casefold()]
        self.count.configure(text=f"{len(visible)} из {len(profiles)}" if needle else str(len(profiles)))
        self.fill_cards(self.grid, self.tiles, visible)
        if visible:
            self.empty.grid_remove()
        else:
            self.empty.grid(row=0, column=0, columnspan=max(1, self.columns), sticky="ew")
        self.update_controls()

    def update_controls(self):
        state = "disabled" if self.app.locked else "!disabled"
        for control in (self.create, self.import_button, self.empty_create,
                        *(tile.play for tile in (*self.tiles, *self.quick_tiles))):
            control.state([state])
