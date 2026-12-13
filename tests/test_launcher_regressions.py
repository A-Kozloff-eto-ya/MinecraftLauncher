import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

import desktop
import launcher_core as core
from game_diagnostics import diagnose
from local_mods import import_preview
from metadata_store import backup_path


class LauncherRegressions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = desktop.Desktop(self.root, None)
        self.game = self.app.game
        self.profile = self.app.store.create(name="Pack", version="1.21.1", loader="fabric", loader_version="0.16")
        self.profile.mods_dir.mkdir()
        self.app._changes(self.profile)

    def jar(self, path, mod, **rules):
        with ZipFile(path, "w") as archive:
            data = {"schemaVersion": 1, "id": mod, "version": "1.0", "depends": {"minecraft": "*"}, **rules}
            archive.writestr("fabric.mod.json", json.dumps(data))
        return path

    def preview(self, *files):
        plan = import_preview(self.profile, files, lambda _: None)
        self.addCleanup(plan.close)
        return plan

    def test_import_detects_duplicate_id_missing_dependency_and_breaks(self):
        self.jar(self.profile.mods_dir / "base.jar", "library")
        files = [self.jar(self.root / "other.jar", "library", version="2.0"),
                 self.jar(self.root / "tool.jar", "tool", depends={"missing": "*"}),
                 self.jar(self.root / "client.jar", "client", breaks={"library": "*"})]
        plan = self.preview(*files)
        self.assertEqual([entry.state for entry in plan.entries], ["block"] * 3)
        self.assertEqual(plan.apply([True] * 3), 0)

    def test_import_checks_actual_selection_before_writing(self):
        lib = self.jar(self.root / "lib.jar", "library", provides=["alias"])
        tool = self.jar(self.root / "tool.jar", "tool", depends={"library": ">=1.0", "alias": "*", "java": "*"})
        with self.assertRaisesRegex(core.LauncherError, "library"):
            self.preview(lib, tool).apply([False, True])
        self.assertEqual(list(self.profile.mods_dir.iterdir()), [])
        self.assertEqual(self.preview(lib, tool).apply([True, True]), 2)

    def test_import_rechecks_folder_after_confirmation(self):
        plan = self.preview(self.jar(self.root / "new.jar", "sample"))
        self.jar(self.profile.mods_dir / "late.jar", "sample")
        with self.assertRaisesRegex(core.LauncherError, "Fabric"):
            plan.apply([True])
        self.assertFalse((self.profile.mods_dir / "new.jar").exists())

    def test_java_for_install_and_launch(self):
        java = self.root / "javaw.exe"
        java.touch()
        loader = Mock()
        loader.install.return_value = "fabric-test"
        with patch.object(core.minecraft.install, "install_minecraft_version"), \
                patch.object(core.minecraft.mod_loader, "get_mod_loader", return_value=loader), \
                patch.object(core.minecraft.runtime, "get_executable_path", return_value="bundled.exe"):
            core.write_json(self.game.version_json(self.profile.version), {"javaVersion": {"component": "test"}})
            self.game.install(self.profile, self.app._callbacks(), java_path=str(java))
            self.assertEqual(loader.install.call_args.kwargs["java"], str(java))
        with patch.object(self.game, "installed_version", return_value="test"), \
                patch.object(core.minecraft.command, "get_minecraft_command", return_value=["bundled.exe"]) as command, \
                patch.object(core.subprocess, "Popen") as run:
            self.game.launch(self.profile, "Player", 2048, {}, java_path=str(java))
            self.assertEqual(command.call_args.args[2]["executablePath"], str(java))
            self.assertEqual(run.call_args.args[0][0], str(java))
            java.unlink()
            with self.assertRaisesRegex(core.LauncherError, "Java"):
                self.game.launch(self.profile, "Player", 2048, {}, java_path=str(java))
            run.assert_called_once()

    def test_repair_keeps_broken_metadata_and_restores_mod_links(self):
        p = self.profile
        self.jar(p.mods_dir / "lib.jar", "library")
        core.write_json(p.mods_receipt, {"lib": {"filename": "lib.jar", "requires": []}})
        p.mods_receipt.write_text("{", encoding="utf-8")
        p.receipt.write_text("[]", encoding="utf-8")
        with patch.object(self.game, "install") as install, self.assertLogs(level="WARNING"):
            result = self.app._cmd_repair(p.id)
            install.assert_called_once()
        self.assertEqual(len(result["messages"]), 2)
        self.assertEqual(self.app._cmd_mods(p.id)[0]["project"], "lib")
        self.assertTrue(backup_path(p.mods_receipt).is_file())
        self.assertEqual(len(list(p.directory.glob(".launcher-damaged-*"))), 2)
        self.assertFalse(p.receipt.exists())

    def test_vanilla_uses_skin_runtime_for_status_and_repair(self):
        profile = self.app.store.create(name="Plain", version="1.21.1", loader="vanilla")
        self.app._changes(profile)
        self.app.appearance.shared_source = {"root": "https://example.invalid/"}
        runtime = profile.skin_runtimes()[0]
        with patch.object(self.game, "installed_version", side_effect=lambda p: "fabric" if p == runtime else None), \
                patch.object(self.game, "install") as install:
            view = self.app._profile_view(profile)
            self.assertTrue(view["installed"])
            self.assertEqual(view["runtime"], "fabric")
            self.app._cmd_repair(profile.id)
            self.assertEqual(install.call_args.args[0], runtime)

    def test_network_failure_marks_cached_versions(self):
        with patch.object(self.game, "cached_catalog", return_value=[{"id": "1.21", "type": "release"}]), \
                patch.object(self.game, "refresh_catalog", side_effect=OSError()), \
                patch.object(self.game, "refresh_loaders", return_value=({}, ["Forge"])), self.assertLogs(level="ERROR"):
            result = self.app._cmd_versions(True)
        self.assertEqual(result["failed"], ["Minecraft", "Forge"])
        self.assertEqual(result["versions"][0]["id"], "1.21")

    def test_publication_requires_consent_and_explains_taken_name(self):
        self.app.appearance.shared_source = {"root": "https://example.invalid/"}
        with patch.object(self.app.looks, "equip") as equip, \
                patch.object(self.app.appearance, "publish", side_effect=core.LauncherError("Ник занят")) as publish:
            with self.assertRaises(core.LauncherError):
                self.app._cmd_skin_equip("example")
            equip.assert_not_called()
            publish.assert_not_called()
            with self.assertLogs(level="ERROR"):
                result = self.app._cmd_skin_equip("example", publish=True)
            self.assertEqual(result, {"synced": False, "error": "Ник занят"})
            self.app.settings["nickname"] = "NewName"
            self.assertTrue(self.app._needs_skin_consent())

    def test_diagnostics(self):
        for line, action in [("java.lang.OutOfMemoryError", "memory"), ("UnsupportedClassVersionError", "settings"),
                             ("missing mandatory dependencies", "mods"), ("Duplicate mods", "mods"),
                             ("ZipException", "repair"), ("unknown error", "log")]:
            self.assertEqual(diagnose(line)["action"], action)

    def test_legacy_preserves_settings_and_asks_before_publication(self):
        from app import LauncherWindow
        from avatar_page import AvatarPage
        app = Mock()
        app.settings_path = self.root / "legacy-settings.json"
        app.saved_settings = {"auto_update": False, "reduce_motion": True}
        app.selected_id = self.profile.id
        app.recent_builds = []
        app.nickname.get.return_value = "Example"
        app.java_path.get.return_value = ""
        app.memory.get.return_value = "2048"
        self.assertTrue(LauncherWindow.save_settings(app))
        self.assertFalse(core.read_json(app.settings_path, {})["auto_update"])
        avatar = Mock(app=app, store=self.app.appearance)
        avatar.store.shared_source = {"root": "https://example.invalid/"}
        with patch("avatar_page.show_dialog") as prompt:
            AvatarPage.apply_changes(avatar)
            app.start_job.assert_not_called()
            prompt.call_args.kwargs["on_accept"]()
            app.start_job.assert_called_once()
            self.assertEqual(app.saved_settings["skin_consent"], avatar.store.consent_key("Example"))

    def test_play_without_consent_does_not_publish(self):
        self.app.appearance.shared_source = {"root": "https://example.invalid/"}
        with patch.object(self.app.appearance, "publish") as publish, \
                patch.object(self.app, "_skin_runtime", return_value=self.profile), \
                patch.object(self.app.appearance, "sync_game"), \
                patch.object(self.game, "launch", return_value=(Mock(), None, False)):
            self.app._cmd_play(self.profile.id)
            publish.assert_not_called()

    def test_trash_restores_world_and_refuses_unknown_ids(self):
        p = self.profile
        world = p.directory / "saves" / "test" / "level.dat"
        world.parent.mkdir(parents=True)
        world.write_bytes(b"test world")
        self.app._cmd_delete(p.id)
        self.assertNotIn(p.id, self.app.profiles)
        self.assertEqual(self.app._cmd_trash()[0]["id"], p.id)
        with self.assertRaises(core.LauncherError):
            self.app._cmd_purge_build("missing")
        self.app._cmd_restore_build(p.id)
        self.assertEqual(world.read_bytes(), b"test world")
        self.app._cmd_delete(p.id)
        self.app._cmd_purge_build(p.id)
        self.assertEqual(self.app._cmd_trash(), [])

    def test_preferences_transfer_excludes_publication_consent_and_java(self):
        with tempfile.TemporaryDirectory() as external:
            path = Path(external) / "settings.json"
            self.app.settings.update(nickname="Saved", java_path="local", skin_consent="secret")
            self.app._cmd_export_preferences(str(path))
            document = core.read_json(path, {})
            self.assertNotIn("skin_consent", document)
            self.assertNotIn("java_path", document)
            self.app.settings.update(nickname="Other", java_path="other")
            plan = self.app._cmd_import_preferences(str(path))
            self.assertEqual(self.app.settings["nickname"], "Other")
            self.app._cmd_commit(plan["token"])
            self.assertEqual(self.app.settings["nickname"], "Saved")
            self.assertEqual(self.app.settings["java_path"], "other")
            with self.assertRaises(core.LauncherError):
                self.app._cmd_export_preferences(str(path))

    def test_catalog_history_is_local_bounded_and_clearable(self):
        library = self.app._cmd_catalog_library
        library("favorite", "mod", "Chosen")
        for index in range(32):
            library("view", str(index), str(index))
        result = library()
        self.assertEqual(len(result["recent"]), 30)
        self.assertEqual(next(iter(result["recent"])), "31")
        self.assertEqual(library("clear"), {"favorites": {"mod": "Chosen"}, "recent": {}})
        self.assertEqual(library("favorite", "mod")["favorites"], {})

    def test_pack_import_checks_space_before_extracting(self):
        from build_archives import export_build, inspect_build, import_build
        archive = self.root / "pack.zip"
        (self.profile.directory / "options.txt").write_bytes(b"options")
        export_build(self.profile, archive, False, lambda _: None)
        with patch("build_archives.shutil.disk_usage", return_value=Mock(free=0)):
            with self.assertRaisesRegex(core.LauncherError, "места"):
                import_build(self.app.store, inspect_build(archive), "Second", lambda _: None)
        self.assertEqual(len(self.app.store.scan()), 1)

    def test_repeated_large_list_reads_only_changes(self):
        for i in range(300):
            self.jar(self.profile.mods_dir / f"m{i}.jar", f"m{i}")
        desktop.inspect_mod_file.cache_clear()
        self.addCleanup(desktop.inspect_mod_file.cache_clear)
        self.app._cmd_mods(self.profile.id)
        self.app._cmd_mods(self.profile.id)
        self.assertEqual(desktop.inspect_mod_file.cache_info().hits, 300)
        self.jar(self.profile.mods_dir / "m1.jar", "different")
        self.app._cmd_mods(self.profile.id)
        self.assertEqual(desktop.inspect_mod_file.cache_info().misses, 301)
