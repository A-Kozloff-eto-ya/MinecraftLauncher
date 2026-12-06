"""Saved looks and default textures sourced from the installed game."""
from __future__ import annotations

import logging
import re
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from PIL import Image

from appearance import AppearanceStore, open_texture, save_texture, skin_model
from launcher_core import LauncherError, read_json, write_json


GAME_LOOK = "game"
LIBRARY_ID = re.compile(r"[0-9a-f]{32}")
MODELS = {"default", "slim"}
STOCK = {
    "steve": ("Стив", "wide"), "alex": ("Алекс", "slim"), "ari": ("Ари", "wide"),
    "efe": ("Эфе", "slim"), "kai": ("Кай", "wide"), "makena": ("Макена", "slim"),
    "noor": ("Нур", "wide"), "sunny": ("Санни", "slim"), "zuri": ("Зури", "wide"),
}


def signature(path: Path):
    try:
        stat = path.stat()
        return path, stat.st_mtime_ns, stat.st_size
    except OSError:
        return None


@lru_cache(maxsize=4)
def game_textures(source):
    textures = {}
    with ZipFile(source[0]) as jar:
        for key, (_name, variant) in STOCK.items():
            candidates = [f"assets/minecraft/textures/entity/player/{variant}/{key}.png"]
            if key in {"steve", "alex"}:
                candidates.append(f"assets/minecraft/textures/entity/{key}.png")
            for path in candidates:
                try:
                    item = jar.getinfo(path)
                except KeyError:
                    continue
                if 0 < item.file_size <= 64 * 1024:
                    try:
                        payload = jar.read(item)
                        with Image.open(BytesIO(payload)) as img:
                            if img.format == "PNG" and img.size in {(64, 64), (64, 32)}:
                                img.load()
                                textures[key] = payload
                                break
                    except (OSError, BadZipFile, Image.DecompressionBombError):
                        continue
    return textures


class SkinLibrary:
    def __init__(self, appearance: AppearanceStore, versions: Path):
        self.appearance = appearance
        self.versions = versions
        self.directory = appearance.directory / "looks"
        self.index = self.directory / "library.json"

    def path(self, ident, kind):
        return self.directory / ident / f"{kind}.png"

    def state(self):
        state = read_json(self.index, None)
        if state is not None:
            return state
        # Copy the old appearance before writing the migration marker. The live files stay in place.
        state = {"active": GAME_LOOK, "saved": []}
        skin, cape = (self.appearance.texture(kind) for kind in ("skin", "cape"))
        if skin is not None or cape is not None:
            previous = self.appearance.read_settings()
            ident = uuid4().hex
            name = Path(str(previous.get("skin_name") or "Текущий образ")).stem
            model = previous.get("model", "default")
            state = {"active": ident, "saved": [{"id": ident, "name": name[:64],
                      "model": model if model in MODELS else "default"}]}
            for kind, image in (("skin", skin), ("cape", cape)):
                if image is not None:
                    save_texture(image, self.path(ident, kind))
            write_json(self.index, state)
        return state

    def stock_textures(self):
        try:
            candidates = (signature(p) for p in self.versions.glob("*/*.jar") if p.stem == p.parent.name)
            newest = sorted((key for key in candidates if key), key=lambda key: key[1], reverse=True)
        except OSError:
            return {}
        best = {}
        for source in newest[:12]:
            try:
                textures = game_textures(source)
            except (OSError, BadZipFile):
                continue
            if len(textures) > len(best):
                best = textures
            if len(best) == len(STOCK):
                break
        return best

    def entries(self, state, stock):
        saved = [{**entry, "cape": self.path(entry["id"], "cape").is_file()}
                 for entry in state["saved"] if LIBRARY_ID.fullmatch(entry["id"])]
        defaults = [{"id": GAME_LOOK, "name": "По умолчанию", "model": "default", "cape": False}]
        defaults.extend({"id": f"game-{key}", "name": name,
                         "model": "slim" if variant == "slim" else "default", "cape": False}
                        for key, (name, variant) in STOCK.items() if key in stock)
        return saved, defaults

    def assets(self, ident, state, stock):
        if ident == GAME_LOOK:
            return None, None
        if isinstance(ident, str) and ident.startswith("game-") and ident[5:] in stock:
            return stock[ident[5:]], None
        self.saved_entry(ident, state)
        return tuple(signature(self.path(ident, kind)) for kind in ("skin", "cape"))

    @staticmethod
    def saved_entry(ident, state):
        if isinstance(ident, str) and LIBRARY_ID.fullmatch(ident):
            for entry in state["saved"]:
                if entry["id"] == ident:
                    return entry
        raise LauncherError("Этот скин не найден в коллекции.")

    def add(self, source):
        image = open_texture(source, "skin")
        return self.save_new(source.stem.strip()[:64] or "Новый скин", skin_model(image), image)

    def save_new(self, name, model, image):
        state = self.state()
        ident = uuid4().hex
        if image is not None:
            save_texture(image, self.path(ident, "skin"))
        state["saved"].append({"id": ident, "name": name, "model": model})
        write_json(self.index, state)
        return ident

    def save_default(self, look):
        state, stock = self.state(), self.stock_textures()
        _, defaults = self.entries(state, stock)
        default = next((entry for entry in defaults if entry["id"] == look), None)
        if default is None:
            raise LauncherError("Этот стандартный скин больше не доступен.")
        skin, _ = self.assets(look, state, stock)
        image = None
        if isinstance(skin, bytes):
            with Image.open(BytesIO(skin)) as img:
                image = img.convert("RGBA")
        name = "Мой образ" if look == GAME_LOOK else default["name"]
        return self.save_new(name, default["model"], image)

    def edit(self, ident, name, model):
        name = name.strip()
        if not name or len(name) > 64 or model not in MODELS:
            raise LauncherError("Укажи название до 64 символов и выбери модель рук.")
        state = self.state()
        self.saved_entry(ident, state).update(name=name, model=model)
        write_json(self.index, state)

    def set_cape(self, ident, source):
        self.saved_entry(ident, self.state())
        target = self.path(ident, "cape")
        if source is not None:
            save_texture(open_texture(source, "cape"), target)
        else:
            target.unlink(missing_ok=True)

    def delete(self, ident):
        state = self.state()
        entry = self.saved_entry(ident, state)
        if ident == state["active"]:
            raise LauncherError("Сначала примени другой скин.")
        state["saved"].remove(entry)
        write_json(self.index, state)
        try:
            for kind in ("skin", "cape"):
                self.path(ident, kind).unlink(missing_ok=True)
            folder = self.directory / ident
            if folder.exists():
                folder.rmdir()
        except OSError:
            logging.exception("Could not clean up removed skin files")

    def equip(self, ident):
        state, stock = self.state(), self.stock_textures()
        saved, defaults = self.entries(state, stock)
        entry = next((look for look in saved + defaults if look["id"] == ident), None)
        if entry is None:
            raise LauncherError("Этот скин больше не доступен.")
        skin, cape = self.assets(ident, state, stock)
        assets = {}
        for kind, source in (("skin", skin), ("cape", cape)):
            if isinstance(source, bytes):
                with Image.open(BytesIO(source)) as img:
                    assets[kind] = img.convert("RGBA")
            elif source:
                assets[kind] = open_texture(source[0], kind)
        # Preserve the same live texture files consumed by the launcher and skin service.
        settings = self.appearance.read_settings()
        settings["model"] = entry["model"]
        for kind in ("skin", "cape"):
            target = self.appearance.texture_path(kind)
            if kind in assets:
                save_texture(assets[kind], target)
                settings[f"{kind}_name"] = f"{entry['name']}.png" if kind == "skin" else "cape.png"
                settings.pop(f"{kind}_cleared", None)
            else:
                if target.is_file() or settings.get(f"{kind}_name"):
                    settings[f"{kind}_cleared"] = True
                target.unlink(missing_ok=True)
                settings.pop(f"{kind}_name", None)
        write_json(self.appearance.settings, settings)
        state["active"] = ident
        write_json(self.index, state)
