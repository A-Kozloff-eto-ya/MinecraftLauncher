"""Exercise the actual Python bridge in an isolated profile over stdio."""
import json
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from desktop import Desktop
from launcher_core import write_json


def run(root):
    write_json(root / "settings.json", {"auto_update":False, "reduce_motion":True})
    app = Desktop(root, None)
    profile = app.store.create(name="Лес", version="1.21.1", loader="fabric", loader_version="0.16.0")
    app._changes(profile)
    profile.mods_dir.mkdir(exist_ok=True)
    for i in range(1000):
        with ZipFile(profile.mods_dir / f"demo{i}.jar", "w") as archive:
            archive.writestr("fabric.mod.json", json.dumps(dict(id=f"demo{i}", name=f"Test {i}", version="1.0", schemaVersion=1)))
    world = profile.directory / "saves" / "Village"
    world.mkdir(parents=True)
    (world / "level.dat").write_bytes(b"fixture")
    from PIL import Image
    shots = profile.directory / "screenshots"
    shots.mkdir()
    for name, color in (("дом.png", "green"), ("утро.jpg", "yellow")):
        Image.new("RGB", (480, 320), color).save(shots / name)
    app._cmd_file_places = lambda: []
    allowed = {"file_places", "file_browse", "cover_preview", "cover_shots", "cover_image", "cover_save","snapshot", "select", "activity", "mods", "health", "worlds", "world_backup", "restore_world",
               "backups", "statistics", "downloads", "cancel", "cancel_operation"}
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
