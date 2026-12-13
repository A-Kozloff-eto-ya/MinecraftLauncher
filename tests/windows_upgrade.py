"""Opt-in Inno Setup upgrade test with isolated files and a local release fixture."""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import launcher_update as update
from launcher_version import VERSION

BUILD = ROOT / "build" / "installer"


def payload(version):
    if update.version_key(version) is None:
        raise ValueError(version)
    return BUILD / version / "dist" / "MinecraftLauncher"


def wait_for(predicate, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(.25)
    raise TimeoutError(predicate)


def deliver(case, previous):
    # The installer waits for this child process to exit before updating.
    bundle = case / VERSION / update.INSTALLER_NAME
    url = f"https://github.com/{update.REPO}/releases/download/v{VERSION}/{bundle.name}"
    release = dict(tag_name="v" + VERSION, assets=[dict(
        state="uploaded", name=bundle.name, size=bundle.stat().st_size, browser_download_url=url,
        digest="sha256:" + hashlib.sha256(bundle.read_bytes()).hexdigest())])

    def fixture(address, *args, **kwargs):
        if address == update.LATEST_URL:
            return io.BytesIO(json.dumps(release).encode())
        assert address == url
        return bundle.open("rb")

    updater = update.LauncherUpdater(case / "local/MinecraftLauncher", case / "product")
    with patch.object(update, "open_update", fixture), patch.object(update, "VERSION", previous), \
            patch.object(update, "parse_release", lambda data, parse=update.parse_release: parse(data, previous)):
        assert updater.check()["phase"] == "available"
        assert updater.download()["phase"] == "ready"
        updater.schedule_install()
        updater.launch_scheduled()
        time.sleep(.5)


def run_application(case):
    # The test installer delegates restart here to explicitly redirect LOCALAPPDATA.
    exe = case / "product" / update.APP_NAME
    local = case / "local"
    proc = subprocess.Popen([exe], cwd=exe.parent, env={**os.environ, "LOCALAPPDATA": str(local)})
    try:
        (case / "started").write_text(str(proc.pid))
        script = """
        $rows = Get-CimInstance Win32_Process -Filter "Name='msedgewebview2.exe'"
        $browser = @($rows | Where-Object ParentProcessId -eq PID_HERE)
        $renderers = @($rows | Where-Object {
            $_.ParentProcessId -in $browser.ProcessId -and $_.CommandLine -match '--type=renderer'
        })
        $app = Get-Process -Id PID_HERE -ErrorAction Stop
        if ($renderers.Count -and $app.MainWindowHandle -and $app.MainWindowTitle -eq 'Minecraft Launcher') {
            Start-Sleep -Seconds 2
            if ($app.CloseMainWindow()) { exit 0 }
        }
        exit 1
        """.replace("PID_HERE", str(proc.pid))
        def ready():
            assert proc.poll() is None
            return subprocess.run(["powershell.exe", "-NoProfile", "-Command", script], timeout=15,
                                  creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0
        wait_for(ready, 25)
        assert proc.wait(15) == 0
        assert (local / "MinecraftLauncher/.launcher.lock").exists()
        (case / "finished").touch()
    except Exception:
        import traceback
        (case / "failure").write_text(traceback.format_exc(), encoding="utf-8")
        raise


def compile_setups(case, compiler, previous):
    script = (ROOT / "installer/setup.iss").read_text("utf-8-sig")
    script = re.sub(r"(?m)^AppId=.*$", "AppId=" + case.name + "\nCreateUninstallRegKey=no\n"
                    "UsePreviousAppDir=no\nCloseApplications=no", script)
    script = script.replace("{localappdata}", str(case / "local"))
    script = script.replace(r"..\assets\launcher.ico", str(ROOT / "assets/launcher.ico"))
    restart = (f'Filename: "{Path(sys.executable).with_name("pythonw.exe")}"; '
               f'Parameters: """{Path(__file__).resolve()}"" restart ""{case}"""; '
               'Flags: nowait skipifnotsilent runasoriginaluser; Check: IsLauncherUpdate\n\n')
    script = script[:script.index("[Icons]")] + "[Run]\n" + restart + script[script.index("[Code]"):]
    assert "{localappdata}" not in script and "CreateUninstallRegKey=no" in script and "[Icons]" not in script
    iss = case / "test.iss"
    iss.write_text(script, encoding="utf-8-sig")
    shutil.copyfile(ROOT / "installer/uninstall.ps1", case / "uninstall.ps1")
    for version in (previous, VERSION):
        folder = case / version
        folder.mkdir()
        subprocess.run([compiler, "/Q", f"/DAppFiles={payload(version)}", f"/DLauncherVersion={version}",
                        f"/O{folder}", iss], check=True, timeout=180)
        print("Compiled isolated", version, flush=True)


def check_case(case):
    if not re.fullmatch(r"upgrade-[0-9a-f]{32}", case.name) or case.resolve().parent != BUILD.resolve():
        raise ValueError(case)


def exercise(previous, compiler):
    case = BUILD / ("upgrade-" + uuid.uuid4().hex)
    check_case(case)
    case.mkdir()
    print(case, flush=True)
    product = case / "product"
    data = case / "local/MinecraftLauncher"
    compile_setups(case, compiler, previous)
    subprocess.run([case / previous / update.INSTALLER_NAME, "/VERYSILENT", "/NORESTART",
                    "/SUPPRESSMSGBOXES", f"/DIR={product}", f"/LOG={case / 'first.log'}"],
                   check=True, timeout=90)
    exe = product / update.APP_NAME
    assert exe.read_bytes() == (payload(previous) / exe.name).read_bytes()
    from desktop import Desktop
    data.mkdir(parents=True, exist_ok=True)
    (data / "settings.json").write_text('{"nickname":"TestUpgrade","auto_update":false}')
    app = Desktop(data, None)
    profile = app.store.create(name="Test upgrade", version="1.21.1", loader="fabric", loader_version="0.16.0")
    app._changes(profile)
    sentinel = [profile.directory / "saves/QA/level.dat", profile.mods_dir / "test.jar",
                data / "world-backups/QA.zip", case / "external.txt"]
    for path in sentinel:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(os.urandom(128))
    sentinel.append(profile.directory / ".launcher-build.json")
    contents = {path: path.read_bytes() for path in sentinel}

    def preserved():
        assert all(path.read_bytes() == value for path, value in contents.items())
        settings = json.loads((data / "settings.json").read_text("utf-8-sig"))
        assert settings["nickname"] == "TestUpgrade" and settings["auto_update"] is False
        assert settings["selected_build"] == profile.id

    preserved()
    subprocess.run([sys.executable, __file__, "deliver", case, previous], check=True, timeout=45)
    wait_for(lambda: (case / "finished").exists() or (case / "failure").exists(), 90)
    if (case / "failure").exists():
        raise RuntimeError((case / "failure").read_text("utf-8"))
    with patch.object(update, "VERSION", previous):
        wait_for(lambda: not update.installation_running(data))
    assert update.LauncherUpdater(data, product).snapshot()["updated"]
    for source in payload(VERSION).rglob("*"):
        if source.is_file():
            assert source.read_bytes() == (product / source.relative_to(payload(VERSION))).read_bytes(), source
    preserved()
    print("Upgrade, native WebView2 restart, installed payload and saved data OK", flush=True)
    uninstall = product / "unins000.exe"
    subprocess.run([uninstall, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                    f"/LOG={case / 'uninstall.log'}"], check=True, timeout=90)
    wait_for(lambda: not uninstall.exists() and not exe.exists(), 10)
    preserved()
    print("Silent uninstall retained profiles and backups", flush=True)
    check_case(case)
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-File", case / "uninstall.ps1", "-InstallDirectory", product,
                    "-LocalAppData", case / "local", "-DeleteProfiles"], check=True, timeout=30)
    assert not (data / "profiles").exists()
    for path in sentinel[2:4]:
        assert path.read_bytes() == contents[path]
    print("Explicit removal of disposable profiles retained backups and unrelated file", flush=True)
    check_case(case)
    shutil.rmtree(case)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    if sys.argv[1] in {"restart", "deliver"}:
        folder = Path(sys.argv[2])
        check_case(folder)
        if sys.argv[1] == "restart":
            run_application(folder)
        else:
            deliver(folder, sys.argv[3])
    else:
        exercise(sys.argv[1], Path(sys.argv[2]).resolve(strict=True))
