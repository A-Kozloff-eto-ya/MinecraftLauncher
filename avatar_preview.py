from __future__ import annotations

import math
import tkinter as tk
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageEnhance, ImageOps, ImageTk

from appearance import adapt_skin_arms, complete_cape_faces, texture_uv


SIDES = ("right", "front", "left", "back", "top", "bottom")
LIGHT_LEVELS = {"right": 0.79, "front": 1.0, "left": 0.88, "back": 0.94, "top": 1.08, "bottom": 0.72}


def body_parts(arm_width):
    return (
        ((-4, 24, -4), (8, 8, 8), (0, 0), (32, 0), None),
        ((-4, 12, -2), (8, 12, 4), (16, 16), (16, 32), None),
        ((-4 - arm_width, 12, -2), (arm_width, 12, 4), (40, 16), (40, 32), None),
        ((4, 12, -2), (arm_width, 12, 4), (32, 48), (48, 48), (40, 16)),
        ((-4, 0, -2), (4, 12, 4), (0, 16), (0, 32), None),
        ((0, 0, -2), (4, 12, 4), (16, 48), (0, 48), (0, 16)),
    )


def sample_skin(arm_width=4):
    image = Image.new("RGBA", (64, 64))
    draw = ImageDraw.Draw(image)
    for (position, size, origin, _, _), colour in zip(body_parts(arm_width),
            ("#c88a5f", "#52784c", "#52784c", "#52784c", "#455665", "#455665")):
        boxes = texture_uv(origin, size)
        for u, v, width, height in boxes.values():
            draw.rectangle((u, v, u + width - 1, v + height - 1), fill=colour)
        for side in ("front", "back", "left", "right"):
            u, v, width, height = boxes[side]
            if position[1] == 24:
                draw.rectangle((u, v, u + width - 1, v + (1 if side == "front" else 3)), fill="#4a3027")
            elif position[1] == 12 and size[0] == 8:
                draw.line((u, v + 8, u + width - 1, v + 8), fill="#2e4938")
            elif position[1] == 12:
                draw.rectangle((u, v + 8, u + width - 1, v + 11), fill="#c88a5f")
            else:
                draw.rectangle((u, v + 9, u + width - 1, v + 11), fill="#3a2f2b")
    draw.rectangle((8, 0, 15, 7), fill="#4a3027")
    draw.point((10, 12), fill="#291e20")
    draw.point((13, 12), fill="#291e20")
    draw.rectangle((11, 14, 12, 14), fill="#a66343")
    draw.line((22, 21, 22, 27), fill="#9c7047")
    draw.point((23, 24), fill="#f2bf6e")
    return image


def box_faces(position, size, expand=0, lean=0):
    px, py, pz = position
    width, height, depth = size
    x0, x1 = px - expand, px + width + expand
    y0, y1 = py - expand, py + height + expand
    z0, z1 = pz - expand, pz + depth + expand
    corners = {
        "right": ((x0, y1, z0), (x0, y1, z1), (x0, y0, z1), (x0, y0, z0)),
        "front": ((x0, y1, z1), (x1, y1, z1), (x1, y0, z1), (x0, y0, z1)),
        "left": ((x1, y1, z1), (x1, y1, z0), (x1, y0, z0), (x1, y0, z1)),
        "back": ((x1, y1, z0), (x0, y1, z0), (x0, y0, z0), (x1, y0, z0)),
        "top": ((x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)),
        "bottom": ((x0, y0, z1), (x1, y0, z1), (x1, y0, z0), (x0, y0, z0)),
    }
    if lean:
        return {side: tuple((x, y, z - (y1 - y) * lean) for x, y, z in face) for side, face in corners.items()}
    return corners


@dataclass(frozen=True)
class Surface:
    points: tuple
    texture: Image.Image


def textured_box(image, origin, position, size, *, overlay=0, mirror=False, lean=0, arm_angle=0):
    scale = image.width // 64
    uv = texture_uv(origin, size)
    faces = box_faces(position, size, overlay, lean)
    if arm_angle:
        pivot_x = position[0] + size[0] * 0.5
        pivot_y = position[1] + size[1] - 1.5
        cosine, sine = math.cos(arm_angle), math.sin(arm_angle)

        def swing(x, y, z):
            dx, dy = x - pivot_x, y - pivot_y
            return pivot_x + dx * cosine - dy * sine, pivot_y + dx * sine + dy * cosine, z

        faces = {side: tuple(swing(*point) for point in points) for side, points in faces.items()}
    result = []
    for side in SIDES:
        opposite = {"right": "left", "left": "right"}.get(side, side)
        u, v, width, height = uv[opposite if mirror else side]
        texture = image.crop((u * scale, v * scale, (u + width) * scale, (v + height) * scale))
        if overlay and texture.getbbox() is None:
            continue
        if mirror:
            texture = ImageOps.mirror(texture)
        if LIGHT_LEVELS[side] != 1:
            texture = ImageEnhance.Brightness(texture).enhance(LIGHT_LEVELS[side])
        result.append(Surface(faces[side], texture))
    return result


def avatar_surfaces(skin=None, cape=None, slim=False, arms_out=False):
    legacy = skin is not None and skin.width != skin.height
    arm_width = 3 if slim and not legacy else 4
    if skin is None:
        skin = sample_skin(arm_width)
    else:
        skin = adapt_skin_arms(skin, "slim" if arm_width == 3 else "default")
    surfaces = []
    for index, (position, size, origin, outer, legacy_origin) in enumerate(body_parts(arm_width)):
        mirror = legacy and legacy_origin is not None
        arm_angle = (-0.28 if index == 2 else 0.28) if arms_out and index in (2, 3) else 0
        surfaces.extend(textured_box(skin, legacy_origin if mirror else origin, position, size, mirror=mirror,
                                    arm_angle=arm_angle))
        if not legacy or origin == (0, 0):
            surfaces.extend(textured_box(skin, outer, position, size, overlay=0.42 if origin == (0, 0) else 0.26,
                                        arm_angle=arm_angle))
    if cape is not None:
        surfaces.extend(textured_box(complete_cape_faces(cape), (0, 0), (-5, 7, -3.4), (10, 16, 1), lean=0.19))
    return surfaces


def project_avatar(surfaces, width, height, yaw, pitch, zoom):
    image = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(image)
    scale = min(height / 39, width / 25) * zoom
    center_x, center_y = width * 0.5, height * 0.48
    floor = center_y + 17 * scale * math.cos(pitch) + 2
    for radius, color in ((8.0, "#26201b"), (6.6, "#2d261d"), (5.0, "#362c20")):
        rx, ry = radius * scale, radius * scale * 0.25
        draw.ellipse((center_x - rx, floor - ry, center_x + rx, floor + ry), fill=color)
    sy, cy, sp, cp = math.sin(yaw), math.cos(yaw), math.sin(pitch), math.cos(pitch)

    def project(x, y, z):
        y -= 16
        horizontal, depth = x * cy - z * sy, x * sy + z * cy
        return (center_x + scale * horizontal, center_y - scale * (y * cp - depth * sp), y * sp + depth * cp)

    visible = []
    for surface in surfaces:
        points = [project(*point) for point in surface.points]
        tl, tr, _, bl = points
        a = (tr[0] - tl[0], tr[1] - tl[1])
        b = (bl[0] - tl[0], bl[1] - tl[1])
        area = a[0] * b[1] - a[1] * b[0]
        if area > 0.05:
            visible.append((sum(point[2] for point in points) / 4, points, a, b, area, surface.texture))
    visible.sort(key=lambda item: item[0])
    for _, points, a, b, area, texture in visible:
        x0 = max(0, math.floor(min(point[0] for point in points)))
        y0 = max(0, math.floor(min(point[1] for point in points)))
        x1 = min(width, math.ceil(max(point[0] for point in points)))
        y1 = min(height, math.ceil(max(point[1] for point in points)))
        if x1 <= x0 or y1 <= y0:
            continue
        dx, dy = x0 - points[0][0], y0 - points[0][1]
        tw, th = texture.width / area, texture.height / area
        transform = (tw * b[1], -tw * b[0], tw * (dx * b[1] - dy * b[0]),
                     -th * a[1], th * a[0], th * (dy * a[0] - dx * a[1]))
        pixels = texture.transform((x1 - x0, y1 - y0), Image.Transform.AFFINE, transform, Image.Resampling.NEAREST)
        image.alpha_composite(pixels, (x0, y0))
    return image


class AvatarPreview(tk.Canvas):
    def __init__(self, parent, background):
        super().__init__(parent, bg=background, borderwidth=0, highlightthickness=0, takefocus=True, cursor="fleur")
        self.yaw, self.pitch, self.zoom = -0.43, 0.16, 1.0
        self.last_pointer = None
        self.pending = None
        self.surfaces = avatar_surfaces()
        self.picture = None
        self.item = self.create_image(0, 0, anchor="nw")
        self.bind("<Configure>", self.queue_render)
        self.bind("<ButtonPress-1>", self.press)
        self.bind("<B1-Motion>", self.drag)
        self.bind("<MouseWheel>", self.wheel)
        self.bind("<Left>", lambda _event: self.rotate(-0.15))
        self.bind("<Right>", lambda _event: self.rotate(0.15))
        self.bind("<Up>", lambda _event: self.rotate(0, 0.11))
        self.bind("<Down>", lambda _event: self.rotate(0, -0.11))

    def set_textures(self, skin, cape, slim, arms_out=False):
        self.surfaces = avatar_surfaces(skin, cape, slim, arms_out)
        self.queue_render()

    def reset(self):
        self.yaw, self.pitch, self.zoom = -0.43, 0.16, 1.0
        self.queue_render()

    def press(self, event):
        self.focus_set()
        self.last_pointer = (event.x, event.y)

    def drag(self, event):
        old_x, old_y = self.last_pointer or (event.x, event.y)
        self.last_pointer = (event.x, event.y)
        self.rotate((event.x - old_x) * 0.018, (event.y - old_y) * 0.011)

    def rotate(self, yaw, pitch=0):
        self.yaw = (self.yaw + yaw) % math.tau
        self.pitch = min(0.95, max(-0.88, self.pitch + pitch))
        self.queue_render()

    def wheel(self, event):
        self.zoom = min(1.7, max(0.60, self.zoom * (1.11 ** (event.delta / 120))))
        self.queue_render()
        return "break"

    def queue_render(self, _event=None):
        if self.pending is None:
            self.pending = self.after(16, self.render)

    def render(self):
        self.pending = None
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 1 or height <= 1:
            return
        output = project_avatar(self.surfaces, width, height, self.yaw, self.pitch, self.zoom)
        self.picture = ImageTk.PhotoImage(output, master=self)
        self.itemconfigure(self.item, image=self.picture)
