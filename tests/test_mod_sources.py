import hashlib
import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from build_archives import export_build, import_build, inspect_build
from build_profiles import BuildStore
from launcher_core import LauncherError, Modrinth, Profile, read_json
from local_mods import import_preview
from mod_sources import recognize_local_mods
from mod_versioning import ModVersionChanges
from operation import Operation, OperationCancelled, operation_context


def binary(name, version):
    payload = BytesIO()
    with ZipFile(payload, "w") as archive:
        archive.writestr("fabric.mod.json", json.dumps({"schemaVersion": 1, "id": name.lower(), "name": name, "version": version}))
    return payload.getvalue()


def version(project, version_id, number, content, filename, *, loader="fabric", date="2026-12-01T04:30:00Z", dependencies=()):
    digest = hashlib.sha512(content).hexdigest()
    return digest, {"project_id": project, "id": version_id, "version_number": number, "name": f"{project} {number}",
                   "version_type": "release", "date_published": date, "game_versions": ["1.21.1"], "loaders": [loader],
                   "dependencies": list(dependencies), "files": [{"filename": filename, "primary": True,
                       "size": len(content), "hashes": {"sha512": digest}}]}


class ModSourceTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.profile = Profile("1.21.1", "fabric", self.root / "profile", name="Сборка")
        self.profile.mods_dir.mkdir(parents=True)
        self.api = Modrinth()
        self.old = binary("Fixture", "1.0")
        self.new = binary("Fixture", "2.0")
        self.old_hash, self.old_info = version("proj", "old", "1.0", self.old, "old.jar")
        self.new_hash, self.new_info = version("proj", "next", "2.0", self.new, "new.jar", date="2026-12-07T04:30:00Z")
        self.versions = {self.old_hash: self.old_info, self.new_hash: self.new_info}
        api = patch.object(self.api, "versions_by_hash", side_effect=lambda values: {h: self.versions[h] for h in values if h in self.versions})
        self.lookup = api.start()
        self.addCleanup(api.stop)
        lookup_versions = patch.object(self.api, "project_versions", return_value=[self.old_info, self.new_info])
        lookup_versions.start()
        self.addCleanup(lookup_versions.stop)
        downloader = patch.object(self.api, "download", side_effect=lambda file, dest: dest.write_bytes(self.new))
        downloader.start()
        self.addCleanup(downloader.stop)

    def test_renamed_and_disabled_file_can_update_and_undo(self):
        original = self.profile.mods_dir / "user-file.jar.disabled"
        original.write_bytes(self.old)
        report = recognize_local_mods(self.profile, self.api, filename=original.name)
        self.lookup.assert_called_once_with([self.old_hash])
        self.assertEqual(report["linked"], [{"project": "proj", "file": original.name}])
        entry = self.api.installed(self.profile)["proj"]
        self.assertEqual(entry["filename"], "user-file.jar")
        self.assertEqual(entry["title"], "Fixture")
        self.assertEqual(entry["sha512"], self.old_hash)
        self.assertEqual(original.read_bytes(), self.old)
        changes = ModVersionChanges(self.profile, self.api)
        cache = {}
        rows = changes.updates(lambda *_: None, catalog=cache)["updates"]
        self.assertEqual(rows[0]["choices"][0]["id"], "next")
        self.assertFalse(rows[0]["enabled"])
        plan = changes.plan_updates({"proj": "next"}, {"proj": "old"}, catalog=cache)
        changes.apply(plan, lambda _: None)
        self.assertTrue((self.profile.mods_dir / "new.jar.disabled").exists())
        changes.undo(lambda _: None)
        self.assertEqual(original.read_bytes(), self.old)

    def test_unknown_same_filename_is_not_guessed_and_wrong_loader_is_skipped(self):
        (self.profile.mods_dir / "old.jar").write_bytes(b"not the known binary")
        wrong = self.profile.mods_dir / "wrong.jar"
        wrong.write_bytes(self.old)
        self.old_info["loaders"] = ["forge"]
        report = recognize_local_mods(self.profile, self.api)
        self.assertFalse(report["linked"])
        self.assertEqual(report["unrecognized"], 1)
        self.assertEqual(report["incompatible"], 1)
        self.assertFalse(self.profile.mods_receipt.exists())

    def test_duplicate_matches_do_not_pick_a_file(self):
        (self.profile.mods_dir / "one.jar").write_bytes(self.old)
        other = self.profile.mods_dir / "also.jar.disabled"
        for content in (self.old, self.new):
            other.write_bytes(content)
            for name in (None, "one.jar", other.name):
                with self.subTest(content=content == self.new, selected=name):
                    report = recognize_local_mods(self.profile, self.api, filename=name)
                    self.assertEqual(report["duplicates"], 2)
                    self.assertEqual(report["duplicateProjects"], ["proj"])
                    self.assertFalse(report["linked"])
                    self.assertFalse(self.profile.mods_receipt.exists())

    def test_selecting_a_file_does_not_link_other_projects(self):
        separate = binary("Library", "1.0")
        digest, library = version("library", "library1", "1.0", separate, "library.jar")
        self.versions[digest] = library
        (self.profile.mods_dir / "one.jar").write_bytes(self.old)
        (self.profile.mods_dir / "library.jar").write_bytes(separate)
        report = recognize_local_mods(self.profile, self.api, filename="one.jar")
        self.assertEqual(report["linked"], [{"project": "proj", "file": "one.jar"}])
        self.assertEqual(set(self.api.installed(self.profile)), {"proj"})

    def test_edits_invalidate_previously_matched_hash(self):
        target = self.profile.mods_dir / "old.jar"
        target.write_bytes(self.old)
        recognize_local_mods(self.profile, self.api)
        self.lookup.reset_mock()
        recognize_local_mods(self.profile, self.api)
        self.lookup.assert_not_called()
        target.write_bytes(b"changed binary")
        with self.assertRaisesRegex(LauncherError, "не совпадает"):
            ModVersionChanges(self.profile, self.api).plan("proj", "next")
        report = recognize_local_mods(self.profile, self.api)
        self.assertTrue(report["changed"])
        self.assertIsNone(self.api.installed(self.profile).get("proj"))
        self.assertEqual(target.read_bytes(), b"changed binary")

    def test_cancel_lookup_leaves_the_receipt_and_mod_unchanged(self):
        target = self.profile.mods_dir / "old.jar"
        target.write_bytes(self.old)
        operation = Operation()

        def cancel(_):
            operation.request_cancel()
            return self.versions

        self.lookup.side_effect = cancel
        with operation_context(operation), self.assertRaises(OperationCancelled):
            recognize_local_mods(self.profile, self.api)
        self.assertFalse(self.profile.mods_receipt.exists())
        self.assertEqual(target.read_bytes(), self.old)

    def test_local_mod_in_imported_zip_and_build_can_be_recognized(self):
        archive = self.root / "mods.zip"
        with ZipFile(archive, "w") as file:
            file.writestr("mods/renamed.jar", self.old)
        preview = import_preview(self.profile, [archive], lambda _: None)
        try:
            preview.apply([True] * len(preview.entries))
        finally:
            preview.close()
        self.assertTrue((self.profile.mods_dir / "renamed.jar").exists())
        output = self.root / "exported.zip"
        export_build(self.profile, output, False, lambda _: None)
        clone = import_build(BuildStore(self.root / "other-app"), inspect_build(output), "Импорт", lambda _: None)
        for profile in (self.profile, clone):
            report = recognize_local_mods(profile, self.api)
            self.assertEqual(report["linked"], [{"project": "proj", "file": "renamed.jar"}])

    def test_recognizing_an_unrelated_mod_preserves_previous_undo(self):
        (self.profile.mods_dir / "old.jar").write_bytes(self.old)
        recognize_local_mods(self.profile, self.api)
        library = binary("Library", "4.0")
        digest, library_info = version("library", "library1", "4.0", library, "library.jar")
        self.versions[digest] = library_info
        (self.profile.mods_dir / "library.jar").write_bytes(library)
        changes = ModVersionChanges(self.profile, self.api)
        plan = changes.plan_updates({"proj": "next"}, {"proj": "old"}, catalog={"next": self.new_info})
        changes.apply(plan, lambda _: None)
        recognize_local_mods(self.profile, self.api, filename="library.jar")
        changes.undo(lambda _: None)
        receipt = read_json(self.profile.mods_receipt, {})
        self.assertEqual(receipt["proj"]["version_id"], "old")
        self.assertEqual(receipt["library"]["version_id"], "library1")
