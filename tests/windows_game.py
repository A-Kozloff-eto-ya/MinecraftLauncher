"""Opt-in real Windows client smoke test. Never launches a user's profile."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop import Desktop
from launcher_core import read_json, write_json
from world_fixture import playable_level


def window(pid, close=False):
    script = f"""
    $app = Get-Process -Id {pid} -ErrorAction SilentlyContinue
    if ($app.MainWindowHandle -and $app.Responding -and $app.MainWindowTitle -like '*Minecraft*') {{
        if ({'$true' if close else '$false'}) {{ [void]$app.CloseMainWindow() }}
        exit 0
    }}
    exit 1
    """
    return subprocess.run(["powershell.exe", "-NoProfile", "-Command", script], timeout=10,
                          creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0


def tail(path):
    if not path.exists():
        return ""
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - 256 * 1024))
        return stream.read().decode("utf-8", errors="replace")


def launch(app, loader, version, pin, launch_version, *, recovery=False, mods=0):
    profile = app.store.create(name="QA " + loader, version=version, loader=loader, loader_version=pin)
    app._changes(profile)
    if launch_version:
        metadata = read_json(app.game.version_json(launch_version), {})
        if metadata.get("id") != launch_version or metadata.get("inheritsFrom", version) != version:
            raise RuntimeError(f"Not cached: {launch_version}")
        write_json(profile.receipt, dict(launch_version=launch_version, loader_version=pin))
        if not app.game.installed_version(profile):
            raise RuntimeError(f"Missing base client: {version}")
    if loader != "vanilla":
        profile.mods_dir.mkdir(exist_ok=True)
    options = profile.directory / "options.txt"
    if loader != "vanilla" or recovery:
        options.write_text("fullscreen:false\nmaxFps:30\nrenderDistance:4\npauseOnLostFocus:true\n", encoding="utf-8")
    if mods and loader == "fabric":
        for i in range(mods):
            with ZipFile(profile.mods_dir / f"qa{i}.jar", "w") as archive:
                archive.writestr("fabric.mod.json", json.dumps(dict(
                    schemaVersion=1, id=f"qa{i}", name=f"QA {i}", version="1.0.0")))
        assert len(app._cmd_mods(profile.id, lazy_icons=True)) == mods
    print("Launching", loader, version, pin or "", flush=True)
    if recovery:
        recover_world(app, profile)
    else:
        run_client(app, profile)
    if version in ("1.20.1", "26.3"):
        settings = options.read_text(encoding="utf-8").splitlines()
        assert settings.count("lang:ru_ru") == 1, [s for s in settings if s.startswith("lang:")]
        assert settings.count("onboardAccessibility:false") == 1, [s for s in settings if s.startswith("onboard")]
        print("PASS Russian language and skipped accessibility welcome", flush=True)
    if mods and loader == "fabric":
        with (profile.directory / "logs/latest.log").open(encoding="utf-8", errors="replace") as log:
            loaded = {line.strip().split()[1] for line in log if line.strip().startswith("- qa")}
        assert loaded == {f"qa{i}" for i in range(mods)}, len(loaded)
        print("PASS Fabric loaded", mods, "metadata-only mods", flush=True)


def world_hashes(path):
    return {f.relative_to(path): hashlib.sha256(f.read_bytes()).digest()
            for f in path.rglob("*") if f.is_file() and f.name != "session.lock"}


def recover_world(app, profile):
    original = profile.directory / "saves" / "QA World"
    original.mkdir(parents=True)
    (original / "level.dat").write_bytes(playable_level())
    run_client(app, profile, original.name)
    assert any((original / "region").glob("*.mca")), "No terrain saved"
    saved = world_hashes(original)
    existing = {row["key"] for row in app._cmd_backups()}
    notice = run_client(app, profile, original.name, interrupt=True, mode="copy")
    assert (original.parent / "QA World (копия)/session.lock").exists()
    assert world_hashes(original) == saved, "Launching a copy modified the original world"
    [key] = [row["key"] for row in app._cmd_backups() if row["key"] not in existing]
    assert notice["worldBackup"] == key
    after_crash = world_hashes(original)
    app = Desktop(app.base, None)
    verified = app._cmd_world_recovery(profile.id, notice["worldFolder"], notice["worldBackup"])
    assert verified["key"] == key and not verified["fallback"]
    app._cmd_restore_world(profile.id, key, "QA Restored")
    restored = original.parent / "QA Restored"
    assert world_hashes(restored) == saved, "Restored data differs from pre-crash save"
    run_client(app, profile, restored.name)
    assert world_hashes(original) == after_crash, "Recovery modified original world"
    print("PASS recovery from Quick Play archive,", len(saved), "files verified", flush=True)


def run_client(app, profile, world=None, *, interrupt=False, mode=None):
    log_path = profile.directory / "logs/latest.log"
    if log_path.is_file():
        log_path.rename(log_path.with_name(f"previous-{time.time_ns()}.log"))
    started = time.monotonic()
    proc = None
    try:
        app._cmd_play(profile.id, skin_service=False, world=world, world_mode=mode)
        proc = app.process
        assert app._cmd_activity()["running"] == profile.id
        deadline = time.monotonic() + 150
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"Client exited with {proc.returncode}")
            log = tail(log_path)
            # The player-facing join message is localized and may use a legacy code page.
            ready = (any("LauncherTest[local:" in line and "logged in with entity id" in line
                         for line in log.splitlines()) if world else
                     "Created:" in log and "atlas" in log.lower())
            if ready and window(proc.pid):
                time.sleep(4)
                if interrupt and proc.poll() is None:
                    # Only the Java child created for this disposable test profile.
                    proc.terminate()
                    break
                if proc.poll() is None and window(proc.pid, close=True):
                    break
            time.sleep(1)
        else:
            raise TimeoutError("No responsive client in " + (world or "main menu"))
        code = proc.wait(timeout=60)
        activity = app._cmd_activity()
        if interrupt:
            assert code != 0 and activity["failed"] == profile.id and activity["diagnosis"]
            assert "failed" not in app._cmd_activity()
            print("PASS interrupted client, exit code", code, flush=True)
        elif code != 0:
            raise RuntimeError(f"Client exited with {proc.returncode}")
        else:
            assert "worldBackup" not in activity and "failed" not in activity
        if activity["running"] is not None or activity["busy"]:
            raise RuntimeError("Launcher did not reap game")
        print("PASS", app.game.last_launch["version"], world or "menu", round(time.monotonic() - started, 1),
              "seconds including shutdown", flush=True)
        return activity
    except Exception:
        print(tail(profile.directory / "stdout.log")[-2200:], flush=True)
        print(tail(profile.directory / "logs/latest.log")[-1600:], flush=True)
        raise
    finally:
        if proc is not None and proc.poll() is None:
            window(proc.pid, close=True)
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait(timeout=10)
        app._cmd_activity()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path(os.environ["LOCALAPPDATA"]) / "MinecraftLauncher/game")
    parser.add_argument("--version", default="26.3")
    parser.add_argument("--fabric")
    parser.add_argument("--forge")
    parser.add_argument("--install-neoforge", action="store_true")
    parser.add_argument("--skip-vanilla", action="store_true")
    parser.add_argument("--world-recovery", action="store_true", help="1.20.1 only, interrupt a disposable client")
    parser.add_argument("--mods", type=int, default=0, help="Generate metadata-only Fabric mods")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    if args.world_recovery and args.version != "1.20.1":
        parser.error("The playable fixture requires --version 1.20.1")
    if not 0 <= args.mods <= 5000 or (args.mods and not args.fabric):
        parser.error("--mods requires --fabric and a count from 0 to 5000")
    version = args.version
    cases = [] if args.skip_vanilla else [("vanilla", version, None, version)]
    if args.fabric:
        cases.append(("fabric", version, args.fabric, f"fabric-loader-{args.fabric}-{version}"))
    if args.forge:
        cases.append(("forge", version, args.forge, f"{version}-forge-{args.forge}"))
    if not cases and not args.install_neoforge:
        parser.error("Choose at least one client")
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="client-", dir=build) as tmp:
        base = Path(tmp)
        app = Desktop(base, None)
        app.settings.update(nickname="LauncherTest", memory="3072", auto_update=False)
        print("Copying game cache to", base, flush=True)
        for folder in ("versions", "runtime", "libraries", "assets"):
            shutil.copytree(args.cache / folder, app.game.shared / folder)
        if args.install_neoforge:
            pin = app.game.select_loader_version(version, "neoforge")
            cases.append(("neoforge", version, pin, None))
        failed = []
        for case in cases:
            try:
                launch(app, *case, recovery=args.world_recovery, mods=args.mods)
            except Exception as exc:
                print("FAIL", case[0], type(exc).__name__, str(exc)[-500:], flush=True)
                failed.append(case[0])
        if failed:
            raise SystemExit("Failed: " + ", ".join(failed))


if __name__ == "__main__":
    main()
