import hashlib
import io
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import launcher_update as update
from launcher_core import LauncherError
from operation import OperationCancelled


PACKAGE = b"fixture: official launcher installer"
CURRENT = update.version_key(update.VERSION)
NEXT = (CURRENT[0], CURRENT[1], CURRENT[2] + 1)
VERSION = ".".join(map(str, NEXT))


def manifest(version=VERSION, **changes):
    tag = "v" + version
    return {"tag_name": tag, "draft": False, "prerelease": False, "assets": [{
        "name": update.INSTALLER_NAME, "state": "uploaded", "size": len(PACKAGE),
        "digest": "sha256:" + hashlib.sha256(PACKAGE).hexdigest(),
        "browser_download_url": f"https://github.com/{update.REPO}/releases/download/{tag}/{update.INSTALLER_NAME}",
    }], **changes}


class ReleaseTest(unittest.TestCase):
    def test_only_newer_stable_versions(self):
        self.assertEqual(update.parse_release(manifest()).version, VERSION)
        for release in (manifest(update.VERSION), manifest("0.0.0"), manifest(draft=True),
                        manifest(prerelease=True), manifest(VERSION + "-rc.1")):
            self.assertIsNone(update.parse_release(release))

    def test_requires_official_asset_and_digest(self):
        for field, value in (("digest", None), ("size", -1), ("browser_download_url", "https://example.com/setup.exe")):
            with self.subTest(field=field):
                data = manifest()
                data["assets"][0][field] = value
                with self.assertRaises(LauncherError):
                    update.parse_release(data)
        with self.assertRaises(LauncherError):
            update.parse_release(manifest(assets=[]))
        self.assertFalse(update.allowed_https("https://github.com.evil.example/setup", update.INSTALLER_HOSTS))
        self.assertFalse(update.allowed_https("http://github.com/setup", update.INSTALLER_HOSTS))


class UpdaterTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.updater = update.LauncherUpdater(self.base, self.base / "launcher")
        self.release = update.parse_release(manifest())
        patcher = patch.object(update, "fetch_release", return_value=self.release)
        self.fetch = patcher.start()
        self.addCleanup(patcher.stop)

    def test_explicit_install_with_reuse_and_retry_guard(self):
        with patch.object(update, "binary_version", return_value=NEXT), \
             patch.object(update, "open_update", return_value=io.BytesIO(PACKAGE)) as download, \
             patch.object(update.subprocess, "Popen") as launch:
            self.assertEqual(self.updater.check()["phase"], "available")
            first = self.updater.download()
            self.assertEqual(first["phase"], "ready")
            self.assertEqual(first["received"], len(PACKAGE))
            self.updater.launch_scheduled()
            launch.assert_not_called()
            self.assertEqual(self.updater.download()["phase"], "ready")
            download.assert_called_once()
            self.updater.schedule_install()
            launch.assert_not_called()
            launch.return_value.pid = 42
            self.updater.launch_scheduled()
            flags = launch.call_args.args[0]
            self.assertIn(f"/DIR={self.updater.install_dir}", flags)
            self.assertIn("/NORESTART", flags)
            self.assertIn("/NOCLOSEAPPLICATIONS", flags)
            self.assertIn(f"/LAUNCHERWAITPID={os.getpid()}", flags)
            relaunch = update.LauncherUpdater(self.base, self.updater.install_dir)
            self.assertEqual(relaunch.check()["phase"], "retry")

    def test_corrupt_or_wrong_version_installers_are_not_published(self):
        for binary, version in ((b"_" * len(PACKAGE), NEXT), (PACKAGE, CURRENT)):
            with patch.object(update, "open_update", return_value=io.BytesIO(binary)), \
                 patch.object(update, "binary_version", return_value=version):
                self.updater.check()
                self.assertEqual(self.updater.download()["phase"], "error")
                self.assertEqual(list(self.updater.directory.glob("*.exe")), [])
                with self.assertRaises(LauncherError):
                    self.updater.schedule_install()

    def test_cancellation_leaves_no_partial_file(self):
        self.updater.check()
        entered, unblock = threading.Event(), threading.Event()
        failures = []

        class BlockingFile(io.BytesIO):
            def read(self, size):
                entered.set()
                unblock.wait(5)
                return super().read(size)

        def download():
            try:
                self.updater.download()
            except Exception as exc:
                failures.append(exc)

        with patch.object(update, "open_update", return_value=BlockingFile(PACKAGE)):
            worker = threading.Thread(target=download)
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                self.updater.cancel()
            finally:
                unblock.set()
                worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(failures), 1)
        self.assertIsInstance(failures[0], OperationCancelled)
        self.assertEqual(list(self.updater.directory.glob("*.exe")), [])

    def test_source_mode_never_checks_github(self):
        standalone = update.LauncherUpdater(self.base, None)
        self.assertFalse(standalone.snapshot()["supported"])
        with self.assertRaises(LauncherError):
            standalone.check()
        self.fetch.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "The desktop launcher runs on Windows")
    def test_desktop_never_starts_installation_whilst_game_is_open(self):
        from desktop import Desktop

        desktop = Desktop.__new__(Desktop)
        desktop.updater = Mock()
        desktop.gate, desktop.process_lock = threading.Lock(), threading.Lock()
        desktop.process, desktop.window = Mock(), Mock()
        desktop.process.poll.return_value = None
        desktop.update_closing = False
        self.assertFalse(desktop._can_close())
        with self.assertRaises(LauncherError):
            desktop._cmd_update_install()
        desktop.updater.schedule_install.assert_not_called()
        desktop.window.destroy.assert_not_called()

        desktop.process = None
        desktop.window.destroy.side_effect = lambda: self.assertTrue(desktop._can_close())
        desktop._cmd_update_install()
        desktop.updater.schedule_install.assert_called_once()
        desktop.updater.launch_scheduled.assert_called_once()
        desktop.window.destroy.assert_called_once()


if __name__ == "__main__":
    unittest.main()
