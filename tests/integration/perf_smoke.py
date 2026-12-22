import sys
import tempfile
import threading
import time
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import desktop
import game_io
import requests
from minecraft_launcher_lib import _helper, install, runtime
from PIL import Image

game_io.limit_installer_io()
assert install.ThreadPoolExecutor is game_io.DownloadPool
assert runtime.ThreadPoolExecutor is game_io.DownloadPool
assert _helper.requests is not requests

with patch.object(requests, "get") as get:
    _helper.requests.get("https://example.invalid/")
    assert get.call_args.kwargs["timeout"] == game_io.TIMEOUT
with patch.object(requests.Session, "request") as request:
    _helper.requests.session().get("https://example.invalid/")
    assert request.call_args.kwargs["timeout"] == game_io.TIMEOUT

active = peak = 0
lock = threading.Lock()
def fake_download():
    global active, peak
    with lock:
        active += 1
        peak = max(active, peak)
    time.sleep(.025)
    with lock:
        active -= 1

with game_io.DownloadPool(max_workers=30) as pool:
    [pool.submit(fake_download) for _ in range(24)]
assert 1 <= peak <= game_io.WORKERS <= 4, peak
assert desktop.recommended_memory(3900) < 2048
assert desktop.recommended_memory(16000) == 4096

with tempfile.TemporaryDirectory() as tmp:
    app = desktop.Desktop(Path(tmp), None)
    app.settings["memory"] = "5120"
    assert app._cmd_snapshot()["memory"] == "5120"
    path = Path(tmp) / "icon.jar"
    source = BytesIO()
    Image.new("RGB", (832, 832), "green").save(source, "PNG")
    with ZipFile(path, "w") as archive:
        archive.writestr("fabric.mod.json", '{"id":"demo","icon":"icon.png"}')
        archive.writestr("icon.png", source.getvalue())
    from mod_cache import inspect_mod_file
    with Image.open(BytesIO(inspect_mod_file(path).icon)) as icon:
        assert icon.size == (64, 64)
    from base64 import b64decode
    from desktop_appearance import avatar_textures, skin_thumbnail
    look = app._cmd_appearance()["active"]
    before = skin_thumbnail.cache_info().hits
    app._cmd_appearance()
    assert skin_thumbnail.cache_info().hits > before
    atlas = app._cmd_avatar_textures(look)
    with Image.open(BytesIO(b64decode(atlas["skin"].split(",", 1)[1]))) as skin:
        assert skin.width <= 256
    before = avatar_textures.cache_info().hits
    assert app._cmd_avatar_textures(look) == atlas
    assert avatar_textures.cache_info().hits > before
print(f"Performance checks OK: {peak} concurrent downloads, isolated socket timeouts, reduced textures, cached thumbnails and atlases, and preserved RAM preferences.")
