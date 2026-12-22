"""Change only the relevant Minecraft option or Java properties in one build."""
import json
import os
import re
import tempfile
from pathlib import Path

from launcher_core import LauncherError
from world_backups import plain


def _shader_path(profile):
    root = plain(profile.directory)
    config = plain(root / "config")
    candidates = {"iris": config / "iris.properties", "oculus": config / "oculus.properties",
                  "optifine": root / "optionsshaders.txt"}
    mods = plain(profile.mods_dir)
    if mods.is_dir():
        loaders = {p.name.lower().split("-")[0].split("_")[0] for p in mods.glob("*.jar")}
        for name, path in candidates.items():
            if name in loaders:
                return path, name
    for name, path in candidates.items():
        if path.is_file():
            return path, name
    return candidates["iris"], "iris"


def _escape(name):
    # java.util.Properties.load(InputStream) expects Latin-1 and UTF-16 escapes.
    encoded = name.encode("utf-16-be")
    units = (int.from_bytes(encoded[i:i+2], "big") for i in range(0, len(encoded), 2))
    return "".join(chr(unit) if 32 <= unit < 127 else "\\u%04X" % unit for unit in units).replace(" ", "\\ ")


def _unescape(name):
    text = re.sub(r"\\(?:u([0-9a-fA-F]{4})|(.))", lambda m: chr(int(m[1], 16)) if m[1] else m[2], name)
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


class PackSettings:
    def __init__(self, profile, kind):
        self.shader = kind == "shader"
        if self.shader:
            self.path, self.engine = _shader_path(profile)
        else:
            self.path, self.engine = plain(profile.directory) / "options.txt", None
        self.original = self._read()
        self.encoding = "latin1" if self.shader else "utf-8-sig" if self.original.startswith(b"\xef\xbb\xbf") else "utf-8"
        self.lines = self.original.decode(self.encoding).splitlines(keepends=True)
        self.fields = {}
        pattern = r"^\s*(shaderPack|enableShaders)\s*[:=]\s*(.*)" if self.shader else r"^(resourcePacks|incompatibleResourcePacks):(.*)"
        for i, line in enumerate(self.lines):
            match = re.match(pattern, line.rstrip("\r\n"))
            if match:
                self.fields[match[1]] = (i, match[2])
        self.changes = {}
        if self.shader:
            self.selected = _unescape(self._get("shaderPack", ""))
            self.active = self.selected not in ("", "OFF", "(internal)") and (
                self.engine == "optifine" or self._get("enableShaders", "true") != "false")
        else:
            self.order = self._list("resourcePacks")
            self.incompatible = self._list("incompatibleResourcePacks")

    def _read(self):
        try:
            return plain(self.path).read_bytes()
        except FileNotFoundError:
            return b""

    def _get(self, key, default):
        return self.fields.get(key, (None, default))[1]

    def _list(self, key):
        try:
            data = json.loads(self._get(key, "[]"))
            if isinstance(data, list) and all(isinstance(item, str) for item in data):
                return data
        except ValueError:
            pass
        raise LauncherError(f"Не удалось прочитать {key} в options.txt. Проверь настройки игры.")

    def priority(self, name):
        if self.shader:
            return int(self.active and self.selected == name)
        # Minecraft stores the highest priority last. Keep built-in packs in place.
        return max((i + 1 for i, key in enumerate(self.order) if key in ("file/" + name, name)), default=0)

    def toggle(self, name, enabled):
        if self.shader:
            if enabled or self.selected == name:
                self._select(name if enabled else "", enabled)
        elif enabled and not self.priority(name):
            self.order.append("file/" + name)
            self._set_list("resourcePacks", self.order)
        elif not enabled:
            self.replace(name, None)

    def _select(self, name, enabled):
        self.changes["shaderPack"] = _escape(name) if name else ("OFF" if self.engine == "optifine" else "")
        if self.engine != "optifine":
            self.changes["enableShaders"] = str(enabled).lower()

    def _set_list(self, key, values):
        self.changes[key] = json.dumps(values, ensure_ascii=False, separators=(",", ":"))

    def replace(self, old, new):
        if self.shader:
            if self.selected == old:
                self._select(new or "", bool(new and self.active))
            return
        for key, items in (("resourcePacks", self.order), ("incompatibleResourcePacks", self.incompatible)):
            if not any(item in (old, "file/" + old) for item in items):
                continue
            result = []
            for item in items:
                if item in (old, "file/" + old):
                    if new:
                        result.append("file/" + new)
                elif not new or item not in (new, "file/" + new):
                    result.append(item)
            self._set_list(key, result)

    def move(self, name, neighbor):
        left, right = self.priority(name) - 1, self.priority(neighbor) - 1
        if min(left, right) < 0:
            raise LauncherError("Сначала включи ресурспак.")
        self.order[left], self.order[right] = self.order[right], self.order[left]
        self._set_list("resourcePacks", self.order)

    def save(self):
        if not self.changes:
            return
        newline = "\r\n" if b"\r\n" in self.original else "\n"
        lines = list(self.lines)
        for key, value in self.changes.items():
            line = key + ("=" if self.shader else ":") + value
            if key in self.fields:
                index = self.fields[key][0]
                lines[index] = line + lines[index][len(lines[index].rstrip("\r\n")):]
            else:
                if lines and not lines[-1].endswith(("\r", "\n")):
                    lines.append(newline)
                lines.append(line + newline)
        plain(self.path.parent).mkdir(exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write("".join(lines).encode(self.encoding))
            if self._read() != self.original:
                raise LauncherError("Настройки игры изменились. Обнови список и повтори действие.")
            Path(tmp).replace(self.path)
        finally:
            Path(tmp).unlink(missing_ok=True)
