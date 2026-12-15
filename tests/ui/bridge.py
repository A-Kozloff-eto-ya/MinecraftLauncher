"""Exercise the actual Python bridge in an isolated profile over stdio."""
import io
import json
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from world_fixture import level_data
from desktop import Desktop
from launcher_core import write_json


def run(root):
    write_json(root / "settings.json", {"auto_update":False, "reduce_motion":True})
    app = Desktop(root, None)
    profile = app.store.create(name="Лес", version="1.21.1", loader="fabric", loader_version="0.16.0")
    app._changes(profile)
    profile.mods_dir.mkdir(exist_ok=True)
    icon = io.BytesIO()
    Image.new("RGB", (16, 16), "green").save(icon, "PNG")
    for i in range(1000):
        with ZipFile(profile.mods_dir / f"demo{i}.jar", "w") as archive:
            manifest = dict(id=f"demo{i}", name=f"Test {i}", version="1.0", schemaVersion=1)
            if i in (0, 999):
                manifest["icon"] = "icon.png"
                archive.writestr("icon.png", icon.getvalue())
            archive.writestr("fabric.mod.json", json.dumps(manifest))
    world = profile.directory / "saves" / "Village"
    world.mkdir(parents=True)
    (world / "level.dat").write_bytes(level_data())
    damaged = world.parent / "Damaged"
    damaged.mkdir()
    (damaged / "level.dat").write_bytes(level_data("Archive"))
    app._cmd_world_backup(profile.id, "Damaged")
    (damaged / "level.dat").write_bytes(b"truncated")
    shots = profile.directory / "screenshots"
    shots.mkdir()
    for name, color in (("дом.png", "green"), ("утро.jpg", "yellow")):
        Image.new("RGB", (480, 320), color).save(shots / name)
    app._cmd_file_places = lambda: []
    allowed = {"file_places", "file_browse", "cover_preview", "cover_shots", "cover_image", "cover_save","snapshot", "select", "activity", "mods", "health", "worlds", "world_backup", "restore_world",
               "mod_icons", "backups", "verify_backup", "world_recovery", "statistics", "downloads", "cancel", "cancel_operation"}
    for line in sys.stdin:
        seq, command, args = json.loads(line)
        if command == "file_browse":
            args["path"] = str(shots)
        if command not in allowed:
            raise RuntimeError(command)
        print(json.dumps([seq,app.invoke(command,args)]),flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
