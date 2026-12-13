"""Texture preparation and appearance commands."""
import logging
import math
from functools import lru_cache
from http.client import HTTPException
from io import BytesIO

from minecraft_launcher_lib.exceptions import ExternalProgramError, InvalidChecksum
from PIL import Image

from appearance import adapt_skin_arms, open_texture
from avatar_preview import avatar_surfaces, project_avatar, sample_skin
from desktop_files import open_file
from launcher_core import LauncherError
from mod_cache import image_data
from skin_library import GAME_LOOK

SKIN_ERRORS = (LauncherError, OSError, ValueError, HTTPException, ExternalProgramError, InvalidChecksum)


def texture_key(path):
    try:
        info = path.stat()
        return path, info.st_mtime_ns, info.st_size
    except FileNotFoundError:
        return None


@lru_cache(maxsize=4)
def preview_texture(kind, signature):
    if isinstance(signature, bytes):
        with Image.open(BytesIO(signature)) as file:
            image = file.convert("RGBA")
    else:
        image = open_texture(signature[0], kind) if signature else None
    if image is not None and image.width > 256:
        image = image.resize((256, image.height * 256 // image.width), Image.Resampling.NEAREST)
    return image


@lru_cache(maxsize=6)
def preview_surfaces(skin, cape, slim, arms):
    return avatar_surfaces(preview_texture("skin", skin), preview_texture("cape", cape), slim, arms)


@lru_cache(maxsize=384)
def skin_thumbnail(skin, slim):
    preview = project_avatar(preview_surfaces(skin, None, slim, False), 176, 200, -.32, .12, 1.04)
    preview = preview.crop((25, 8, 151, 131))
    buffer = BytesIO()
    preview.save(buffer, "PNG", compress_level=1)
    return image_data(buffer.getvalue())


@lru_cache(maxsize=24)
def avatar_textures(skin, cape, slim):
    skin_image = preview_texture("skin", skin)
    if skin_image is None:
        skin_image = sample_skin(3 if slim else 4)
    legacy = skin_image.width != skin_image.height
    slim = slim and not legacy
    skin_image = adapt_skin_arms(skin_image, "slim" if slim else "default")

    def encode(image):
        if image is None:
            return None
        buffer = BytesIO()
        image.save(buffer, "PNG", compress_level=1)
        return image_data(buffer.getvalue())

    return {"skin": encode(skin_image), "cape": encode(preview_texture("cape", cape)),
            "legacy": legacy, "slim": slim}


@lru_cache(maxsize=3)
def head_icon(signature):
    skin = preview_texture("skin", signature)
    if skin is None:
        return None
    scale = skin.width // 64
    face = skin.crop((8 * scale, 8 * scale, 16 * scale, 16 * scale)).convert("RGBA")
    hat = skin.crop((40 * scale, 8 * scale, 48 * scale, 16 * scale)).convert("RGBA")
    face.alpha_composite(hat)
    output = BytesIO()
    face.save(output, "PNG")
    return image_data(output.getvalue())


class AppearanceCommands:
    def _profile_face(self):
        try:
            return head_icon(texture_key(self.appearance.texture_path("skin")))
        except SKIN_ERRORS:
            return None

    def _skin_consent_key(self):
        return self.appearance.consent_key(self.settings["nickname"])

    def _needs_skin_consent(self):
        return bool(self.appearance.shared_source and self.settings.get("skin_consent") != self._skin_consent_key())

    def _cmd_appearance(self, identifier=None):
        data = self.appearance.read_settings()
        state, stock = self.looks.state(), self.looks.stock_textures()
        saved, defaults = self.looks.entries(state, stock)
        custom = {item["id"] for item in saved}
        previews, available = {}, []
        for entry in saved + defaults:
            ident, slim = entry["id"], entry["model"] == "slim"
            skin, cape = self.looks.assets(ident, state, stock)
            try:
                thumb = skin_thumbnail(skin, slim)
            except SKIN_ERRORS:
                logging.exception("Could not render saved skin thumbnail")
                skin, thumb = None, skin_thumbnail(None, slim)
            previews[ident] = skin, cape, slim
            available.append(entry | {"thumbnail": thumb, "custom": ident in custom})
        self.look_previews = previews
        return data | {"shared": bool(self.appearance.shared_source), "looks": available,
                       "needsConsent": self._needs_skin_consent(),
                       "sync": None if self._needs_skin_consent() else self.settings.get("skin_sync"),
                       "skin": self.appearance.texture_path("skin").is_file(),
                       "cape": self.appearance.texture_path("cape").is_file(),
                       "active": state["active"] if state["active"] in previews else GAME_LOOK,
                       "enabled": self.appearance.enabled(self._profile(identifier)) if identifier else False}

    def _cmd_avatar(self, yaw=-0.42, pitch=0.16, zoom=1, arms=False, model=None, moving=False, look=None):
        def bound(value, low, high, fallback):
            value = float(value)
            return max(low, min(high, value)) if math.isfinite(value) else fallback
        if look in self.look_previews:
            skin, cape, slim = self.look_previews[look]
            if model in {"default", "slim"}:
                slim = model == "slim"
        else:
            skin, cape, slim = (texture_key(self.appearance.texture_path("skin")),
                                texture_key(self.appearance.texture_path("cape")), model == "slim")
        surfaces = preview_surfaces(skin, cape, slim, bool(arms))
        width, height = (208, 240) if moving else (360, 414)
        preview = project_avatar(surfaces, width, height, bound(yaw, -60, 60, -.42), bound(pitch, -.65, .65, .16),
                                 bound(zoom, .65, 1.65, 1))
        buffer = BytesIO()
        preview.save(buffer, "PNG", compress_level=1)
        return image_data(buffer.getvalue())

    def _cmd_avatar_textures(self, look, model=None):
        if look not in self.look_previews:
            raise LauncherError("Этот скин больше не доступен для предпросмотра.")
        skin, cape, slim = self.look_previews[look]
        if model in {"default", "slim"}:
            slim = model == "slim"
        return avatar_textures(skin, cape, slim)

    def _cmd_texture(self, kind, remove=False, path=None):
        if kind not in {"skin", "cape"}:
            raise LauncherError("Неизвестный тип текстуры.")
        if remove:
            return self._job("Сохраняю внешность…", lambda: self.appearance.clear_texture(kind))
        source = open_file("texture", path)
        self._job("Сохраняю внешность…", lambda: self.appearance.set_texture(kind, source))

    def _cmd_skin_add(self, path):
        source = open_file("texture", path)
        return self._job("Добавляю скин…", lambda: self.looks.add(source))

    def _cmd_skin_copy_default(self, look):
        return self._job("Добавляю образ…", lambda: self.looks.save_default(look))

    def _cmd_skin_edit(self, look, name, model):
        return self._job("Сохраняю образ…", lambda: self.looks.edit(look, name, model))

    def _cmd_skin_cape(self, look, path=None):
        source = open_file("texture", path) if path is not None else None
        return self._job("Сохраняю плащ…", lambda: self.looks.set_cape(look, source))

    def _cmd_skin_delete(self, look):
        return self._job("Удаляю скин…", lambda: self.looks.delete(look))

    def _cmd_skin_equip(self, look, identifier=None, enabled=False, publish=False):
        def apply():
            profile = self._profile(identifier) if identifier else None
            if self._needs_skin_consent() and not publish:
                raise LauncherError("Подтверди публикацию скина и плаща в общей галерее.")
            self.looks.equip(look)
            if self.appearance.shared_source:
                self.settings["skin_consent"] = self._skin_consent_key()
                self.settings["skin_sync"] = None
                self._save()
                try:
                    self.appearance.publish(self.settings["nickname"], self._status)
                except SKIN_ERRORS as exc:
                    logging.exception("Could not publish equipped skin")
                    self.settings["skin_sync"] = str(exc)
                    self._save()
                    return {"synced": False, "error": str(exc)}
            elif profile:
                self.appearance.set_enabled(profile, bool(enabled))
            return {"synced": True}
        return self._job("Применяю скин…", apply)

    def _cmd_save_appearance(self, model, identifier=None, enabled=False):
        if model not in {"default", "slim"}:
            raise LauncherError("Неизвестная модель рук.")
        def apply():
            if self._needs_skin_consent():
                raise LauncherError("Подтверди публикацию в разделе «Персонаж».")
            self.appearance.set_model(model)
            if self.appearance.shared_source:
                self.appearance.publish(self.settings["nickname"], self._status, force=True)
            elif identifier:
                self.appearance.set_enabled(self._profile(identifier), bool(enabled))
        return self._job("Применяю внешность…", apply)
