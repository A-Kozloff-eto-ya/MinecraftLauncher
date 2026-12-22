"""Opt-in native WebView2 smoke test on temporary profiles. No game or external service."""
import json
import os
import random
from io import BytesIO
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from zipfile import ZipFile

import webview
from PIL import Image

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from desktop import Desktop, prepare_webview
from launcher_core import write_json


def sample():
    script = """
    $rows=Get-CimInstance Win32_Process -Filter "Name='msedgewebview2.exe'"
    $ids=@(PARENT)
    for($i=0;$i -lt 4;$i++){
        $ids+=@($rows | Where-Object { $_.ParentProcessId -in $ids -and $_.ProcessId -notin $ids } | ForEach-Object { $_.ProcessId })
    }
    Get-Process -Id $ids -ErrorAction SilentlyContinue | Select-Object Id,CPU,WorkingSet64,PrivateMemorySize64 | ConvertTo-Json -Compress
    """.replace("PARENT", str(os.getpid()))
    output = subprocess.check_output(["powershell.exe", "-NoProfile", "-Command", script],
                                     creationflags=subprocess.CREATE_NO_WINDOW, timeout=15)
    rows = json.loads(output)
    if not isinstance(rows, list) or len(rows) < 2:
        raise AssertionError("WebView2 child processes not found")
    return (time.monotonic(), sum(r["CPU"] for r in rows), sum(r["WorkingSet64"] for r in rows),
            sum(r["PrivateMemorySize64"] for r in rows))


def run():
    import uuid, shutil
    base = Path(os.environ["LOCALAPPDATA"]) / ("LauncherUiTest-" + uuid.uuid4().hex)
    # WebView2 needs the same inherited permissions as the real local app folder.
    base.mkdir()
    try:
        prepare_webview()
        write_json(base / "settings.json", {"auto_update": False, "reduce_motion": True})
        app = Desktop(base, None)
        p = app.store.create(name="WebView test", version="1.21.1", loader="fabric", loader_version="0.16.0")
        app._changes(p)
        p.mods_dir.mkdir(exist_ok=True)
        icons = "--icons" in sys.argv
        rng = random.Random(42)
        for i in range(1000):
            with ZipFile(p.mods_dir / f"demo{i}.jar", "w") as archive:
                manifest = dict(id=f"demo{i}", name=f"Test {i}", version="1.0", schemaVersion=1)
                if icons:
                    manifest["icon"] = "icon.png"
                    out = BytesIO()
                    Image.frombytes("RGB", (64, 64), rng.randbytes(64*64*3)).save(out, "PNG")
                    archive.writestr("icon.png", out.getvalue())
                archive.writestr("fabric.mod.json", json.dumps(manifest))
        window = webview.create_window("Launcher smoke", str(root / "desktop_ui/index.html"), width=1000, height=700,
                                       frameless=True)
        def fade():
            window.native.Opacity = 0.01
            window.native.ShowInTaskbar = False
        window.events.before_show += fade
        app.window = window
        window.expose(app.invoke)
        finished = []
        def check():
            def wait(selector):
                for _ in range(240):
                    if window.evaluate_js(f'Boolean(document.querySelector("{selector}"))'):
                        return
                    time.sleep(.1)
                raise AssertionError(selector)
            try:
                if not window.events.loaded.wait(20):
                    raise RuntimeError("The WebView2 control did not load")
                wait(".instance-title")
                window.run_js("document.querySelector('#utilities [data-do=settings]').click()")
                wait(".theme-choices")
                for theme in ("inventory", "glass", "inventory-glass", "default"):
                    window.run_js(f"document.querySelector('[name=launcher-theme][value={theme}]').click()")
                    wait(f"html[data-theme={theme}]" if theme != "default" else "html:not([data-theme])")
                    assert app.settings["theme"] == theme
                    if theme == "glass":
                        wait("html[style*='--cover-accent']")
                window.run_js("document.querySelector('#sections [data-do=home]').click()")
                wait(".instance-title")
                window.run_js("document.querySelector('.instance-title').click()")
                wait("[data-do=worlds]")
                start = time.monotonic()
                window.run_js("document.querySelector('[data-do=tab][data-key=content]').click()")
                wait(".installed-result")
                if icons:
                    wait(".installed-result img")
                elapsed = time.monotonic() - start
                count = window.evaluate_js("document.querySelectorAll('.installed-result').length")
                assert 0 < count < 180, count
                window.run_js("let searchField=document.querySelector('#mod-search');searchField.value='demo999.jar';searchField.dispatchEvent(new Event('input',{bubbles:true}))")
                wait(".installed-result:only-child")
                if icons:
                    wait(".installed-result:only-child img")
                assert window.evaluate_js("document.querySelector('#mod-results').textContent.includes('demo999.jar')")
                t0, c0, memory, private = sample()
                time.sleep(3)
                t1, c1, final_memory, final_private = sample()
                print(f"Icons={icons}, first results {elapsed:.2f}s, private {private/2**20:.1f} -> {final_private/2**20:.1f} MiB")
                print(f"WebView2 and Python: {memory/2**20:.1f} -> {final_memory/2**20:.1f} MiB summed working sets, "
                      f"{100*(c1-c0)/(t1-t0):.2f}% of one core over {t1-t0:.1f}s, {count} mounted of 1000")
                finished.append(True)
            finally:
                window.destroy()
        timer = threading.Timer(90, lambda: os._exit(3))
        timer.daemon = True
        timer.start()
        webview.start(check, gui="edgechromium", storage_path=str(base / "webview"))
        timer.cancel()
        assert finished, "Native interface check failed"
    finally:
        assert base.parent == Path(os.environ["LOCALAPPDATA"]) and base.name.startswith("LauncherUiTest-")
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    run()
