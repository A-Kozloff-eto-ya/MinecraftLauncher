"""Transfer user-facing preferences without publication keys, paths or approvals."""
import json
import os
import tempfile
from pathlib import Path

from launcher_core import Game, LauncherError
from operation import publish_output


THEMES = {"default": "Стандартная", "inventory": "Inventory",
          "glass": "Dynamic Glass", "inventory-glass": "Inventory Glass"}


def launcher_theme(settings):
    value = settings.get("theme")
    return value if isinstance(value, str) and value in THEMES else "default"


def portable(settings):
    nickname = settings["nickname"]
    memory = int(settings["memory"])
    Game.validate_launch_settings(nickname, memory)
    return {"nickname": nickname, "memory": str(memory),
            "reduce_motion": bool(settings.get("reduce_motion")),
            "auto_update": bool(settings.get("auto_update", True))}


def export_preferences(settings, destination, overwrite):
    data = {"format": "minecraft-launcher-settings-v1", **portable(settings), "theme": launcher_theme(settings)}
    fd, filename = tempfile.mkstemp(dir=destination.parent)
    tmp = Path(filename)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=2)
        publish_output(tmp, destination, overwrite=overwrite)
    finally:
        tmp.unlink(missing_ok=True)


def import_preferences(source):
    try:
        if source.stat().st_size > 65536:
            raise ValueError()
        data = json.loads(source.read_text(encoding="utf-8"))
        if (not isinstance(data, dict) or data.get("format") != "minecraft-launcher-settings-v1"
                or not isinstance(data.get("nickname"), str) or not isinstance(data.get("memory"), str)
                or type(data.get("auto_update")) is not bool or type(data.get("reduce_motion")) is not bool):
            raise ValueError()
        result = portable(data)
        # Older exports have no theme and should leave the current one alone.
        if "theme" in data:
            result["theme"] = launcher_theme(data)
        return result
    except (ValueError, KeyError, RecursionError) as exc:
        raise LauncherError("Выбери JSON, экспортированный из настроек лаунчера.") from exc
