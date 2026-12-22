import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import launcher_update as update
import portable
from build_profiles import BuildStore
from launcher_core import LauncherError
from operation import OperationCancelled


class PortableTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app, self.data = self.root / "app", self.root / "local"
        (self.app / "_internal/desktop_ui").mkdir(parents=True)
        (self.app / "_internal/desktop_ui/index.html").write_bytes(b"ui")
        (self.app / portable.APP).write_bytes(b"launcher")
        self.callbacks = dict.fromkeys(("setMax", "setProgress", "setStatus"), lambda value: None)
        (self.data / "appearance").mkdir(parents=True)
        self.keys = Path("appearance/publish-keys.json")
        (self.data / self.keys).write_bytes(b'{"test":"mock"}')

    def test_selected_build_and_private_keys_move_with_local_java(self):
        store = BuildStore(self.data)
        one, two = [store.create(name=name, version="1.20.1", loader="vanilla") for name in ("One", "Two")]
        world = Path("saves/Village/level.dat")
        (one.directory / world).parent.mkdir(parents=True)
        (one.directory / world).write_bytes(b"world")
        java = Path("game/runtime/demo/bin/javaw.exe")
        (self.data / java).parent.mkdir(parents=True)
        (self.data / java).write_bytes(b"java")
        prefs = dict(selected_build=two.id, recent_builds=[two.id], nickname="Demo",
                     java_path=str(self.data / java), build_java={one.id: "external", two.id: ""})
        path = Path(portable.create_copy(self.app, self.data, prefs, [one], self.root, self.callbacks))
        with self.assertRaises(LauncherError):
            portable.create_copy(self.app, self.data, prefs, [], self.root, self.callbacks)
        path = path.rename(self.root / "Новая папка")
        data = path / "data"
        self.assertEqual((data / self.keys).read_bytes(), (self.data / self.keys).read_bytes())
        self.assertEqual((data / "profiles" / one.id / world).read_bytes(), b"world")
        self.assertEqual([p.id for p in BuildStore(data).scan()], [one.id])
        settings = json.loads((data / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(settings["java_path"], java.as_posix())
        self.assertEqual(settings["build_java"], {one.id: ""})
        self.assertEqual(settings["selected_build"], one.id)
        self.assertEqual(settings["recent_builds"], [])
        self.assertEqual(portable.java_settings(settings, data, loading=True)["java_path"], str(data / java))
        self.assertEqual(prefs["selected_build"], two.id)

    def test_cancel_and_recursive_destination(self):
        with self.assertRaises(LauncherError):
            portable.create_copy(self.app, self.data, {}, [], self.data, self.callbacks)

        def cancel(_):
            raise OperationCancelled()

        self.callbacks["setProgress"] = cancel
        with self.assertRaises(OperationCancelled):
            portable.create_copy(self.app, self.data, {}, [], self.root, self.callbacks)
        self.assertEqual(set(self.root.iterdir()), {self.app, self.data})

    def test_public_zip_excludes_data_and_rejects_unexpected_update_paths(self):
        self.data.rename(self.app / "data")
        portable.build_zip(self.app, self.root)
        archive = self.root / portable.ARCHIVE
        self.assertTrue(update.portable_package(archive, portable.VERSION))
        self.assertFalse(update.portable_package(archive, "0.0.1"))
        with ZipFile(archive) as package:
            self.assertEqual(set(package.namelist()), {portable.MARKER, portable.APP, "_internal/desktop_ui/index.html"})
        for path in ("data/settings.json", "_internal/../data/settings.json", "_internal/C:/file", "_internal/con"):
            with self.subTest(path=path):
                copy = io.BytesIO(archive.read_bytes())
                with ZipFile(copy, "a") as package:
                    package.writestr(path, b"x")
                self.assertFalse(update.portable_package(copy, portable.VERSION))

    def test_check_picks_matching_release_and_validates_zip(self):
        future = "65535.0.0"
        with patch.object(portable, "VERSION", future):
            portable.build_zip(self.app, self.root)
        binary = (self.root / portable.ARCHIVE).read_bytes()
        url = f"https://github.com/{update.REPO}/releases/download/v{future}/"
        assets = [dict(state="uploaded", name=name, size=len(binary), browser_download_url=url + name,
                       digest="sha256:" + hashlib.sha256(binary).hexdigest())
                  for name in (update.INSTALLER_NAME, portable.ARCHIVE)]
        release = json.dumps(dict(tag_name="v"+future, assets=assets)).encode()
        updater = update.LauncherUpdater(self.data, self.app, portable_mode=True)
        with patch.object(update, "open_update", side_effect=[io.BytesIO(release), io.BytesIO(release), io.BytesIO(binary)]):
            self.assertEqual(update.fetch_release().asset_url, url + update.INSTALLER_NAME)
            self.assertEqual(updater.check()["phase"], "available")
            self.assertEqual(updater.release.asset_url, url + portable.ARCHIVE)
            self.assertEqual(updater.download()["phase"], "ready")
        updater.package.write_bytes(b"corrupt")
        with self.assertRaises(LauncherError):
            updater.schedule_install()

    def test_program_rollback_preserves_data(self):
        app = self.root / "previous"
        (app / "data/updates").mkdir(parents=True)
        (app / "data/settings.json").write_bytes(b"mine")
        (app / "_internal").mkdir()
        (app / portable.APP).write_bytes(b"old")
        (self.app / portable.MARKER).write_text(portable.VERSION)
        # A missing original marker forces rollback after both other paths were swapped.
        with self.assertRaises(OSError):
            update.replace_program(app, self.app)
        self.assertEqual((app / portable.APP).read_bytes(), b"old")
        self.assertFalse(list((app / "_internal").iterdir()))
        (app / portable.MARKER).write_text("1.0.0")
        update.replace_program(app, self.app)
        self.assertEqual((app / portable.APP).read_bytes(), b"launcher")
        self.assertEqual((app / "data/settings.json").read_bytes(), b"mine")
