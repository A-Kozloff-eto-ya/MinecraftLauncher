from __future__ import annotations

import ctypes
import os
import string
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from launcher_core import LauncherError, safe_filename
from pixel_ui import GOLD, STONE, TEXT, TINT, WELL, InlinePanel, button, face, show_dialog


def choose_path(parent, title, on_choose, *, mode="file", initial=None, extensions=(), filename=""):
    panel = InlinePanel(parent, title, width=740, height=440)
    home = Path.home()
    initial = initial or getattr(panel.master, "_file_picker_directory", home)
    current = home
    address = tk.StringVar(master=panel)
    name = tk.StringVar(master=panel, value=filename)
    error = tk.StringVar(master=panel)
    visible = []

    header = tk.Frame(panel.body, bg=STONE)
    header.pack(fill="x")
    field = ttk.Entry(header, textvariable=address, style="Menu.TEntry")
    field.pack(side="left", fill="x", expand=True)
    button(header, "Перейти", lambda: go(address.get())).pack(side="left", padx=(5, 0))
    field.bind("<Return>", lambda _: go(address.get()))
    places = tk.Frame(panel.body, bg=STONE)
    places.pack(fill="x", pady=6)
    button(places, "↑ На уровень выше", lambda: browse(current.parent), "Compact.StoneButton").pack(side="left")
    button(places, "Домашняя папка", lambda: browse(home), "Compact.StoneButton").pack(side="left", padx=5)
    if (downloads := home / "Downloads").is_dir():
        button(places, "Загрузки", lambda: browse(downloads), "Compact.StoneButton").pack(side="left")
    if os.name == "nt":
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        drives = [f"{letter}:\\" for index, letter in enumerate(string.ascii_uppercase) if mask & (1 << index)]
        if drives:
            drive = ttk.Combobox(places, state="readonly", values=drives, width=5, style="Menu.TCombobox")
            drive.pack(side="right")
            drive.bind("<<ComboboxSelected>>", lambda _: browse(Path(drive.get())))

    footer = tk.Frame(panel.body, bg=STONE)
    if mode == "save":
        ttk.Label(footer, text="Имя файла", style="StoneMuted.TLabel").pack(anchor="w", pady=(5, 0))
        name_field = ttk.Entry(footer, textvariable=name, style="Menu.TEntry")
        name_field.pack(fill="x")
        name_field.bind("<Return>", lambda _: submit())
    elif mode == "multiple":
        ttk.Label(footer, text="Ctrl — выбрать несколько файлов", style="StoneMuted.TLabel").pack(anchor="w")
    ttk.Label(footer, textvariable=error, foreground=GOLD, background=STONE, wraplength=670).pack(anchor="w")
    label = {"folder": "Выбрать папку", "save": "Сохранить", "multiple": "Добавить файлы"}.get(mode, "Выбрать")
    panel.actions(label, lambda: submit())
    footer.pack(side="bottom", fill="x")

    listing = tk.Frame(panel.body, bg=STONE)
    listing.pack(fill="both", expand=True)
    scroll = ttk.Scrollbar(listing, orient="vertical")
    listing_box = tk.Listbox(listing, selectmode="extended" if mode == "multiple" else "browse",
                            exportselection=False, bg=WELL, fg=TEXT, font=face(10),
                            selectbackground=TINT, yscrollcommand=scroll.set)
    scroll.configure(command=listing_box.yview)
    scroll.pack(side="right", fill="y")
    listing_box.pack(side="left", fill="both", expand=True)

    def complete(value):
        panel.master._file_picker_directory = current
        panel.destroy()
        on_choose(value)

    def browse(path):
        nonlocal current
        try:
            path = path.resolve()
            folders, files = [], []
            for entry in path.iterdir():
                if entry.is_dir():
                    folders.append(entry)
                elif mode != "folder" and (not extensions or entry.suffix.casefold() in extensions):
                    files.append(entry)
        except (OSError, RuntimeError) as exc:
            error.set(f"Не удалось открыть папку. {exc}")
            return
        current = path
        address.set(str(path))
        visible[:] = [(entry, True) for entry in sorted(folders, key=lambda entry: entry.name.casefold())]
        visible.extend((entry, False) for entry in sorted(files, key=lambda entry: entry.name.casefold()))
        listing_box.delete(0, "end")
        for entry, folder in visible:
            listing_box.insert("end", f"[Папка] {entry.name}" if folder else entry.name)
        error.set("")

    def go(value):
        try:
            path = Path(os.path.expandvars(value.strip().strip('"'))).expanduser()
            path = path if path.is_absolute() else current / path
            direct_file = mode in {"file", "multiple"} and path.is_file()
        except (OSError, RuntimeError, ValueError) as exc:
            error.set(f"Не удалось открыть путь. {exc}")
            return
        if not direct_file:
            browse(path)
        elif extensions and path.suffix.casefold() not in extensions:
            error.set("Выбери файл подходящего формата.")
        else:
            complete([path] if mode == "multiple" else path)

    def activation(_event=None):
        selection = listing_box.curselection()
        if len(selection) == 1 and visible[selection[0]][1]:
            browse(visible[selection[0]][0])
        elif mode == "save" and selection:
            name.set(visible[selection[0]][0].name)
            name_field.focus_set()
        else:
            submit()

    def submit():
        selected = [visible[index] for index in listing_box.curselection()]
        if mode == "save":
            chosen = name.get().strip()
            if not chosen:
                error.set("Укажи имя файла.")
                return
            if extensions and not Path(chosen).suffix:
                chosen += extensions[0]
            try:
                destination = current / safe_filename(chosen)
            except LauncherError as exc:
                error.set(str(exc))
                return
            if extensions and destination.suffix.casefold() not in extensions:
                error.set(f"Имя файла должно заканчиваться на {extensions[0]}.")
            elif destination.is_dir():
                error.set("В этой папке уже есть каталог с таким именем.")
            elif destination.exists():
                show_dialog(panel, "Заменить файл", destination.name,
                            accept="Заменить", on_accept=lambda: complete(destination), destructive=True)
            else:
                complete(destination)
        elif mode == "folder":
            complete(selected[0][0] if selected else current)
        elif len(selected) == 1 and selected[0][1]:
            browse(selected[0][0])
        elif not selected or any(folder for _, folder in selected):
            error.set("Выбери файлы в списке.")
        elif mode == "multiple":
            complete([path for path, _ in selected])
        else:
            complete(selected[0][0])

    listing_box.bind("<Double-1>", activation)
    listing_box.bind("<Return>", activation)
    browse(Path(initial) if Path(initial).is_dir() else home)
    panel.open(name_field if mode == "save" else listing_box)
