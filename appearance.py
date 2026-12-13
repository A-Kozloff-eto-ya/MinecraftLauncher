from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import tempfile
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen

from PIL import Image, ImageOps

from launcher_core import TLS_CONTEXT, USER_AGENT, LauncherError, Profile, read_json, write_json


SKIN_LOADER_PROJECT = "idMHQ4n2"
LOCAL_SOURCE_NAME = "LauncherAppearance"
SHARED_SOURCE_NAME = "LauncherSharedSkins"
TEXTURE_KINDS = {"skin": "skins", "cape": "capes"}
NICKNAME_PATTERN = re.compile(r"[A-Za-z0-9_]{3,16}")
MAX_PUBLISHED_PNG_BYTES = 1_500_000
ARM_REGIONS = ((40, 16), (32, 48), (40, 32), (48, 48))
CLASSIC_ONLY = ((54, 20, 2, 12), (50, 16, 2, 4), (46, 52, 2, 12), (42, 48, 2, 4))


def texture_uv(origin, size):
    u, v = origin
    width, height, depth = size
    return {
        "right": (u, v + depth, depth, height),
        "front": (u + depth, v + depth, width, height),
        "left": (u + depth + width, v + depth, depth, height),
        "back": (u + depth * 2 + width, v + depth, width, height),
        "top": (u + depth, v, width, depth),
        "bottom": (u + depth + width, v, width, depth),
    }


def scaled_box(rectangle, scale):
    x, y, width, height = rectangle
    return x * scale, y * scale, (x + width) * scale, (y + height) * scale


def skin_model(image: Image.Image) -> str:
    if image.width != image.height:
        return "default"
    alpha = image.getchannel("A")
    scale = image.width // 64

    def painted(rectangle):
        return alpha.crop(scaled_box(rectangle, scale)).getextrema()[1] >= 8

    if any(painted(rect) for rect in CLASSIC_ONLY):
        return "default"
    if any(painted((x - width, y, width, height)) for x, y, width, height in CLASSIC_ONLY):
        return "slim"
    return "default"


def adapt_skin_arms(image: Image.Image, model: str) -> Image.Image:
    native = skin_model(image)
    if image.width != image.height or native == model:
        return image
    source_width = 3 if native == "slim" else 4
    target_width = 3 if model == "slim" else 4
    scale = image.width // 64
    converted = image.copy()
    for x, y in ARM_REGIONS:
        converted.paste((0, 0, 0, 0), scaled_box((x, y, 16, 16), scale))
        source = texture_uv((x, y), (source_width, 12, 4))
        target = texture_uv((x, y), (target_width, 12, 4))
        for side, rectangle in target.items():
            face = image.crop(scaled_box(source[side], scale))
            u, v, width, height = rectangle
            pixels = (width * scale, height * scale)
            if face.size != pixels:
                face = face.resize(pixels, Image.Resampling.NEAREST)
            converted.paste(face, (u * scale, v * scale))
    return converted


def complete_cape_faces(image: Image.Image) -> Image.Image:
    scale = image.width // 64
    first_box = scaled_box((1, 1, 10, 16), scale)
    second_box = scaled_box((12, 1, 10, 16), scale)
    first = image.crop(first_box)
    second = image.crop(second_box)
    first_visible = bool(first.getchannel("A").getbbox())
    second_visible = bool(second.getchannel("A").getbbox())
    if first_visible == second_visible:
        return image
    completed = image.copy()
    completed.paste(first if first_visible else second, (second_box if first_visible else first_box)[:2])
    return completed


def open_texture(path: Path, kind: str) -> Image.Image:
    try:
        with Image.open(path) as image:
            if image.format != "PNG" or image.is_animated:
                raise LauncherError("Выбери обычный PNG-файл.")
            width, height = image.size
            if width > 4096 or height > 4096:
                raise LauncherError("Изображение слишком большое. Максимальный размер 4096 × 4096.")
            if kind == "skin" and (width % 64 or width > 1024 or height not in (width, width // 2)):
                raise LauncherError("Скин должен быть 64×64 или 64×32, либо кратного размера (до 1024 пикселей).")
            rgba = image.convert("RGBA")
    except (OSError, Image.DecompressionBombError) as exc:
        raise LauncherError(f"Не удалось прочитать PNG {path.name}.") from exc
    return normalize_cape(rgba) if kind == "cape" else rgba


def normalize_cape(image: Image.Image) -> Image.Image:
    width, height = image.size
    if width % 64 == 0 and height * 2 == width:
        normalized = image if width <= 1024 else image.resize((1024, 512), Image.Resampling.LANCZOS)
        return complete_cape_faces(normalized)
    if width % 22 == 0 and height == 17 * (width // 22):
        scale = min(16, width // 22)
        if width != 22 * scale:
            image = image.resize((22 * scale, 17 * scale), Image.Resampling.LANCZOS)
        cape = Image.new("RGBA", (64 * scale, 32 * scale))
        cape.paste(image, (0, 0))
        return complete_cape_faces(cape)
    # Put an ordinary PNG on both visible panels of a 64×32 cape layout at 4× scale.
    panel = ImageOps.fit(image, (40, 64), Image.Resampling.LANCZOS)
    cape = Image.new("RGBA", (256, 128))
    cape.paste(panel, (4, 4))
    cape.paste(panel, (48, 4))
    return cape


def save_texture(image: Image.Image, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, filename = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
    temp = Path(filename)
    try:
        with os.fdopen(fd, "wb") as stream:
            image.save(stream, format="PNG")
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


class AppearanceStore:
    def __init__(self, data_dir: Path, service_config: Path | None = None):
        self.directory = data_dir / "appearance"
        self.settings = self.directory / "settings.json"
        self.shared_source = self.read_shared_source(service_config) if service_config else None

    @staticmethod
    def read_shared_source(path: Path) -> dict | None:
        try:
            config = read_json(path, {})
            root = config.get("root", "") if isinstance(config, dict) else None
            if root == "":
                return None
            if not isinstance(root, str) or "\\" in root or re.search(r"\s", root):
                raise ValueError("root must be an HTTPS URL")
            url = urlsplit(root)
            if (url.scheme != "https" or not url.hostname or url.username is not None
                    or url.query or url.fragment):
                raise ValueError("root must be an HTTPS URL without credentials, query or fragment")
            if url.port is not None and not 1 <= url.port <= 65535:
                raise ValueError("root must specify a valid port")
            return {"name": SHARED_SOURCE_NAME, "type": "CustomSkinAPI",
                    "root": urlunsplit(url._replace(path=url.path.rstrip("/") + "/"))}
        except (OSError, ValueError):
            logging.exception("Could not read the bundled skin service configuration")
            return None

    def read_settings(self):
        try:
            state = read_json(self.settings, {})
            return state if isinstance(state, dict) else {}
        except (OSError, ValueError):
            return {}

    def texture_path(self, kind):
        return self.directory / f"{kind}.png"

    def texture(self, kind):
        path = self.texture_path(kind)
        return open_texture(path, kind) if path.is_file() else None

    def set_texture(self, kind, source):
        image = open_texture(source, kind)
        save_texture(image, self.texture_path(kind))
        settings = self.read_settings()
        settings[f"{kind}_name"] = source.name
        settings.pop(f"{kind}_cleared", None)
        if kind == "skin":
            settings["model"] = skin_model(image)
        write_json(self.settings, settings)
        return image

    def clear_texture(self, kind):
        self.texture_path(kind).unlink(missing_ok=True)
        settings = self.read_settings()
        settings.pop(f"{kind}_name", None)
        settings[f"{kind}_cleared"] = True
        write_json(self.settings, settings)

    def set_model(self, model):
        settings = self.read_settings()
        settings["model"] = model
        write_json(self.settings, settings)

    def consent_key(self, nickname):
        return (self.shared_source or {}).get("root", "") + "|" + nickname.casefold()

    def publish(self, nickname: str, status, *, force=False, timeout=30) -> None:
        if not self.shared_source:
            raise LauncherError("Сервис скинов ещё не подключён.")
        if not NICKNAME_PATTERN.fullmatch(nickname):
            raise LauncherError("Укажи в общих настройках ник из 3–16 латинских букв, цифр или знаков подчёркивания.")

        settings = self.read_settings()
        model = "slim" if settings.get("model") == "slim" else "default"
        root = self.shared_source["root"]
        keys_path = self.directory / "publish-keys.json"
        keys = read_json(keys_path, {})
        key_id = self.consent_key(nickname)
        states_path = self.directory / "published-textures.json"
        states = read_json(states_path, {})
        previous = states.get(key_id, {}) if key_id in keys else {}
        confirmed = previous.copy()
        payload = {"model": model}
        for kind in TEXTURE_KINDS:
            image = self.texture(kind)
            if image is None:
                # The absence of a local file on a fresh install must preserve the shared texture.
                was_published = previous.get(kind) is not None
                removed_after_manual_publish = kind not in previous and key_id in keys and settings.get(f"{kind}_cleared")
                if was_published or removed_after_manual_publish:
                    payload[kind] = None
                    confirmed[kind] = None
                continue
            if kind == "skin":
                image = adapt_skin_arms(image, model)
            encoded = BytesIO()
            image.save(encoded, format="PNG")
            png = encoded.getvalue()
            signature = hashlib.sha256(png).hexdigest()
            if kind == "skin":
                signature = f"{model if image.width == image.height else 'default'}:{signature}"
            if not force and previous.get(kind) == signature:
                continue
            if encoded.tell() > MAX_PUBLISHED_PNG_BYTES:
                label = "Скин" if kind == "skin" else "Плащ"
                raise LauncherError(f"{label} весит больше 1,5 МБ. Уменьши размер PNG и повтори публикацию.")
            payload[kind] = base64.b64encode(png).decode("ascii")
            confirmed[kind] = signature
        if len(payload) == 1:
            return

        if key_id not in keys:
            keys[key_id] = secrets.token_urlsafe(32)
            write_json(keys_path, keys)
        request = Request(f"{root}publish/{nickname}", method="PUT",
                          data=json.dumps(payload, separators=(",", ":")).encode("utf-8"), headers={
                              "Authorization": f"Bearer {keys[key_id]}",
                              "Content-Type": "application/json",
                              "User-Agent": USER_AGENT,
                          })
        status("Синхронизация скина и плаща…")
        try:
            with urlopen(request, timeout=timeout, context=TLS_CONTEXT):
                pass
        except HTTPError as exc:
            if exc.code == 403:
                raise LauncherError("Этот ник уже публиковал текстуры с другой копии лаунчера.") from exc
            if exc.code == 409:
                raise LauncherError("Текстуры уже меняются. Повтори публикацию через несколько секунд.") from exc
            if exc.code == 413:
                raise LauncherError("Сервис принимает PNG размером до 1,5 МБ на файл.") from exc
            raise LauncherError(f"Сервис скинов вернул ошибку HTTP {exc.code}.") from exc
        except (URLError, TimeoutError) as exc:
            raise LauncherError("Не удалось связаться с сервисом скинов.") from exc
        states[key_id] = confirmed
        write_json(states_path, states)

    @staticmethod
    def profile_state_path(profile):
        return profile.directory / ".launcher-appearance.json"

    def enabled(self, profile):
        return bool(profile and read_json(self.profile_state_path(profile), {}).get("enabled"))

    def set_enabled(self, profile, enabled):
        path = self.profile_state_path(profile)
        state = read_json(path, {})
        state["enabled"] = enabled
        write_json(path, state)

    @staticmethod
    def has_skin_loader(profile):
        return any(path.is_file() and path.name.casefold().startswith("customskinloader")
                   for path in profile.mods_dir.glob("*.jar"))

    def ensure_skin_loader(self, profile, api, status, *, enable_disabled=False):
        if not self.has_skin_loader(profile):
            entry = api.installed(profile).get(SKIN_LOADER_PROJECT)
            if entry:
                if not enable_disabled:
                    raise LauncherError("CustomSkinLoader отключён в этой сборке.")
                path = api.file_path(profile, entry["filename"])
                changes, plan = api.plan_toggle(profile, path.name)
                api.toggle(profile, changes, plan, status)
                return
            api.install(profile, {"project_id": SKIN_LOADER_PROJECT, "title": "CustomSkinLoader"}, status)

    def sync_game(self, profile: Profile, nickname: str, *, include_shared=True) -> None:
        if profile.loader == "vanilla" or not NICKNAME_PATTERN.fullmatch(nickname):
            return
        state_path = self.profile_state_path(profile)
        state = read_json(state_path, None)
        data_dir = profile.directory / "CustomSkinLoader"
        skin_loader_installed = self.has_skin_loader(profile)
        shared = self.shared_source if include_shared and skin_loader_installed else None
        if state is None:
            if shared or data_dir.is_dir():
                self.update_skin_loader(data_dir, None, shared)
            return
        settings = self.read_settings()
        use_local = bool(state.get("enabled") and skin_loader_installed)
        entry = {
            "name": LOCAL_SOURCE_NAME, "type": "Legacy", "checkPNG": False,
            "model": "slim" if settings.get("model") == "slim" else "default",
        }
        old_nickname = state.get("nickname", "")
        for kind, folder in TEXTURE_KINDS.items():
            local = data_dir / LOCAL_SOURCE_NAME / folder
            if old_nickname != nickname and NICKNAME_PATTERN.fullmatch(old_nickname):
                (local / f"{old_nickname}.png").unlink(missing_ok=True)
            target = local / f"{nickname}.png"
            image = self.texture(kind) if use_local else None
            if image is None:
                target.unlink(missing_ok=True)
            else:
                if kind == "skin":
                    if image.width != image.height:
                        entry["model"] = "default"
                    image = adapt_skin_arms(image, entry["model"])
                save_texture(image, target)
                entry[kind] = f"{LOCAL_SOURCE_NAME}/{folder}/{{USERNAME}}.png"

        active = use_local and any(kind in entry for kind in TEXTURE_KINDS)
        self.update_skin_loader(data_dir, entry if active else None, shared)
        state["nickname"] = nickname
        write_json(state_path, state)

    @staticmethod
    def update_skin_loader(data_dir, entry, shared):
        config_path = data_dir / "CustomSkinLoader.json"
        managed_entries = {SHARED_SOURCE_NAME: shared, LOCAL_SOURCE_NAME: entry}
        try:
            config = read_json(config_path, None)
        except (OSError, ValueError):
            config = None
        active_entries = [row for row in managed_entries.values() if row is not None]
        if shared is not None:
            AppearanceStore._restrict_skin_loader_sources(config_path, config, active_entries)
            return

        has_config = isinstance(config, dict) and isinstance(config.get("loadlist"), list)
        if has_config:
            original = config["loadlist"]
            remaining = [row for row in original if not isinstance(row, dict)
                         or row.get("name") not in managed_entries]
            new_list = active_entries + remaining
            if new_list != original:
                config["loadlist"] = new_list
                write_json(config_path, config)
        for name, row in managed_entries.items():
            path = data_dir / "ExtraList" / f"{name}.json"
            if not has_config and row is not None:
                write_json(path, row)
            else:
                path.unlink(missing_ok=True)

    @staticmethod
    def _restrict_skin_loader_sources(config_path, config, active_entries):
        data_dir = config_path.parent
        config = config if isinstance(config, dict) else {}
        original = config.get("loadlist")
        has_other_sources = not isinstance(original, list) or any(
            not isinstance(row, dict) or row.get("name") not in (SHARED_SOURCE_NAME, LOCAL_SOURCE_NAME)
            for row in original
        )
        # CustomSkinLoader imports both file types into loadlist on startup.
        extra_files = [path for path in (data_dir / "ExtraList").glob("*")
                       if path.suffix.lower() in {".json", ".txt"} and path.is_file()]
        if extra_files or (has_other_sources and config_path.is_file()):
            backup = Path(tempfile.mkdtemp(prefix="LauncherDisabledSources-", dir=data_dir))
            if config_path.is_file():
                shutil.copy2(config_path, backup / config_path.name)
            if extra_files:
                extra_backup = backup / "ExtraList"
                extra_backup.mkdir()
                for path in extra_files:
                    path.rename(extra_backup / path.name)

        if original != active_entries:
            config["loadlist"] = active_entries
            write_json(config_path, config)
