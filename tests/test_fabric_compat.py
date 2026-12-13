import hashlib
import json
import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from fabric_compat import compatible, matches
from launcher_core import LauncherError, Modrinth, ModVersionConflict, Profile, display_mod_version, write_json
from mod_versioning import ModVersionChanges


def manifest(mod, version, **rules):
    return {"schemaVersion": 1, "id": mod, "version": version, **rules}


def jar(data):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        # Use the same timestamp for separately created fixtures compared byte by byte.
        archive.writestr(ZipInfo("fabric.mod.json"), json.dumps(data))
    return stream.getvalue()


class FabricMetadataTest(unittest.TestCase):
    def test_literal_newlines_in_fabric_description(self):
        from fabric_compat import read_manifest
        from local_mods import read_mod
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "demo.jar"
            doc = manifest("sample", "3.20.4", name="Sample", description="line one|line two",
                           depends={"minecraft": "~1.21"})
            with ZipFile(path, "w") as archive:
                archive.writestr("fabric.mod.json", json.dumps(doc).replace("|", "\n"))
            self.assertEqual(read_manifest(path)["depends"], doc["depends"])
            self.assertEqual(read_mod(path).title, "Sample")

    def test_short_version_labels_keep_pre_release_and_remove_repeated_context(self):
        profile = Profile("26.3", "fabric", Path("."))
        self.assertEqual(display_mod_version("1.12.3+26.3-fabric", profile), "1.12.3")
        self.assertEqual(display_mod_version("mc26.3-0.9.4-fabric", profile), "0.9.4")
        self.assertEqual(display_mod_version("0.9.4-beta.2+mc26.3", profile), "0.9.4-beta.2")
        self.assertEqual(display_mod_version("0.9.4+custom.5", profile), "0.9.4+custom.5")

    def test_comparators_and_prerelease_bounds(self):
        self.assertTrue(matches([">=0.9.3-"], "0.9.4+mc26.3"))
        self.assertTrue(matches([">=0.9.3-"], "0.9.3-beta.1+mc26.3"))
        self.assertFalse(matches(">=0.9.3", "0.9.3-beta.1+mc26.3"))
        self.assertFalse(matches("0.9.3", "0.9.4+mc26.3"))
        self.assertTrue(matches("26.3.x", "26.3.17"))
        self.assertFalse(matches("26.3.x", "26.4"))
        self.assertTrue(matches("~0.9.3", "0.9.4"))
        self.assertFalse(matches("~0.9.3", "0.10.0"))
        self.assertTrue(matches("^0.9.3", "0.10.0"))
        self.assertTrue(matches(["1.0", ">=2.1 <2.3-"], "2.2.3+fabric"))
        self.assertFalse(matches(">=2.1 <2.3-", "2.3-beta.1"))
        self.assertTrue(matches("0.9", "0.9.0+build"))
        self.assertTrue(matches(">=1.0-beta.2", "1.0-beta.11"))
        self.assertIsNone(matches([">=0.9.3", "unrecognized-format"], "0.9.4"))

    def test_requires_matching_identity_and_both_mods_allow_each_other(self):
        iris = manifest("iris", "1.12.3", depends={"sodium": [">=0.9.3-"]})
        original = manifest("sodium", "0.9.3")
        self.assertTrue(compatible(iris, original, manifest("sodium", "0.9.4", breaks={"iris": "<=1.12.0"})))
        self.assertFalse(compatible(iris, original, manifest("sodium", "0.9.4", breaks={"iris": "<=1.12.3"})))
        self.assertFalse(compatible(iris, original, manifest("sodium", "0.9.4", depends={"iris": ">=1.12.4"})))
        self.assertFalse(compatible(iris, original, manifest("other", "0.9.4")))
        self.assertFalse(compatible(manifest("iris", "1.12.3", depends={"sodium": "0.9.3"}), original,
                                    manifest("sodium", "0.9.4")))


class FabricUpdateTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.profile = Profile("26.3", "fabric", Path(temporary.name))
        self.profile.mods_dir.mkdir()
        self.api = Modrinth()
        self.iris = manifest("iris", "1.12.3+mc26.3", depends={"sodium": [">=0.9.3-"]})
        self.old = manifest("sodium", "0.9.3+mc26.3")
        self.new = manifest("sodium", "0.9.4+mc26.3", breaks={"iris": "<=1.12.0"})
        self.receipt = {"iris": {"title": "Iris Shaders", "filename": "iris.jar", "version_id": "irisOld", "version": "1.12.3",
                                 "requires": ["sodium"], "required_versions": {"sodium": "sodiumOld"}},
                        "sodium": {"title": "Sodium", "filename": "old.jar", "version_id": "sodiumOld", "version": "0.9.3"}}
        write_json(self.profile.mods_receipt, self.receipt)
        (self.profile.mods_dir / "iris.jar").write_bytes(jar(self.iris))
        (self.profile.mods_dir / "old.jar").write_bytes(jar(self.old))
        self.catalog = {}
        self.files = {}
        self.record("sodium", "sodiumOld", "old.jar", self.old)
        self.record("sodium", "sodiumNew", "new.jar", self.new)
        self.record("iris", "irisNew", "new-iris.jar", self.iris,
                    dependencies=[{"dependency_type": "required", "project_id": "sodium", "version_id": "sodiumOld"}])
        data = patch.object(self.api, "version_data", side_effect=lambda version: self.catalog[version])
        data.start()
        self.addCleanup(data.stop)
        downloads = patch.object(self.api, "download", side_effect=lambda file, dest: dest.write_bytes(self.files[file["filename"]]))
        self.download = downloads.start()
        self.addCleanup(downloads.stop)

    def record(self, project, version_id, filename, data, **extra):
        content = self.files[filename] = jar(data)
        self.catalog[version_id] = {"id": version_id, "project_id": project, "version_number": data["version"],
            "version_type": "release", "date_published": "2026-12-07T04:30:00Z", "name": project,
            "game_versions": ["26.3"], "loaders": ["fabric"],
            "files": [{"filename": filename, "primary": True, "size": len(content),
                       "hashes": {"sha512": hashlib.sha512(content).hexdigest()}}], **extra}

    def test_update_only_sodium_and_keep_iris(self):
        cache = {}
        changes = ModVersionChanges(self.profile, self.api, cache)
        args = {"sodium": "sodiumNew"}, {"sodium": "sodiumOld"}
        preview = changes.plan_updates(*args, catalog=self.catalog)
        self.assertIn("Iris Shaders", preview["fabric_checks"][0])
        self.assertIn("0.9.4", preview["fabric_checks"][0])
        self.assertNotIn("+mc26.3", preview["fabric_checks"][0])
        self.assertEqual(preview["after"]["iris"]["required_versions"], {"sodium": "sodiumOld"})
        self.assertEqual(preview["after"]["sodium"]["version"], "0.9.4+mc26.3")
        self.assertTrue((self.profile.mods_dir / "old.jar").is_file())
        changes.plan_updates(*args, catalog=self.catalog)
        self.download.assert_called_once()  # Preflight and confirmation share the checked manifest.
        changes.apply(preview, lambda _: None)
        self.assertTrue((self.profile.mods_dir / "new.jar").is_file())
        # Re-enabling Iris after the update uses the same range check.
        (self.profile.mods_dir / "iris.jar").rename(self.profile.mods_dir / "iris.jar.disabled")
        moves, _ = self.api.plan_toggle(self.profile, "iris.jar.disabled")
        self.assertEqual([(a.name, b.name) for a, b in moves], [("iris.jar.disabled", "iris.jar")])

    def test_forward_dependency_check_when_both_mods_update(self):
        preview = ModVersionChanges(self.profile, self.api).plan_updates(
            {"iris": "irisNew", "sodium": "sodiumNew"}, {"iris": "irisOld", "sodium": "sodiumOld"}, catalog=self.catalog)
        self.assertEqual(len(preview["downloads"]), 2)
        self.assertTrue(preview["fabric_checks"])

    def test_real_breaks_still_blocks_preview(self):
        self.record("sodium", "sodiumNew", "new.jar", manifest("sodium", "0.9.4", breaks={"iris": "<=1.12.3"}))
        changes = ModVersionChanges(self.profile, self.api)
        with self.assertRaises(ModVersionConflict):
            changes.plan_updates({"sodium": "sodiumNew"}, {"sodium": "sodiumOld"}, catalog=self.catalog)
        self.assertTrue((self.profile.mods_dir / "old.jar").exists())
        self.assertFalse((self.profile.mods_dir / "new.jar").exists())

    def test_local_hard_rules_block_preview_but_disabled_file_does_not(self):
        private = self.profile.mods_dir / "private.jar"
        changes = ModVersionChanges(self.profile, self.api, {})
        for rules, message in (({"breaks": {"sodium": ">=0.9.4-"}}, "запрещает"),
                               ({"depends": {"sodium": "=0.9.3"}}, "требует")):
            with self.subTest(rules=rules):
                private.write_bytes(jar(manifest("custom", "1.0", name="Private Mod", **rules)))
                with self.assertRaisesRegex(LauncherError, f"Private Mod.*{message}.*new.jar.*0.9.4"):
                    changes.plan_updates({"sodium": "sodiumNew"}, {"sodium": "sodiumOld"}, catalog=self.catalog)
                self.assertEqual((self.profile.mods_dir / "old.jar").read_bytes(), jar(self.old))
                self.assertFalse((self.profile.mods_dir / "new.jar").exists())
        private.rename(private.with_suffix(".jar.disabled"))
        changes.plan_updates({"sodium": "sodiumNew"}, {"sodium": "sodiumOld"}, catalog=self.catalog)
        self.download.assert_called_once()

    def test_candidate_checks_its_own_rules_against_private_file(self):
        (self.profile.mods_dir / "private.jar").write_bytes(jar(manifest("custom", "1.0", name="Private Mod")))
        self.record("sodium", "sodiumNew", "new.jar", manifest("sodium", "0.9.4", depends={"custom": ">=2.0"}))
        with self.assertRaisesRegex(LauncherError, "требует «Private Mod» версии >=2.0. Выбрана версия 1.0"):
            ModVersionChanges(self.profile, self.api).plan("sodium", "sodiumNew")

    def test_replacing_tracked_mod_does_not_leave_an_active_duplicate_id(self):
        (self.profile.mods_dir / "from-friend.jar").write_bytes(jar(self.old))
        with self.assertRaisesRegex(LauncherError, "один и тот же мод Fabric"):
            ModVersionChanges(self.profile, self.api).plan("sodium", "sodiumNew")

    @unittest.skipUnless(os.name == "nt", "The desktop launcher runs on Windows")
    def test_preflight_returns_the_imported_file_and_only_the_update_to_skip(self):
        from desktop import Desktop

        filename = "Спутник — импорт.jar"
        private = self.profile.mods_dir / filename
        private.write_bytes(jar(manifest("custom", "1.0", name="Спутник", breaks={"sodium": ">=0.9.4-"})))
        desktop = Desktop(self.profile.directory / "app")
        desktop.api = self.api
        desktop.profiles["fixture"] = self.profile
        rows = {"sodium": {"currentId": "sodiumOld", "choices": [{"id": "sodiumNew"}]},
                "iris": {"currentId": "irisOld", "choices": [{"id": "irisNew"}]}}
        desktop.mod_update_scan = ("scan", "fixture", rows, self.catalog, {})
        status = desktop._cmd_mod_updates_preflight("fixture", "scan", {"sodium": "sodiumNew", "iris": "irisNew"})
        self.assertIn("Спутник", status["problem"])
        self.assertEqual(status["targetFile"], filename)
        self.assertEqual(status["keep"], {"project": "sodium", "title": "Sodium", "version": "0.9.3"})
        self.assertIsNone(desktop._cmd_mod_updates_preflight("fixture", "scan", {"iris": "irisNew"})["problem"])
        self.assertTrue(private.is_file())
        self.assertTrue((self.profile.mods_dir / "old.jar").is_file())
        self.assertFalse((self.profile.mods_dir / "new.jar").exists())
