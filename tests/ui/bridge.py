"""Exercise the actual Python bridge in an isolated profile over stdio."""
import hashlib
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
    pack = profile.directory / "shaderpacks" / "Мой шейдер.zip"
    pack.parent.mkdir()
    with ZipFile(pack, "w") as archive:
        archive.writestr("shaders/shaders.properties", "")
    digest = hashlib.sha512(pack.read_bytes()).hexdigest()
    def search(facets, *args):
        hits = [{"project_id": "demoShader", "title": "Test Shader"}] if ["project_type:shader"] in facets else []
        return {"hits": hits, "total_hits": len(hits)}
    app.api.search_projects = search
    import desktop_packs
    desktop_packs.fetch_json = lambda *args, **kwargs: [dict(id="demoShader", title="Test Shader", project_type="shader")]
    app.api.versions_by_hash = lambda hashes: {digest: {"project_id": "demoShader", "id": "demoV",
        "version_number": "1.0", "date_published": "2026-01-01", "files": [
        {"filename": "original.zip", "hashes": {"sha512": digest}}]}} if hashes == [digest] else {}
    exports = root / "exports"
    exports.mkdir()
    for i in range(24):
        (exports / f"Folder {i}").mkdir()
    app._cmd_file_places = lambda: [{"name": "Экспорт", "path": str(exports)}, {"name": "Снимки", "path": str(shots)}]
    allowed = {"file_places", "file_browse", "cover_preview", "cover_shots", "cover_image", "cover_save","snapshot", "select", "activity", "mods", "health", "worlds", "world_backup", "restore_world",
               "mod_icons", "backups", "verify_backup", "world_recovery", "statistics", "downloads", "cancel", "cancel_operation",
               "search", "cancel_search", "theme", "appearance", "avatar_textures"}
    allowed.update({"packs", "pack_change"})
    for line in sys.stdin:
        seq, command, args = json.loads(line)
        if command == "file_browse":
            args["path"] = str(exports if args["purpose"] == "prefs_export" else shots)
        if command not in allowed:
            raise RuntimeError(command)
        print(json.dumps([seq,app.invoke(command,args)]),flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
