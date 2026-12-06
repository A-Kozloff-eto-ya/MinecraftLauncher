from __future__ import annotations

import tkinter as tk
from tkinter import font, ttk

from PIL import Image, ImageDraw, ImageTk


SOIL = "#151619"
STONE = SOIL
CARD = "#222328"
WELL = "#1b1c20"
EDGE = "#303239"
TEXT = "#f2f3f5"
MUTED = "#a9abb3"
GOLD = "#e5bf83"
MOSS = "#1bd96a"
RAIL = "#1b1c20"
TINT = "#23362e"
INK = "#0a2314"
FAMILY = "Segoe UI"


def face(size: int, bold: bool = False, *, title: bool = False) -> tuple:
    return (FAMILY, size, "bold" if bold or title else "normal")


def configure_theme(root: tk.Tk) -> None:
    style = ttk.Style(root)
    style.theme_use("clam")
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkCaptionFont", "TkSmallCaptionFont"):
        font.nametofont(name, root=root).configure(family=FAMILY, size=10)
    style.configure(".", font=face(10), foreground=TEXT, background=STONE, borderwidth=0)
    for name, background in (("Stone", STONE), ("Card", CARD), ("Well", WELL), ("Rail", RAIL), ("Tint", TINT)):
        style.configure(f"{name}.TFrame", background=background)
        style.configure(f"{name}.TLabel", background=background, foreground=TEXT)
        style.configure(f"{name}Muted.TLabel", background=background, foreground=MUTED, font=face(10))
    style.configure("Heading.TLabel", font=face(26, True), foreground=TEXT, background=STONE)
    style.configure("Section.TLabel", font=face(15, True), foreground=TEXT, background=STONE)
    style.configure("RailCaption.TLabel", font=face(8, True), foreground=MUTED, background=RAIL)
    style.configure("CardHeading.TLabel", font=face(13, True), foreground=TEXT, background=CARD)
    style.configure("CardAuthor.TLabel", font=face(10), foreground=MUTED, background=CARD)
    style.configure("CardText.TLabel", font=face(10), foreground=TEXT, background=CARD)
    style.configure("Footer.TLabel", background=SOIL, foreground=MUTED, font=face(9))
    style.configure("TSeparator", background=EDGE, lightcolor=EDGE, darkcolor=EDGE)
    field = button_art(root, WELL, EDGE)
    field_focus = button_art(root, WELL, MOSS)
    field_disabled = button_art(root, STONE, EDGE)
    root.field_images = (field, field_focus, field_disabled)
    style.element_create("Menu.field", "image", field, ("disabled", field_disabled), ("focus", field_focus),
                         border=9, padding=0, sticky="nsew")
    style.layout("Menu.TEntry", [("Menu.field", {"sticky": "nsew", "children": [
        ("Entry.padding", {"sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]}),
    ]})])
    style.configure("Menu.TEntry", fieldbackground=WELL, foreground=TEXT, insertcolor=TEXT, padding=(11, 8),
                    selectbackground=TINT, selectforeground=TEXT)
    style.map("Menu.TEntry", bordercolor=[("focus", MOSS)], fieldbackground=[("disabled", STONE)])
    style.configure("Menu.TCombobox", fieldbackground=CARD, background=CARD, foreground=TEXT,
                    arrowcolor=TEXT, padding=(8, 6), borderwidth=1, bordercolor=EDGE,
                    lightcolor=CARD, darkcolor=CARD, arrowsize=13)
    style.map("Menu.TCombobox", fieldbackground=[("readonly", CARD), ("disabled", STONE)],
              selectbackground=[("readonly", CARD)], selectforeground=[("readonly", TEXT)],
              bordercolor=[("focus", MOSS)])
    style.configure("TCheckbutton", background=STONE, foreground=TEXT, indicatorbackground=WELL,
                    indicatorcolor=MOSS, font=face(10), focuscolor=MOSS)
    style.map("TCheckbutton", background=[("active", STONE)], indicatorbackground=[("selected", TINT)])
    style.configure("Card.TCheckbutton", background=CARD, indicatorsize=14, indicatormargin=(3, 5))
    style.map("Card.TCheckbutton", background=[("active", CARD)], indicatorbackground=[("selected", TINT)])
    style.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Vertical.Scrollbar.thumb", {"sticky": "nswe"}),
    ]})])
    style.configure("Vertical.TScrollbar", width=8, background="#454851", troughcolor=STONE,
                    bordercolor=STONE, lightcolor="#454851", darkcolor="#454851", borderwidth=0, gripcount=0)
    style.map("Vertical.TScrollbar", background=[("disabled", STONE), ("active", "#656975")],
              lightcolor=[("disabled", STONE)], darkcolor=[("disabled", STONE)])
    style.configure("Horizontal.TProgressbar", background=MOSS, troughcolor=RAIL, lightcolor=MOSS,
                    darkcolor=MOSS, bordercolor=RAIL, thickness=5)
    root.option_add("*TCombobox*Listbox.background", CARD)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", TINT)
    root.option_add("*TCombobox*Listbox.font", f"{{{FAMILY}}} 10")

    palettes = {
        "StoneButton": ("#2b2d34", "#2b2d34", "#363943", TEXT),
        "GrassButton": (MOSS, MOSS, "#52e98d", INK),
        "GoldButton": (TINT, TINT, "#2c4c3e", "#69e69f"),
        "RemoveButton": (CARD, EDGE, "#482c2a", "#ffb4ab"),
        "GhostButton": ("#00000000", "#00000000", CARD, MUTED),
        "RailButton": ("#00000000", "#00000000", "#2a2c32", MUTED),
        "ActiveRailButton": ("#2a2d33", "#2a2d33", "#333741", "#72eba4"),
        "BuildTile": ("#00000000", "#00000000", "#292b32", TEXT),
        "ActiveBuildTile": ("#00000000", "#00000000", "#2c3c35", TEXT),
    }
    root.button_images = []
    for name, (base, outline, hover, foreground) in palettes.items():
        disabled = ("#00000000" if name in {"GhostButton", "RailButton", "BuildTile", "ActiveBuildTile"}
                    else "#2b2d33")
        images = [button_art(root, fill, border) for fill, border in (
            (base, outline), (hover, outline), (hover, MOSS), (disabled, disabled),
        )]
        root.button_images.extend(images)
        element = f"{name}.surface"
        style.element_create(element, "image", images[0], ("disabled", images[3]), ("focus", images[2]),
                             ("pressed", images[1]), ("active", images[1]), border=8, padding=0, sticky="nsew")
        style.layout(f"{name}.TButton", [(element, {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]}),
        ]})])
        style.configure(f"{name}.TButton", padding=(12, 8), font=face(10, True), foreground=foreground,
                        anchor="center", width=0)
        style.map(f"{name}.TButton", foreground=[("disabled", "#a0a4ad")])
    for name in ("RailButton", "ActiveRailButton"):
        style.configure(f"{name}.TButton", anchor="w", padding=(11, 9))
    for name in ("BuildTile", "ActiveBuildTile"):
        style.configure(f"{name}.TButton", anchor="w", padding=(4, 3), font=face(10, True))
    style.configure("Launch.GrassButton.TButton", font=face(12, True), padding=(18, 10))
    style.configure("Compact.StoneButton.TButton", padding=(9, 5))
    style.configure("Title.BuildTile.TButton", font=face(13, True), padding=(4, 0))


def button_art(root, fill, outline):
    image = Image.new("RGBA", (75, 75))
    ImageDraw.Draw(image).rounded_rectangle((1, 1, 73, 73), 24, fill=fill, outline=outline, width=3)
    return ImageTk.PhotoImage(image.resize((25, 25), Image.Resampling.LANCZOS), master=root)


def button(parent, text, command, style="StoneButton", **kwargs):
    return ttk.Button(parent, text=text, command=command, style=button_style(parent, style), **kwargs)


def button_style(parent, name):
    try:
        color = parent.cget("background")
    except tk.TclError:
        color = STONE
    tag = color.lstrip("#")
    style_name = f"Surface{tag}.{name}.TButton"
    style = ttk.Style(parent)
    if not style.configure(style_name):
        style.configure(style_name, background=color)
        style.map(style_name, background=[("disabled", color), ("active", color)])
    return style_name


def icon(parent, name, size=18, color=TEXT, background=None):
    root = parent.winfo_toplevel()
    if not hasattr(root, "ui_icons"):
        root.ui_icons = {}
    key = (name, size, color, background)
    if key in root.ui_icons:
        return root.ui_icons[key]

    image = Image.new("RGBA", (96, 96))
    draw = ImageDraw.Draw(image)
    inset = 0
    scale = 4
    if background:
        draw.rounded_rectangle((0, 0, 95, 95), radius=20, fill=background)
        inset = 21
        scale = 2.25

    def line(*points):
        draw.line([(round(inset + x * scale), round(inset + y * scale)) for x, y in points],
                  fill=color, width=round(scale * 1.8), joint="curve")

    if name == "play":
        draw.polygon([(inset + x * scale, inset + y * scale) for x, y in ((7, 4), (20, 12), (7, 20))],
                     fill=color)
    elif name == "search":
        draw.ellipse((inset + 4 * scale, inset + 4 * scale, inset + 16 * scale, inset + 16 * scale),
                     outline=color, width=round(scale * 1.8))
        line((15, 15), (21, 21))
    elif name == "person":
        draw.ellipse((inset + 8 * scale, inset + 3 * scale, inset + 16 * scale, inset + 11 * scale),
                     outline=color, width=round(scale * 1.8))
        line((4, 21), (4, 18), (8, 15), (16, 15), (20, 18), (20, 21))
    elif name == "settings":
        for y, x in ((6, 8), (12, 16), (18, 10)):
            line((3, y), (21, y))
            line((x, y - 2), (x, y + 2))
    elif name == "back":
        line((11, 5), (4, 12), (11, 19))
        line((4, 12), (21, 12))
    elif name == "compass":
        draw.ellipse((inset + 2 * scale, inset + 2 * scale, inset + 22 * scale, inset + 22 * scale),
                     outline=color, width=round(scale * 1.8))
        line((16, 8), (14, 14), (8, 16), (10, 10), (16, 8))
    elif name == "plus":
        line((4, 12), (20, 12))
        line((12, 4), (12, 20))
    elif name == "download":
        line((12, 3), (12, 15))
        line((7, 10), (12, 15), (17, 10))
        line((4, 16), (4, 21), (20, 21), (20, 16))
    elif name == "library":
        line((4, 4), (4, 20))
        line((10, 4), (10, 20))
        line((15, 5), (21, 20))
    elif name == "chevron":
        line((9, 5), (16, 12), (9, 19))
    elif name == "shirt":
        line((8, 4), (3, 7), (2, 13), (6, 14), (7, 12), (7, 21), (17, 21),
             (17, 12), (18, 14), (22, 13), (21, 7), (16, 4), (14, 7), (10, 7), (8, 4))
    elif name == "fabric":
        line((7, 20), (17, 10), (17, 5), (12, 5), (7, 10), (7, 20))
        line((7, 20), (13, 18), (18, 13))
    elif name in {"forge", "neoforge"}:
        line((3, 8), (21, 8), (17, 12), (14, 13), (14, 17), (18, 20), (6, 20),
             (10, 17), (10, 13), (6, 12), (3, 8))
        if name == "neoforge":
            line((12, 2), (12, 5))
    else:
        line((12, 2), (21, 7), (21, 17), (12, 22), (3, 17), (3, 7), (12, 2))
        line((3, 7), (12, 12), (21, 7))
        line((12, 12), (12, 22))

    result = ImageTk.PhotoImage(image.resize((size, size), Image.Resampling.LANCZOS), master=root)
    root.ui_icons[key] = result
    return result


def build_icon(parent, loader, size=44):
    glyph, color, background = {
        "vanilla": ("cube", "#acffcb", "#28583e"),
        "fabric": ("fabric", "#ffe4ac", "#615034"),
        "forge": ("forge", "#c5d5ff", "#394768"),
        "neoforge": ("neoforge", "#ffcfb4", "#704937"),
    }.get(loader, ("cube", MUTED, CARD))
    return icon(parent, glyph, size, color, background)


def raised_panel(parent, background=STONE):
    outside = parent.cget("background")
    shell = tk.Frame(parent, background=outside, borderwidth=0)
    curve = tk.Canvas(shell, background=outside, highlightthickness=0, borderwidth=0, takefocus=False)
    curve.place(x=0, y=0, relwidth=1, relheight=1)
    shape = curve.create_polygon(0, 0, 0, 0, 0, 0, fill=background, smooth=True, splinesteps=12)

    def redraw(event):
        w, h = event.width, event.height
        r = min(12, w / 2, h / 2)
        curve.coords(shape, r, 0, w - r, 0, w, 0, w, r, w, h - r, w, h,
                     w - r, h, r, h, 0, h, 0, h - r, 0, r, 0, 0)

    curve.bind("<Configure>", redraw)
    panel = tk.Frame(shell, background=background, borderwidth=0)
    panel.pack(fill="both", expand=True, padx=4, pady=4)
    return shell, panel


class InlinePanel(tk.Frame):
    def __init__(self, parent, title, *, width=580, height=0):
        root = parent.winfo_toplevel()
        super().__init__(root, bg=EDGE, borderwidth=0, padx=1, pady=1, takefocus=True)
        self.width = width
        self.height = height
        self.previous_panel = None
        self.previous_focus = None
        self.preferred_focus = None
        shell, panel = raised_panel(self)
        shell.pack(fill="both", expand=True)
        header = tk.Frame(panel, bg=STONE, padx=18, pady=9)
        header.pack(fill="x")
        self.close_button = button(header, "×", self.destroy, "Compact.StoneButton")
        self.close_button.pack(side="right", anchor="n")
        ttk.Label(header, text=title, style="Heading.TLabel", wraplength=width - 100).pack(
            side="left", fill="x", expand=True)
        self.body = tk.Frame(panel, bg=STONE, padx=18, pady=10)
        self.body.pack(fill="both", expand=True)
        if not getattr(root, "_inline_keys_bound", False):
            root.bind("<Escape>", self.dispatch_key, add=True)
            root.bind("<Tab>", self.dispatch_key, add=True)
            root.bind("<Shift-Tab>", self.dispatch_key, add=True)
            if root.tk.call("tk", "windowingsystem") == "x11":
                root.bind("<ISO_Left_Tab>", self.dispatch_key, add=True)
            root._inline_keys_bound = True

    @staticmethod
    def dispatch_key(event):
        panel = event.widget.winfo_toplevel().grab_current()
        if not isinstance(panel, InlinePanel):
            return None
        if event.keysym == "Escape":
            panel.destroy()
        else:
            reverse = event.state & 1 or event.keysym == "ISO_Left_Tab"
            target = event.widget.tk_focusPrev() if reverse else event.widget.tk_focusNext()
            if target is not None and str(target).startswith(str(panel) + "."):
                target.focus_set()
            else:
                # Restart traversal at the panel boundary to keep focus in the active panel.
                target = panel.tk_focusNext()
                if target is not None and str(target).startswith(str(panel) + "."):
                    if reverse:
                        while (following := target.tk_focusNext()) is not None and str(following).startswith(str(panel) + "."):
                            target = following
                    target.focus_set()
                else:
                    panel.close_button.focus_set()
        return "break"

    def open(self, focus=None):
        root = self.master
        self.previous_focus = root.focus_get()
        self.previous_panel = root.grab_current()
        self.preferred_focus = focus or self.preferred_focus or self.close_button
        root.update_idletasks()
        height = min(max(self.height, self.winfo_reqheight()), max(140, root.winfo_height() - 64))
        self.place(relx=.5, rely=.5, anchor="center",
                   width=min(self.width, root.winfo_width() - 32), height=height)
        self.lift()
        self.grab_set()
        self.preferred_focus.focus_set()

    def actions(self, label, submit, *, cancel="Отмена", style="GrassButton"):
        bar = tk.Frame(self.body, bg=STONE)
        bar.pack(side="bottom", fill="x", pady=(10, 0))
        primary = button(bar, label, submit, style)
        primary.pack(side="right")
        if cancel:
            button(bar, cancel, self.destroy).pack(side="right", padx=(0, 7))
        return primary

    def destroy(self):
        active = self.grab_current() is self
        super().destroy()
        if active and self.previous_panel is not None and self.previous_panel.winfo_exists():
            self.previous_panel.grab_set()
        if active and self.previous_focus is not None and self.previous_focus.winfo_exists():
            self.previous_focus.focus_set()


def show_dialog(root, title, message, *, accept="Закрыть", on_accept=None, destructive=False):
    dialog = InlinePanel(root, title)
    if len(message) > 400 or message.count("\n") > 7:
        message_view(dialog.body, message, lines=9)
    else:
        ttk.Label(dialog.body, text=message, style="Stone.TLabel", wraplength=515, justify="left").pack(anchor="w")

    def submit():
        dialog.destroy()
        if on_accept:
            on_accept()

    action = dialog.actions(accept, submit, cancel="Отмена" if on_accept else None,
                            style="RemoveButton" if destructive else "GrassButton")
    dialog.open(dialog.close_button if destructive else action)


def message_view(parent, message, *, lines=14, wrap="word"):
    row = tk.Frame(parent, bg=STONE)
    row.pack(fill="both", expand=True)
    scroll = ttk.Scrollbar(row, orient="vertical")
    content = tk.Text(row, height=lines, width=1, wrap=wrap, bg=WELL, fg=TEXT, padx=10, pady=8,
                      borderwidth=0, yscrollcommand=scroll.set)
    content.insert("1.0", message)
    content.configure(state="disabled")
    scroll.configure(command=content.yview)
    scroll.pack(side="right", fill="y")
    content.pack(fill="both", expand=True)
    return content
