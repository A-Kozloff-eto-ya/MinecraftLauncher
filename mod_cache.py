"""Per-build persistent display metadata, never used for dependency decisions."""
import base64
import logging
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from io import BytesIO

from PIL import Image

from build_profiles import is_link
from launcher_core import read_json, write_json
from local_mods import LocalMod, read_mod


def inspect_mod_file(path):
    mod = read_mod(path)
    return LocalMod(mod.title, mod.version, thumbnail(mod.icon) if mod.icon else None)


@lru_cache(maxsize=32)
def thumbnail(content):
    try:
        with Image.open(BytesIO(content)) as source:
            if source.width > 1024 or source.height > 1024:
                return None
            source.thumbnail((64, 64), Image.Resampling.BILINEAR)
            icon = source.convert("RGBA")
        output = BytesIO()
        icon.save(output, "PNG", compress_level=1)
        return output.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def image_data(content):
    return "data:image/png;base64," + base64.b64encode(content).decode("ascii")


class ModCache:
    def __init__(self, path):
        self.path = path
        self.records = {}
        self.initialized = False
        try:
            if path.is_file() and not is_link(path) and path.stat().st_size <= 48 * 1024**2:
                for name, row in read_json(path, {}).items():
                    identity, title, version, icon = row
                    if isinstance(title, str) and (version is None or isinstance(version, str)):
                        png = base64.b64decode(icon, validate=True) if icon else None
                        self.records[name] = (identity, LocalMod(title, version, png))
        except (ValueError, KeyError, TypeError, OSError, AttributeError):
            self.records = {}

    def icons(self, names):
        return {name: self.records[name][1].icon for name in names if name in self.records}

    def inspect(self, directory, files):
        tasks = []
        changed = False
        current = {}
        for filename, title, version in files:
            path = directory / filename
            try:
                info = path.stat()
            except FileNotFoundError:
                continue
            identity = [info.st_mtime_ns, info.st_size, info.st_ino, info.st_ctime_ns]
            previous = self.records.get(filename)
            cached = previous[1] if previous and previous[0] == identity else None
            changed |= not previous or previous[0] != identity
            tasks.append((path, identity, cached, title, version))
        def inspect(task):
            path, _, cached, _, _ = task
            return cached if cached is not None else inspect_mod_file(path)
        if not self.initialized and len(tasks) >= 24 and changed:
            with ThreadPoolExecutor(max_workers=4) as pool:
                rows = list(pool.map(inspect, tasks))
        else:
            rows = list(map(inspect, tasks))
        self.initialized = True
        if changed or len(tasks) != len(self.records):
            # Keep each build's display metadata alongside the file identities. A
            # bounded global LRU misses on every sequential scan of a larger pack.
            self.records = {task[0].name: (task[1], mod) for task, mod in zip(tasks, rows)}
            for name, (identity, mod) in self.records.items():
                current[name] = (identity, mod.title, mod.version,
                                 base64.b64encode(mod.icon).decode("ascii") if mod.icon else None)
            try:
                write_json(self.path, current)
            except OSError:
                logging.warning("Mod cache unavailable")
        return [(task[0].name, task[3], task[4], mod) for task, mod in zip(tasks, rows)]
