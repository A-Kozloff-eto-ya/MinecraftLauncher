"""Per-profile art, local screenshots and optional Modrinth gallery images."""
import base64
import hashlib
import logging
import os
import re
import secrets
import shutil
import tempfile
import threading
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

import requests
from PIL import Image, ImageOps

from desktop_files import FORMATS, open_file
from launcher_core import LauncherError, USER_AGENT, read_json, safe_filename, write_json
from world_backups import plain

MAX_BYTES = 24 * 1024**2
SIZES = {"banner": (1600, 600), "card": (480, 240), "icon": (96, 96)}
MODES = {"auto", "builtin", "custom", "gallery", "latest", "random", "slides"}
SESSION = secrets.token_bytes(16)
IMAGE_LIMIT = threading.BoundedSemaphore(2)


def options(data):
    if not isinstance(data, dict) or data.get("mode", "auto") not in MODES:
        raise LauncherError("Выбери источник обложки.")
    result = {"mode": data.get("mode", "auto")}
    for key, default, low, high in [
        ("theme", 0, 0, 24), ("x", 50, 0, 100), ("y", 50, 0, 100),
        ("zoom", 100, 100, 220), ("shade", 0, 0, 80),
    ]:
        n = data.get(key, default)
        if type(n) is not int or not low <= n <= high:
            raise LauncherError("Проверь параметры обложки.")
        result[key] = n
    color = data.get("accent", "#70e8a1")
    if not isinstance(color, str) or not re.fullmatch(r"#[a-fA-F0-9]{6}", color):
        raise LauncherError("Выбери цвет акцента.")
    result["accent"] = color
    favorites = data.get("favorites", [])
    if not isinstance(favorites, list) or len(favorites) > 24:
        raise LauncherError("Можно выбрать до 24 скриншотов.")
    for name in favorites:
        shot_name(name)
    result["favorites"] = list(dict.fromkeys(favorites))
    return result


def shot_name(name):
    if not isinstance(name, str) or len(name) > 255 or Path(name).suffix.lower() not in FORMATS["cover"]:
        raise LauncherError("Выбери изображение из папки screenshots.")
    return safe_filename(name)


def load_image(source):
    try:
        if isinstance(source, Path):
            if plain(source).stat().st_size > MAX_BYTES:
                raise LauncherError("Изображение больше 24 МБ.")
        with Image.open(source, formats=("PNG", "JPEG", "WEBP")) as img:
            if img.width * img.height > 36_000_000 or max(img.size) > 16384:
                raise LauncherError("Слишком большое разрешение изображения.")
            img.thumbnail((2560, 2560), Image.Resampling.LANCZOS)
            return ImageOps.exif_transpose(img).convert("RGBA")
    except (OSError, ValueError, Image.DecompressionBombError, SyntaxError) as error:
        raise LauncherError("Не удалось открыть изображение. Выбери PNG, JPG или WebP.") from error


def encode(image):
    stream = BytesIO()
    image.save(stream, format="WEBP", quality=89, method=3)
    return stream.getvalue()


def as_uri(data):
    return "data:image/webp;base64," + base64.b64encode(data).decode("ascii")


def store(path, data):
    path.parent.mkdir(exist_ok=True)
    file, raw = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(file, "wb") as stream:
            stream.write(data)
        Path(raw).replace(plain(path))
    finally:
        Path(raw).unlink(missing_ok=True)


class Covers:
    def __init__(self, profile):
        self.profile = profile
        self.root = plain(plain(profile.directory) / ".launcher-covers")
        self.config = plain(self.root / "style.json")
        self.data = options({})
        self.assets = {}
        if self.config.is_file() and self.config.stat().st_size <= 65536:
            try:
                raw = read_json(self.config, {})
                self.data = options(raw)
                for key in ("gallery", "custom", "icon"):
                    if re.fullmatch("[a-f0-9]{64}", str(raw.get(key, ""))):
                        self.assets[key] = raw[key]
            except (LauncherError, ValueError, TypeError, OSError):
                logging.warning("Invalid cover settings for %s", profile.id)

    def put(self, kind, image):
        if kind == "icon":
            image = ImageOps.fit(image, SIZES["icon"], Image.Resampling.LANCZOS)
        payload = encode(image)
        key = hashlib.sha256(payload).hexdigest()
        store(self.root / (key + ".webp"), payload)
        self.assets[kind] = key

    def commit(self):
        write_json(self.config, self.data | self.assets)
        for file in self.root.glob("*.webp"):
            cached = re.fullmatch(r"(card|banner)-[0-9]{1,2}-[a-f0-9]{64}", file.stem)
            inactive = re.fullmatch("[a-f0-9]{64}", file.stem) and file.stem not in self.assets.values()
            if cached or inactive:
                try:
                    file.unlink(missing_ok=True)
                except OSError:
                    logging.warning("Could not remove unused cover")

    def copy_to(self, destination):
        if not self.config.is_file():
            return
        other = Covers(destination)
        other.data = self.data.copy()
        for kind in self.assets:
            source = self.asset(kind)
            if source.is_file() and source.stat().st_size <= MAX_BYTES:
                other.root.mkdir(exist_ok=True)
                shutil.copyfile(source, other.root / source.name)
                other.assets[kind] = self.assets[kind]
        # Local screenshots are private to the original instance.
        if self.data["mode"] in ("slides", "latest", "random"):
            other.data["mode"] = "auto"
        other.data["favorites"] = []
        other.commit()

    def asset(self, key):
        if key not in self.assets:
            return None
        return plain(self.root / (self.assets[key] + ".webp"))

    def summary(self):
        icon = self.asset("icon")
        return dict(self.data, gallery=bool(self.asset("gallery")), custom=bool(self.asset("custom")),
                    icon=as_uri(icon.read_bytes()) if icon and icon.is_file() and icon.stat().st_size < 65536 else None)

    def screenshots(self):
        folder = plain(self.profile.directory / "screenshots")
        if not folder.is_dir():
            return []
        rows = []
        for p in folder.iterdir():
            if p.suffix.lower() not in FORMATS["cover"]:
                continue
            try:
                if plain(p).is_file():
                    rows.append((p.stat().st_mtime_ns, shot_name(p.name)))
            except (OSError, LauncherError):
                continue
        return [name for _, name in sorted(rows, reverse=True)]

    def shot(self, name):
        return plain(plain(self.profile.directory / "screenshots") / shot_name(name))

    def resolve(self, mode, slide=0, favorites=None):
        if mode in ("custom", "gallery"):
            return self.asset(mode)
        if mode == "slides":
            names = favorites if favorites is not None else self.data["favorites"]
            shots = [self.shot(name) for name in names]
            available = [p for p in shots if p.is_file()]
            return available[slide % len(available)] if available else None
        if mode in ("latest", "random"):
            names = self.screenshots()
            if names:
                if mode == "random":
                    return self.shot(min(names, key=lambda x: hashlib.sha256(SESSION + x.encode()).digest()))
                return self.shot(names[0])
        return None

    def render(self, size, slide):
        path = self.resolve(self.data["mode"], slide)
        if not path or not path.is_file():
            return None
        info = path.stat()
        key = repr((path.name, info.st_size, info.st_mtime_ns, info.st_ino, size, self.data["x"],
                    self.data["y"], self.data["zoom"]))
        prefix = size + "-" + str(slide % 24 if self.data["mode"] == "slides" else 0) + "-"
        cache = plain(self.root / (prefix + hashlib.sha256(key.encode()).hexdigest() + ".webp"))
        if cache.is_file() and cache.stat().st_size <= 3_000_000:
            return as_uri(cache.read_bytes())
        image = load_image(path)
        w, h = SIZES[size]
        scale = max(w / image.width, h / image.height) * self.data["zoom"] / 100
        span_x, span_y = w / scale, h / scale
        x = max(0, image.width - span_x) * self.data["x"] / 100
        y = max(0, image.height - span_y) * self.data["y"] / 100
        image = image.resize((w, h), Image.Resampling.LANCZOS,
                             (x, y, min(image.width, x + span_x), min(image.height, y + span_y)))
        payload = encode(image)
        store(cache, payload)
        for old in self.root.glob(prefix + "*.webp"):
            if old != cache and re.fullmatch(prefix + "[a-f0-9]{64}", old.stem):
                old.unlink(missing_ok=True)
        return as_uri(payload)


def cover_summary(profile):
    try:
        return Covers(profile).summary()
    except (LauncherError, OSError):
        return options({})


def gallery_cover(profile, project):
    """Optional decoration never determines whether an imported pack is usable."""
    try:
        entries = [item for item in (project.get("gallery") or []) if isinstance(item, dict)]
        for item in sorted(entries, key=lambda x: not x.get("featured")):
            url = item.get("url")
            if not isinstance(url, str):
                continue
            parsed = urlsplit(url)
            if parsed.scheme != "https" or parsed.netloc != "cdn.modrinth.com" or not parsed.path.startswith("/data/"):
                continue
            with requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=(3, 5),
                              allow_redirects=False, stream=True) as response:
                if response.status_code != 200:
                    return
                buffer = BytesIO()
                for chunk in response.iter_content(65536):
                    if buffer.tell() + len(chunk) > MAX_BYTES:
                        return
                    buffer.write(chunk)
            with IMAGE_LIMIT:
                art = Covers(profile)
                art.put("gallery", load_image(buffer))
                art.data["mode"] = "gallery"
                art.commit()
            return
    except Exception:
        logging.warning("Unavailable project artwork for %s", profile.id, exc_info=True)


class CoverCommands:
    def _cmd_cover_image(self, identifier, size, slide=0):
        if size not in ("card", "banner") or type(slide) is not int or not 0 <= slide < 24:
            raise LauncherError("Недопустимый формат обложки.")
        with IMAGE_LIMIT:
            try:
                return Covers(self._profile(identifier)).render(size, slide)
            except (OSError, LauncherError, ValueError):
                return None

    def _cmd_cover_shots(self, identifier):
        return Covers(self._profile(identifier)).screenshots()

    def _cmd_cover_preview(self, identifier, mode=None, path=None, shot=None, icon=False):
        with IMAGE_LIMIT:
            cover = Covers(self._profile(identifier))
            source = (open_file("cover", path) if path else cover.shot(shot) if shot
                      else cover.resolve(mode))
            if not source or not source.is_file():
                raise LauncherError("Нет доступных изображений. Выбери другой источник.")
            image = load_image(source)
            if icon:
                image = ImageOps.fit(image, SIZES["icon"])
            else:
                image.thumbnail((960, 720))
            return as_uri(encode(image))

    def _cmd_cover_save(self, identifier, style, path=None, shot=None, icon=None):
        def save():
            art = Covers(self._profile(identifier))
            data = options(style)
            mode = data["mode"]
            if mode == "custom" and (path or shot):
                art.put("custom", load_image(open_file("cover", path) if path else art.shot(shot)))
            if mode == "slides" and len(data["favorites"]) < 2:
                raise LauncherError("Выбери хотя бы два скриншота для слайд-шоу.")
            if mode not in ("auto", "builtin"):
                source = art.resolve(mode, favorites=data["favorites"])
                if not source or not source.is_file():
                    raise LauncherError("Нет доступных изображений для этой обложки.")
            if mode == "auto":
                art.assets.pop("custom", None)
            if icon == "":
                art.assets.pop("icon", None)
            elif icon:
                art.put("icon", load_image(open_file("cover", icon)))
            art.data = data
            art.commit()
        return self._job("Сохраняю оформление…", save)
