import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from desktop import Desktop
from launcher_core import LauncherError
from pack_settings import PackSettings


def archive(path, kind="resourcepack", value="{}"):
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "w") as out:
        out.writestr("pack.mcmeta" if kind == "resourcepack" else "shaders/test.fsh", value)
    return path


class PacksTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = Desktop(self.root, None)
        self.profile = self.app.store.create(name="Pack", version="1.21.1", loader="vanilla")
        self.id = self.app._changes(self.profile)
        self.game = self.profile.directory
        self.resources = self.game / "resourcepacks"
        self.shaders = self.game / "shaderpacks"
        self.options = self.game / "options.txt"

    def items(self, kind="resourcepack"):
        return self.app._cmd_packs(self.id, kind)["items"]

    def change(self, name, action, kind="resourcepack"):
        item = next(x for x in self.items(kind) if x["file"] == name)
        self.app._cmd_pack_change(self.id, kind, name, item["stamp"], action)

    def test_priority_and_removal_keep_other_options_and_embedded_packs(self):
        archive(self.resources / "a.zip")
        pack = self.resources / "Папка"
        pack.mkdir()
        (pack / "pack.mcmeta").write_text("{}")
        (self.resources / "notes.txt").touch()
        (self.resources / "unrelated").mkdir()
        self.options.write_bytes(b'lang:ru_ru\r\nresourcePacks:["vanilla","file/a.zip","builtin"]\r\n'
                                 b'incompatibleResourcePacks:["file/a.zip","other"]\r\n')
        self.change("Папка", "enable")
        self.assertEqual([x["file"] for x in self.items()], ["Папка", "a.zip"])
        self.change("a.zip", "up")
        self.assertIn('["vanilla","file/Папка","builtin","file/a.zip"]', self.options.read_text("utf-8"))
        self.change("a.zip", "down")
        self.change("a.zip", "remove")
        self.assertEqual(len(self.items()), 1)
        self.assertIn(b'lang:ru_ru\r\n', self.options.read_bytes())
        self.assertIn('incompatibleResourcePacks:["other"]', self.options.read_text("utf-8"))
        self.assertEqual(len(list((self.game / ".launcher-pack-backups").glob("*/a.zip"))), 1)
        self.change("Папка", "disable")
        self.assertFalse(self.items()[0]["enabled"])
        self.assertTrue(pack.exists())

    def test_shader_switch_unicode_and_engine_options(self):
        shader = "День 1.zip"
        archive(self.shaders / shader, "shader")
        archive(self.shaders / "Two.zip", "shader")
        cfg = self.game / "config" / "iris.properties"
        cfg.parent.mkdir()
        cfg.write_bytes(b"# Iris\nshadowDistance=16\nenableShaders=false\n")
        self.change(shader, "enable", "shader")
        self.assertIn(b"shaderPack=\\u0414", cfg.read_bytes())
        self.assertIn(b"shadowDistance=16", cfg.read_bytes())
        self.assertEqual([x["file"] for x in self.items("shader") if x["enabled"]], [shader])
        self.change("Two.zip", "enable", "shader")
        self.assertEqual([x["file"] for x in self.items("shader") if x["enabled"]], ["Two.zip"])
        self.change("Two.zip", "disable", "shader")
        self.assertFalse(any(x["enabled"] for x in self.items("shader")))
        self.assertIn("enableShaders=false", cfg.read_text())
        self.profile.mods_dir.mkdir(exist_ok=True)
        (self.profile.mods_dir / "OptiFine_1.21.1.jar").touch()
        self.change(shader, "enable", "shader")
        self.change(shader, "remove", "shader")
        self.assertIn("shaderPack=OFF", (self.game / "optionsshaders.txt").read_text())

    def test_import_only_correct_archives_and_recheck_after_confirmation(self):
        a = archive(self.root / "a.zip")
        b = archive(self.root / "b.zip")
        with self.assertRaises(LauncherError):
            self.app._cmd_import_packs(self.id, "shader", [str(a)])
        plan = self.app._cmd_import_packs(self.id, "resourcepack", [str(a), str(b)])
        archive(self.resources / "b.zip", value="different")
        with self.assertRaises(LauncherError):
            self.app._cmd_commit(plan["token"])
        self.assertFalse((self.resources / "a.zip").exists())
        self.assertNotEqual(b.read_bytes(), (self.resources / "b.zip").read_bytes())
        plan = self.app._cmd_import_packs(self.id, "resourcepack", [str(a)])
        self.assertEqual(self.app._cmd_commit(plan["token"]), 1)
        self.assertEqual(a.read_bytes(), (self.resources / "a.zip").read_bytes())

    def test_refuse_stale_files_wrong_paths_and_damaged_settings(self):
        path = archive(self.resources / "pack.zip")
        stamp = self.items()[0]["stamp"]
        archive(path, value="different")
        for value in ("pack.zip", "../pack.zip", "a.txt", "a.zip:stream"):
            with self.assertRaises(LauncherError):
                self.app._cmd_pack_change(self.id, "resourcepack", value, stamp, "remove")
        with self.assertRaises(LauncherError):
            self.app._cmd_packs(self.id, "modpack")
        current = self.items()[0]["stamp"]
        self.options.write_bytes(b"resourcePacks:bad\n")
        with self.assertRaises(LauncherError):
            self.app._cmd_pack_change(self.id, "resourcepack", "pack.zip", current, "enable")
        with self.assertRaises(LauncherError):
            self.items()
        self.assertEqual(self.options.read_bytes(), b"resourcePacks:bad\n")
        self.options.write_bytes(b"lang:ru_ru")
        settings = PackSettings(self.profile, "resourcepack")
        settings.toggle("pack.zip", True)
        self.options.write_bytes(b"lang:en_us")
        with self.assertRaises(LauncherError):
            settings.save()
        self.assertEqual(self.options.read_bytes(), b"lang:en_us")

    def test_versions_keep_priority_and_rollback_on_config_failure(self):
        path = archive(self.resources / "a.zip")
        self.change("a.zip", "enable")
        archive(self.resources / "b.zip", value="other")
        self.change("b.zip", "enable")
        new = archive(self.root / "v2.zip", value="newer")

        def version(file, number):
            digest = hashlib.sha512(file.read_bytes()).hexdigest()
            return dict(project_id="test", id=str(number), version_number=str(number),
                        date_published="2026-01-0" + str(number), game_versions=["1.21.1"], version_type="release",
                        files=[dict(filename=file.name, size=file.stat().st_size, hashes={"sha512": digest})])

        old, latest = version(path, 1), version(new, 2)
        digest = old["files"][0]["hashes"]["sha512"]
        info = dict(id="test", title="Example", project_type="resourcepack")

        def fetch(url, **params):
            if url.endswith("/projects"):
                return [info]
            if url.endswith("/version"):
                return [old, latest, dict(latest, version_type="beta"), dict(latest, game_versions=["1.18"])]
            return info

        def download(file, target):
            target.write_bytes(new.read_bytes())

        with (patch.object(self.app.api, "versions_by_hash", return_value={digest: old}),
              patch("desktop_packs.fetch_json", side_effect=fetch), patch.object(self.app.api, "download", download)):
            updates = self.app._cmd_pack_updates(self.id, "resourcepack")
            self.assertEqual(updates["local"], 1)
            self.assertEqual(len(updates["updates"]), 1)
            args = (self.id, "resourcepack", "a.zip", updates["updates"][0]["stamp"])
            versions = self.app._cmd_pack_versions(*args)
            self.assertEqual([v["id"] for v in versions["versions"]], ["2"])
            token = self.app._cmd_pack_version_plan(*args, "2")["token"]
            with patch.object(PackSettings, "save", side_effect=OSError), self.assertRaises(OSError):
                self.app._cmd_commit(token)
            self.assertTrue(path.exists())
            self.assertFalse((self.resources / "v2.zip").exists())
            token = self.app._cmd_pack_version_plan(*args, "2")["token"]
            self.app._cmd_commit(token)
            self.assertFalse(path.exists())
            self.assertEqual((self.resources / "v2.zip").read_bytes(), new.read_bytes())
            self.assertEqual(json.loads(self.options.read_text().split(":", 1)[1]), ["file/v2.zip", "file/b.zip"])
