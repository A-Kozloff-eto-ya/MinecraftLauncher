import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from launcher_core import LauncherError, ModDependencyUnavailable, Modrinth, Profile, read_json, write_json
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
            key = url.rsplit("/", 1)[-1]
            if key not in self.versions:
                raise LauncherError("Version not found")
            return self.versions[key]

        api = patch("launcher_core.fetch_json", side_effect=fake_api)
        api.start()
        self.addCleanup(api.stop)
        download = patch.object(self.api, "download", side_effect=lambda file, dest: dest.write_bytes(file["filename"].encode()))
        self.download = download.start()
        self.addCleanup(download.stop)

    def test_undo_recovers_after_interrupted_rename(self):
        self.change.apply(self.change.plan("main", "new"), lambda _: None)
        original = self.change._move
        def crash(*args):
            original(*args)
            raise SystemExit
        with patch.object(self.change, "_move", side_effect=crash), self.assertRaises(SystemExit):
            self.change.undo(lambda _: None)
        self.assertTrue(ModVersionChanges(self.profile, self.api).recover())
        self.assertFalse(self.change.recover())
        self.assertEqual(read_json(self.receipt, {}), self.previous)
        self.assertEqual((self.mods / "old.jar").read_bytes(), b"old")

    def test_corrupt_snapshot_blocks_entire_undo_before_moving_any_file(self):
        self.change.apply(self.change.plan("main", "new"), lambda _: None)
        self.versions["second"] = build_version("main", "second", "second.jar")
        self.change.apply(self.change.plan("main", "second"), lambda _: None)
        history = self.change.snapshots()
        key = history[-1]["key"]
        saved = self.change.history / key / "old.jar"
        marker, receipt = self.change.marker.read_bytes(), self.receipt.read_bytes()
        for damaged in (b"", b"bad"):
            saved.write_bytes(damaged)
            with self.assertRaisesRegex(LauncherError, "повреждён"):
                self.change.undo(lambda _: None, key)
            self.assertEqual((self.mods / "second.jar").read_bytes(), b"second.jar")
            self.assertEqual(self.change.marker.read_bytes(), marker)
            self.assertEqual(self.receipt.read_bytes(), receipt)
            self.assertFalse(self.change.pending.exists())

    def test_undo_rejects_same_size_edit_with_preserved_timestamps(self):
        self.change.apply(self.change.plan("main", "new"), lambda _: None)
        path = self.mods / "new.jar"
        stamp = path.stat()
        path.write_bytes(b"mod.jar")
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        with self.assertRaisesRegex(LauncherError, "изменился"):
            self.change.undo(lambda _: None)
        self.assertEqual(path.read_bytes(), b"mod.jar")
        self.assertFalse(self.change.pending.exists())
        self.assertEqual(len(self.change.snapshots()), 1)

    def test_interrupted_undo_preserves_changed_jar_already_moved_aside(self):
        self.change.apply(self.change.plan("main", "new"), lambda _: None)
        move = self.change._move
        def interrupt(source, target, operations):
            move(source, target, operations)
            stamp = target.stat()
            target.write_bytes(b"mod.jar")
            os.utime(target, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            raise SystemExit
        with patch.object(self.change, "_move", side_effect=interrupt), self.assertRaises(SystemExit):
            self.change.undo(lambda _: None)
        with self.assertRaisesRegex(LauncherError, "изменился"):
            ModVersionChanges(self.profile, self.api).recover()
        folder = self.change.history / self.change.snapshots()[0]["key"]
        self.assertEqual((folder / "undone/new.jar").read_bytes(), b"mod.jar")
        self.assertEqual((folder / "old.jar").read_bytes(), b"old")
        self.assertTrue(self.change.pending.exists())

    def test_undo_checks_prior_outgoing_bytes_before_first_step(self):
        self.change.apply(self.change.plan("main", "new"), lambda _: None)
        path = self.mods / "new.jar"
        stamp = path.stat()
        path.write_bytes(b"mod.jar")
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.versions["second"] = build_version("main", "second", "second.jar")
        self.change.apply(self.change.plan("main", "second"), lambda _: None)
        key = self.change.snapshots()[-1]["key"]
        with self.assertRaisesRegex(LauncherError, "изменился"):
            self.change.undo(lambda _: None, key)
        self.assertTrue((self.mods / "second.jar").exists())
        self.assertFalse(self.change.pending.exists())
        self.change.undo(lambda _: None)
        self.assertEqual(path.read_bytes(), b"mod.jar")

    def test_old_snapshot_without_hash_rejects_truncated_file(self):
        self.change.apply(self.change.plan("main", "new"), lambda _: None)
        record = read_json(self.change.marker, {})
        record.pop("sha512")
        write_json(self.change.marker, record)
        (self.change.history / record["key"] / "old.jar").write_bytes(b"")
        with self.assertRaises(LauncherError):
            self.change.undo(lambda _: None)
        self.assertTrue((self.mods / "new.jar").is_file())

    def test_history_limits_reachable_and_disconnected_snapshots(self):
        def update(i):
            version = f"v{i}"
            self.versions[version] = build_version("main", version, version + ".jar")
            self.change.apply(self.change.plan("main", version), lambda _: None)
        for i in range(12):
            update(i)
        self.assertEqual(len(self.change.snapshots()), 10)
        self.assertEqual(len(list(self.change.history.glob("*/*.jar"))), 10)
        other = self.change.history / ("a" * 32)
        other.mkdir()
        (other / "unrelated.jar").write_bytes(b"not owned")
        interrupted = self.change.history / self.change.snapshots()[0]["key"] / "interrupted"
        interrupted.mkdir()
        for i in range(12, 24):
            (self.mods / f"extra{i}.jar").write_bytes(b"local")
            update(i)
        self.assertEqual(len(self.change.snapshots()), 1)
        self.assertTrue(interrupted.exists())
        self.assertEqual((other / "unrelated.jar").read_bytes(), b"not owned")
        self.assertEqual(len(list(self.change.history.glob("*/*.jar"))), 3)

    def test_cleanup_resumes_only_after_marker_commit(self):
        self.change.apply(self.change.plan("main", "new"), lambda _: None)
        prior = self.change.history / self.change.snapshots()[0]["key"]
        (self.mods / "extra.jar").write_bytes(b"local")
        self.versions["second"] = build_version("main", "second", "second.jar")
        with patch.object(self.change, "_finish_update", side_effect=SystemExit), self.assertRaises(SystemExit):
            self.change.apply(self.change.plan("main", "second"), lambda _: None)
        self.assertTrue(prior.is_dir())
        self.change.recover()
        self.assertFalse(prior.exists())
        self.assertFalse(self.change.pending.exists())
        self.change.undo(lambda _: None)
        self.assertTrue((self.mods / "new.jar").exists())

    def test_select_earlier_update(self):
        self.change.apply(self.change.plan("main", "new"), lambda _: None)
        self.versions["second"] = build_version("main", "second", "second.jar")
        self.change.apply(self.change.plan("main", "second"), lambda _: None)
        history = self.change.snapshots()
        self.assertEqual(len(history), 2)
        self.change.undo(lambda _: None, history[-1]["key"])
        self.assertEqual(self.change.snapshots(), [])
        self.assertEqual(read_json(self.receipt, {}), self.previous)
        self.assertEqual((self.mods / "old.jar").read_bytes(), b"old")

    def test_interrupted_commit_recovers_on_reopen(self):
        plan = self.change.plan("main", "new")
        def crash(path, value):
            if path == self.change.marker:
                raise SystemExit()
            write_json(path, value)
        with patch("mod_versioning.write_json", side_effect=crash):
            with self.assertRaises(SystemExit):
                self.change.apply(plan, lambda _: None)
        self.assertTrue(self.change.pending.exists())
        self.assertTrue((self.mods / "new.jar").is_file())
        reopened = ModVersionChanges(self.profile, self.api)
        self.assertTrue(reopened.recover())
        self.assertFalse(reopened.recover())
        self.assertEqual((self.mods / "old.jar").read_bytes(), b"old")
        self.assertFalse((self.mods / "new.jar").exists())
        self.assertEqual(read_json(self.receipt, {}), self.previous)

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

    def test_update_and_undo_preserve_manually_disabled_filename(self):
        original = "old.jar.DiSaBlEd"
        (self.mods / "old.jar").rename(self.mods / original)
        self.change.apply(self.change.plan("main", "new"), lambda _: None)
        self.assertEqual([x.name for x in self.mods.iterdir()], ["new.jar.disabled"])
        self.change.undo(lambda _: None)
        self.assertEqual([x.name for x in self.mods.iterdir()], [original])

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
        with self.assertRaisesRegex(LauncherError, "версия с ID old"):
            self.change.plan("main", "new")
        self.download.assert_not_called()

    def test_enabling_transitive_conflict_and_local_filename_exclusion(self):
        self.previous["main"]["incompatible"] = [{"project_id": "dep"}, {"file_name": "local.jar"}]
        self.previous["dep"] = dict(title="Library", filename="lib.jar", version_id="lib", requires=[])
        self.previous["addon"] = dict(title="Addon", filename="addon.jar", version_id="addon", requires=["dep"])
        write_json(self.receipt, self.previous)
        for name in ("addon.jar.disabled", "lib.jar.disabled", "local.jar.disabled"):
            (self.mods / name).write_bytes(b"fixture")
        for name in ("addon.jar.disabled", "local.jar.disabled"):
            with self.subTest(name=name), self.assertRaisesRegex(LauncherError, "несовместим"):
                self.api.plan_toggle(self.profile, name)
        self.assertFalse((self.mods / "lib.jar").exists())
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

    def install_second(self, *, disabled=False):
        self.previous["dep"] = {"title": "Библиотека", "filename": "lib.jar", "version": "lib", "version_id": "lib"}
        write_json(self.receipt, self.previous)
        (self.mods / ("lib.jar.disabled" if disabled else "lib.jar")).write_bytes(b"lib")
        self.versions["libnext"] = build_version("dep", "libnext", "lib-next.jar")

    def test_batch_scan_only_offers_newer_stable_compatible_versions(self):
        self.install_second(disabled=True)
        self.versions["old"] = build_version("main", "old", "old.jar")
        for key in ("old", "lib"):
            self.versions[key]["date_published"] = "2026-11-28T04:30:00Z"
        self.versions["older"] = build_version("main", "older", "older.jar")
        self.versions["older"]["date_published"] = "2026-11-25T04:30:00Z"
        self.versions["beta"] = build_version("main", "beta", "beta.jar", channel="beta")
        self.versions["wrong"] = build_version("main", "wrong", "fake.jar", loader="forge")
        (self.mods / "local.jar").write_bytes(b"local")
        progress = []
        results = self.change.updates(lambda done, total: progress.append((done, total)))
        rows = {row["project"]: row for row in results["updates"]}
        self.assertEqual([x["id"] for x in rows["main"]["choices"]], ["new"])
        self.assertEqual([x["id"] for x in rows["dep"]["choices"]], ["libnext"])
        self.assertFalse(rows["dep"]["enabled"])
        self.assertEqual(results["local"], 1)
        self.assertEqual(progress, [(0, 2), (1, 2), (2, 2)])
        self.download.assert_not_called()

    def test_joint_update_accepts_new_required_version_and_undoes_entire_batch(self):
        self.install_second()
        self.versions["new"]["dependencies"] = [dependency("required", "dep", "libnext")]
        with self.assertRaisesRegex(LauncherError, "libnext.*lib"):
            self.change.plan_updates({"main": "new"}, {"main": "old"})
        plan = self.change.plan_updates({"main": "new", "dep": "libnext"}, {"main": "old", "dep": "lib"})
        self.assertFalse(plan["extras"])
        self.assertEqual(len(plan["versions"]), 2)
        self.change.apply(plan, lambda _: None)
        self.assertEqual({x.name for x in self.mods.iterdir()}, {"new.jar", "lib-next.jar"})
        self.assertEqual(len(self.change.undo_info()["versions"]), 2)
        self.change.undo(lambda _: None)
        self.assertEqual({x.name for x in self.mods.iterdir()}, {"old.jar", "lib.jar"})
        self.assertEqual(read_json(self.receipt, {}), self.previous)

    def test_batch_conflict_or_late_download_error_never_applies_a_subset(self):
        self.install_second()
        keys, original = {"main": "new", "dep": "libnext"}, {"main": "old", "dep": "lib"}
        self.versions["new"]["dependencies"] = [dependency("incompatible", "dep", "libnext")]
        with self.assertRaisesRegex(LauncherError, "несовместим"):
            self.change.plan_updates(keys, original)
        self.download.assert_not_called()
        self.versions["new"]["dependencies"] = []
        plan = self.change.plan_updates(keys, original)

        def partial(file, destination):
            if file["filename"] == "lib-next.jar":
                raise OSError("network interrupted")
            destination.write_bytes(b"downloaded")

        self.download.side_effect = partial
        with self.assertRaises(OSError):
            self.change.apply(plan, lambda _: None)
        self.assertIsNone(self.change.undo_info())
        self.assertEqual({x.name for x in self.mods.iterdir()}, {"old.jar", "lib.jar"})
        self.assertEqual(read_json(self.receipt, {}), self.previous)

    def test_batch_does_not_enable_a_selected_disabled_mod(self):
        self.install_second(disabled=True)
        keys, original = {"main": "new", "dep": "libnext"}, {"main": "old", "dep": "lib"}
        plan = self.change.plan_updates(keys, original)
        self.assertTrue(plan["downloads"]["dep"].endswith(".disabled"))
        self.versions["new"]["dependencies"] = [dependency("required", "dep", "libnext")]
        with self.assertRaisesRegex(LauncherError, "нужен отключённый"):
            self.change.plan_updates(keys, original)

    @unittest.skipUnless(os.name == "nt", "The desktop launcher runs on Windows")
    def test_bulk_bridge_previews_only_choices_from_this_build_scan(self):
        from desktop import Desktop

        self.install_second()
        self.versions["old"] = build_version("main", "old", "old.jar")
        for key in ("old", "lib"):
            self.versions[key]["date_published"] = "2026-11-28T04:30:00Z"
        desktop = Desktop(self.root / "app")
        desktop.api = self.api
        desktop.profiles["fixture"] = self.profile
        args = {"identifier": "fixture", "scan": desktop._cmd_mod_updates("fixture")["token"]}
        with self.assertRaisesRegex(LauncherError, "вне списка"):
            desktop._cmd_mod_updates_plan(**args, selected={"main": "old"})
        self.assertEqual(desktop._cmd_mod_update_notes(**args, project="main", version="new"), "Исправления")
        plan = desktop._cmd_mod_updates_plan(**args, selected={"main": "new", "dep": "libnext"})
        self.assertEqual(len(plan["modUpdates"]), 2)
        self.download.assert_not_called()
        desktop._cmd_commit(plan["token"])
        self.assertEqual(len(desktop._cmd_mods("fixture", include_undo=True)["undo"]["versions"]), 2)
        with self.assertRaisesRegex(LauncherError, "устарел"):
            desktop._cmd_mod_updates_plan(**args, selected={"main": "new"})

    @unittest.skipUnless(os.name == "nt", "The desktop launcher runs on Windows")
    def test_preflight_names_and_offers_exact_older_dependency(self):
        from desktop import Desktop

        self.install_second()
        self.previous["main"].update(title="Iris Shaders", version="1.8.7")
        self.previous["dep"].update(title="Sodium", version="0.6.13")
        write_json(self.receipt, self.previous)
        self.versions["old"] = build_version("main", "old", "old.jar")
        self.versions["old"]["dependencies"] = [dependency("required", "dep", "lib")]
        self.versions["need"] = build_version("dep", "need", "lib-old.jar")
        self.versions["need"].update(version_number="0.6.12", date_published="2026-10-25T04:30:00Z")
        self.versions["new"].update(version_number="1.8.8", dependencies=[dependency("required", "dep", "need")])
        self.versions["libnext"]["version_number"] = "0.7.0"
        for key in ("old", "lib"):
            self.versions[key]["date_published"] = "2026-11-28T04:30:00Z"
        desktop = Desktop(self.root / "app")
        desktop.api = self.api
        desktop.profiles["fixture"] = self.profile
        data = desktop._cmd_mod_updates("fixture")
        args = {"identifier": "fixture", "scan": data["token"]}
        sodium = next(row for row in data["updates"] if row["project"] == "dep")
        self.assertEqual([choice["id"] for choice in sodium["choices"]], ["libnext"])

        # With Iris unchanged, simply keep the Sodium version it already uses.
        status = desktop._cmd_mod_updates_preflight(**args, selected={"dep": "libnext"})
        self.assertEqual(status["details"]["dependent"], "Iris Shaders")
        self.assertEqual(status["details"]["dependentVersion"], "1.8.7")
        self.assertEqual(status["repair"]["label"], "Оставить Sodium 0.6.13")
        self.assertTrue(status["repair"]["keep"])
        self.assertEqual(status["keep"]["project"], "dep")
        self.assertEqual(status["targetFile"], "old.jar")

        # With Iris selected, offer the exact version even when older and absent in the initial list.
        status = desktop._cmd_mod_updates_preflight(**args, selected={"main": "new", "dep": "libnext"})
        self.assertEqual(status["details"]["dependentVersion"], "1.8.8")
        self.assertIn("версия 0.6.12", status["problem"])
        self.assertIn("0.7.0", status["problem"])
        self.assertEqual(status["repair"]["label"], "Выбрать Sodium 0.6.12")
        self.assertEqual(status["repair"]["row"]["choices"][-1]["id"], "need")
        chosen = {"main": "new", "dep": "need"}
        self.assertIsNone(desktop._cmd_mod_updates_preflight(**args, selected=chosen)["problem"])
        preview = desktop._cmd_mod_updates_plan(**args, selected=chosen)
        self.download.assert_not_called()
        desktop._cmd_commit(preview["token"])
        self.assertEqual({name.name for name in self.mods.iterdir()}, {"new.jar", "lib-old.jar"})

    @unittest.skipUnless(os.name == "nt", "The desktop launcher runs on Windows")
    def test_preflight_sees_installed_conflict_without_new_updates(self):
        from desktop import Desktop

        self.install_second()
        self.previous["main"].update(title="Iris Shaders", required_versions={"dep": "need"})
        self.previous["dep"].update(title="Sodium", version="0.7.0")
        write_json(self.receipt, self.previous)
        self.versions["old"] = build_version("main", "old", "old.jar")
        self.versions["need"] = build_version("dep", "need", "lib-compat.jar")
        self.versions["need"].update(version_number="0.6.13", date_published="2026-10-25T04:30:00Z")
        desktop = Desktop(self.root / "app")
        desktop.api = self.api
        desktop.profiles["fixture"] = self.profile
        data = desktop._cmd_mod_updates("fixture")
        self.assertFalse(data["updates"])
        args = {"identifier": "fixture", "scan": data["token"]}
        status = desktop._cmd_mod_updates_preflight(**args, selected={})
        self.assertIn("Iris Shaders", status["problem"])
        self.assertIn("0.6.13", status["problem"])
        self.assertNotIn("keep", status)
        self.assertEqual(status["targetFile"], "old.jar")
        self.assertEqual(status["repair"]["row"]["project"], "dep")
        self.assertIsNone(desktop._cmd_mod_updates_preflight(**args, selected={"dep": "need"})["problem"])

    def test_dependency_prefers_a_stable_jar_and_never_implicitly_uses_beta_or_alpha(self):
        self.versions["new"]["dependencies"] = [dependency("required", "dep")]
        self.versions["lib"]["version_type"] = "alpha"
        selected, expected = {"main": "new"}, {"main": "old"}
        with self.assertRaisesRegex(ModDependencyUnavailable, "альфа-версии") as blocked:
            self.change.plan_updates(selected, expected)
        self.assertIsNone(blocked.exception.beta)
        self.versions["beta"] = build_version("dep", "beta", "beta.jar", channel="beta")
        self.versions["beta"]["date_published"] = "2026-12-10T00:00:00Z"
        with self.assertRaises(ModDependencyUnavailable) as blocked:
            self.change.plan_updates(selected, expected)
        self.assertEqual(blocked.exception.beta["id"], "beta")
        self.versions["lib"]["version_type"] = "release"
        plan = self.change.plan_updates(selected, expected)
        self.assertEqual(plan["downloads"]["dep"], "lib.jar")
        self.download.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "The desktop launcher runs on Windows")
    def test_forge_beta_dependency_requires_consent_for_the_exact_update_and_stays_in_preview(self):
        from desktop import Desktop

        profile = Profile("1.20.1", "forge", self.root)
        self.previous["main"].update(title="JEI", version="15.20", date_published="2026-12-01T04:30:00Z")
        write_json(self.receipt, self.previous)
        self.versions["new"].update(name="JEI", version_number="15.75.0.244",
                                    dependencies=[dependency("required", "dep")])
        self.versions["newer"] = self.versions["new"] | {"id": "newer", "version_number": "15.75.1"}
        self.versions["lib"].update(name="MezzConfig", version_number="0.7.1", version_type="beta")
        for item in self.versions.values():
            item.update(loaders=["forge"], game_versions=["1.20.1"])
        desktop = Desktop(self.root / "app")
        desktop.api = self.api
        desktop.profiles["fixture"] = profile
        rows = {"main": {"currentId": "old", "choices": [{"id": "new"}, {"id": "newer"}]}}
        desktop.mod_update_scan = ("scan", "fixture", rows, {}, {})
        args = {"identifier": "fixture", "scan": "scan", "selected": {"main": "new"}}
        blocked = desktop._cmd_mod_updates_preflight(**args)
        self.assertIn("«JEI» (15.75.0.244) требует «MezzConfig»", blocked["problem"])
        self.assertIn("бета", blocked["problem"])
        self.assertEqual(blocked["keep"]["project"], "main")
        self.assertEqual(blocked["beta"]["number"], "0.7.1")
        token = blocked["beta"]["token"]
        with self.assertRaises(ModDependencyUnavailable):
            desktop._cmd_mod_updates_plan(**args)
        with self.assertRaisesRegex(LauncherError, "устарело"):
            desktop._cmd_mod_updates_preflight("fixture", "scan", {"main": "newer"}, test_dependencies=[token])
        with self.assertRaisesRegex(LauncherError, "устарело"):
            desktop._cmd_mod_updates_plan(**args, test_dependencies=["unoffered"])
        ready = desktop._cmd_mod_updates_preflight(**args, test_dependencies=[token])
        self.assertIsNone(ready["problem"])
        self.assertEqual(ready["testDependencies"], ["MezzConfig · 0.7.1"])
        preview = desktop._cmd_mod_updates_plan(**args, test_dependencies=[token])
        self.assertTrue(any("MezzConfig · 0.7.1 (бета" in line for line in preview["lines"]))
        self.download.assert_not_called()
        self.assertEqual({name.name for name in self.mods.iterdir()}, {"old.jar"})
        desktop._cmd_commit(preview["token"])
        self.assertEqual({name.name for name in self.mods.iterdir()}, {"new.jar", "lib.jar"})
        ModVersionChanges(profile, self.api).undo(lambda _: None)
        self.assertEqual({name.name for name in self.mods.iterdir()}, {"old.jar"})


if __name__ == "__main__":
    unittest.main()
