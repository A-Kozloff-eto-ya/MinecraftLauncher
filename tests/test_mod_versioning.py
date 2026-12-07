import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from launcher_core import LauncherError, Modrinth, Profile, read_json, write_json
from mod_versioning import ModVersionChanges
from operation import Operation, OperationCancelled, operation_context


def build_version(project, version, name, *, dependencies=(), loader="fabric", channel="release"):
    return {"id": version, "project_id": project, "name": name, "version_number": version,
            "version_type": channel, "game_versions": ["1.21.1"], "loaders": [loader],
            "date_published": "2026-12-01T04:30:00Z", "files": [{"filename": name, "primary": True}],
            "dependencies": list(dependencies), "changelog": "Исправления"}


def dependency(kind, project, version=None):
    return {"dependency_type": kind, "project_id": project, "version_id": version}


class TestModVersioning(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.profile = Profile("1.21.1", "fabric", self.root)
        self.mods = self.profile.mods_dir
        self.mods.mkdir()
        self.receipt = self.profile.mods_receipt
        self.previous = {"main": {"title": "Основной мод", "filename": "old.jar", "version": "old", "version_id": "old"}}
        write_json(self.receipt, self.previous)
        (self.mods / "old.jar").write_bytes(b"old")
        self.world = self.root / "level.dat"
        self.world.write_bytes(b"unchanged")
        self.api = Modrinth()
        self.change = ModVersionChanges(self.profile, self.api)
        self.versions = {"new": build_version("main", "new", "new.jar"),
                         "lib": build_version("dep", "lib", "lib.jar")}
        def fake_api(url, **_):
            if "/project/" in url:
                project = url.split("/")[-2]
                return [item for item in self.versions.values() if item["project_id"] == project]
            return self.versions[url.rsplit("/", 1)[-1]]

        api = patch("launcher_core.fetch_json", side_effect=fake_api)
        api.start()
        self.addCleanup(api.stop)
        download = patch.object(self.api, "download", side_effect=lambda file, dest: dest.write_bytes(file["filename"].encode()))
        self.download = download.start()
        self.addCleanup(download.stop)

    def test_select_release_or_beta_and_exclude_wrong_loader(self):
        self.versions["beta"] = build_version("main", "beta", "beta.jar", channel="beta")
        self.versions["wrong"] = build_version("main", "wrong", "wrong.jar", loader="forge")
        result = self.change.versions("main")
        self.assertEqual(result["currentId"], "old")
        self.assertEqual({row["id"]: row["channel"] for row in result["versions"]}, {"new": "release", "beta": "beta"})
        self.assertEqual(result["versions"][0]["notes"], "Исправления")
        with self.assertRaises(LauncherError):
            self.change.plan("main", "wrong")
        with self.assertRaises(LauncherError):
            self.change.plan("main", "lib")

    def test_apply_and_undo_across_instances_with_dependency(self):
        self.versions["new"]["dependencies"] = [dependency("required", "dep", "lib")]
        plan = self.change.plan("main", "new")
        self.assertEqual(plan["dependencies"], ["lib.jar · lib"])
        self.download.assert_not_called()
        self.change.apply(plan, lambda _: None)
        self.assertEqual({x.name for x in self.mods.iterdir()}, {"new.jar", "lib.jar"})
        reopened = ModVersionChanges(self.profile, self.api)
        self.assertEqual(reopened.undo_info()["old"], "old")
        reopened.undo(lambda _: None)
        self.assertEqual({x.name for x in self.mods.iterdir()}, {"old.jar"})
        self.assertEqual((self.mods / "old.jar").read_bytes(), b"old")
        self.assertEqual(read_json(self.receipt, {}), self.previous)
        self.assertEqual(self.world.read_bytes(), b"unchanged")
        self.assertIsNone(self.change.undo_info())

    def test_disabled_target_stays_disabled_and_undo_same_filename(self):
        (self.mods / "old.jar").rename(self.mods / "old.jar.disabled")
        self.versions["new"]["files"][0]["filename"] = "old.jar"
        self.versions["new"]["dependencies"] = [dependency("required", "dep", "lib")]
        self.change.apply(self.change.plan("main", "new"), lambda _: None)
        self.assertEqual({x.name for x in self.mods.iterdir()}, {"old.jar.disabled", "lib.jar.disabled"})
        self.change.undo(lambda _: None)
        self.assertEqual((self.mods / "old.jar.disabled").read_bytes(), b"old")

    def test_enabling_existing_dependency_is_previewed_and_reversible(self):
        self.versions["new"]["dependencies"] = [dependency("required", "dep", "lib")]
        self.previous["dep"] = {"title": "Библиотека", "filename": "lib.jar", "version": "lib", "version_id": "lib"}
        write_json(self.receipt, self.previous)
        (self.mods / "lib.jar.disabled").write_bytes(b"lib")
        plan = self.change.plan("main", "new")
        self.assertEqual(plan["switches"], [("lib.jar.disabled", "lib.jar")])
        self.change.apply(plan, lambda _: None)
        self.assertEqual((self.mods / "lib.jar").read_bytes(), b"lib")
        self.change.undo(lambda _: None)
        self.assertTrue((self.mods / "lib.jar.disabled").exists())

    def test_conflicts_and_reverse_pinned_dependencies_stop_before_download(self):
        self.previous["dep"] = {"title": "Другой мод", "filename": "dep.jar", "version": "lib", "version_id": "lib"}
        write_json(self.receipt, self.previous)
        (self.mods / "dep.jar").write_bytes(b"other")
        self.versions["new"]["dependencies"] = [dependency("incompatible", "dep")]
        with self.assertRaisesRegex(LauncherError, "Другой мод"):
            self.change.plan("main", "new")
        self.versions["new"]["dependencies"] = []
        self.previous["dep"]["required_versions"] = {"main": "old"}
        write_json(self.receipt, self.previous)
        with self.assertRaisesRegex(LauncherError, "нужна другая версия"):
            self.change.plan("main", "new")
        self.download.assert_not_called()

    def test_cancel_during_download_or_stale_previews_leave_state_unchanged(self):
        plan = self.change.plan("main", "new")
        operation = Operation()
        self.download.side_effect = lambda *_: operation.request_cancel()
        with operation_context(operation), self.assertRaises(OperationCancelled):
            self.change.apply(plan, lambda _: None)
        self.assertEqual((self.mods / "old.jar").read_bytes(), b"old")
        self.assertIsNone(self.change.undo_info())
        self.download.side_effect = lambda file, path: path.write_bytes(b"new")
        (self.mods / "extra.jar").write_bytes(b"outside")
        with self.assertRaisesRegex(LauncherError, "изменились"):
            self.change.apply(plan, lambda _: None)
        self.change.apply(self.change.plan("main", "new"), lambda _: None)
        (self.mods / "extra.jar").write_bytes(b"changed")
        with self.assertRaisesRegex(LauncherError, "не будет"):
            self.change.undo(lambda _: None)
        self.assertTrue((self.mods / "new.jar").is_file())

    def test_failure_writing_undo_marker_restores_files_and_metadata(self):
        plan = self.change.plan("main", "new")
        def fail_marker(path, data):
            if path.name == "latest.json":
                raise OSError("marker failed")
            write_json(path, data)

        with patch("mod_versioning.write_json", side_effect=fail_marker), self.assertRaises(OSError):
            self.change.apply(plan, lambda _: None)
        self.assertEqual({x.name for x in self.mods.iterdir()}, {"old.jar"})
        self.assertEqual(read_json(self.receipt, {}), self.previous)


    @unittest.skipUnless(os.name == "nt", "The desktop launcher runs on Windows")
    def test_desktop_bridge_requires_confirmation_and_exposes_undo(self):
        from desktop import Desktop

        desktop = Desktop(self.root / "app")
        desktop.api = self.api
        desktop.profiles["fixture"] = self.profile
        identifier = {"identifier": "fixture"}
        args = identifier | {"project": "main", "version": "new"}
        preview = desktop.invoke("mod_version_plan", args)
        self.assertTrue(preview["ok"], preview)
        self.assertEqual(preview["data"]["modVersion"], {"old": "old", "new": "new"})
        self.assertTrue((self.mods / "old.jar").exists())
        token = {"token": preview["data"]["token"]}
        desktop.invoke("cancel", token)
        self.assertFalse(desktop.invoke("commit", token)["ok"])
        self.download.assert_not_called()
        preview = desktop.invoke("mod_version_plan", args)
        self.assertTrue(desktop.invoke("commit", {"token": preview["data"]["token"]})["ok"])
        content = desktop.invoke("mods", identifier | {"include_undo": True})
        self.assertEqual(content["data"]["undo"]["new"], "new")
        self.assertTrue(desktop.invoke("mod_version_undo", identifier)["ok"])
        self.assertIsNone(desktop.invoke("mods", identifier | {"include_undo": True})["data"]["undo"])


if __name__ == "__main__":
    unittest.main()
