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
from world_fixture import level_data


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

    def test_bad_profile_cannot_hide_healthy_builds(self):
        broken = self.app.store.root / "broken"
        broken.mkdir()
        (broken / ".launcher-build.json").write_text(json.dumps({
            "id": 123, "name": "Bad", "version": "1.21", "loader": "vanilla"}))
        legacy = self.app.store.root / "1.20.1" / "fabric"
        legacy.mkdir(parents=True)
        (legacy / ".launcher-profile.json").write_text("null")
        with self.assertLogs(level="WARNING"):
            profiles = self.app.store.scan()
        self.assertIn(self.profile.id, [p.id for p in profiles])
        self.assertNotIn("Bad", [p.name for p in profiles])
        self.assertTrue(any(p.directory == legacy for p in profiles))

    def test_invalid_cached_versions_are_ignored_and_refresh_can_repair_neoforge(self):
        core.write_json(self.game.catalog_file, [{"id": "1.21", "type": "release"}, None, {"type": "release"}])
        core.write_json(self.game.loader_catalog_file, {"fabric": ["1.21"], "forge": None})
        self.assertEqual(self.app._cmd_versions()["loaders"], {"fabric": ["1.21"]})
        self.game.neoforge_file.write_text("{")
        with patch("launcher_core.fetch_json", return_value={"versions": ["21.1.5"]}):
            self.assertEqual(self.game.neoforge_versions(refresh=True), {"1.21.1": ["21.1.5"]})

    def test_bad_game_metadata_does_not_block_world_list(self):
        p = self.profile
        world = p.directory / "saves" / "Test" / "level.dat"
        world.parent.mkdir(parents=True)
        world.write_bytes(level_data("Example"))
        path = self.game.version_json(p.version)
        path.parent.mkdir(parents=True)
        for data in ("{", "null", '{"arguments":{"game":[{"rules":[null]}]}}'):
            path.write_text(data)
            result = self.app._cmd_worlds(p.id)
            self.assertFalse(result["quick"])
            self.assertEqual(len(result["worlds"]), 1)
        with ZipFile(path.with_suffix(".jar"), "w") as archive:
            archive.writestr("version.json", '{"world_version":null}')
        self.assertIsNone(self.game.world_version(p))

    def test_launcher_theme_survives_restart_and_settings_changes(self):
        self.assertEqual(self.app._cmd_snapshot()["theme"], "default")
        self.app._cmd_theme("inventory-glass")
        self.app._cmd_settings("Another", "4096")
        restarted = desktop.Desktop(self.root, None)
        self.assertEqual(restarted._cmd_snapshot()["theme"], "inventory-glass")
        for invalid in ("unknown", None, []):
            with self.assertRaises(core.LauncherError):
                restarted._cmd_theme(invalid)
            self.assertEqual(restarted.settings["theme"], "inventory-glass")
        core.write_json(self.app.settings_path, {"theme": ["invalid"]})
        self.assertEqual(desktop.Desktop(self.root, None)._cmd_snapshot()["theme"], "default")

    def test_failed_settings_write_does_not_change_live_preferences(self):
        self.app.updater.install_dir = self.root
        before = json.loads(json.dumps(self.app.settings))
        with patch("desktop.write_json", side_effect=OSError("disk full")):
            for change in (lambda: self.app._cmd_settings("Another", "5120", reduce_motion=True),
                           lambda: self.app._cmd_theme("glass"),
                           lambda: self.app._cmd_auto_update(False),
                           lambda: self.app._cmd_build_java(self.profile.id, "")):
                with self.assertRaises(OSError):
                    change()
                self.assertEqual(self.app.settings, before)

    def test_failed_launch_keeps_pinned_loader_in_memory(self):
        p = self.app.store.create(name="Unpinned", version="1.21", loader="fabric")
        self.app._changes(p)
        with (patch.object(self.game, "select_loader_version", return_value="0.16") as choose,
              patch.object(self.game, "launch", side_effect=OSError("no Java"))):
            with self.assertRaises(OSError):
                self.app._cmd_play(p.id)
            self.app._cmd_edit(p.id, "Edited")
            self.assertEqual(self.app.profiles[p.id].loader_version, "0.16")
            choose.assert_called_once()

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

    def test_import_rechecks_enabled_and_disabled_names_before_commit(self):
        source = self.jar(self.root / "sample.jar", "sample")
        for suffix, other in (("", ".disabled"), (".DISABLED", "")):
            with self.subTest(suffix=suffix):
                archive = self.root / "mods.zip"
                with ZipFile(archive, "w") as bundle:
                    bundle.write(source, "mods/sample.jar" + suffix)
                plan = self.preview(archive)
                self.assertEqual(plan.entries[0].relative.name, "sample.jar" + suffix.lower())
                existing = self.jar(self.profile.mods_dir / ("sample.jar" + other), "different")
                with self.assertRaisesRegex(core.LauncherError, "после проверки"):
                    plan.apply([True])
                self.assertEqual(list(self.profile.mods_dir.iterdir()), [existing])
                existing.unlink()

    def test_manually_disabled_mod_remains_visible_and_can_be_enabled(self):
        p = self.profile
        path = self.jar(p.mods_dir / "Local.JAR.DISABLED", "local")
        rows = self.app._cmd_mods(p.id)
        self.assertEqual([(m["file"], m["enabled"]) for m in rows], [(path.name, False)])
        self.app._cmd_toggle_mod(p.id, path.name)
        self.assertEqual([x.name for x in p.mods_dir.iterdir()], ["Local.JAR"])
        self.assertTrue(self.app._cmd_mods(p.id)[0]["enabled"])

    def test_catalog_does_not_duplicate_a_mod_disabled_during_download(self):
        p = self.profile
        version = dict(project_id="other", name="Other", version_number="1", id="other1",
                       loaders=["fabric"], game_versions=[p.version], version_type="release",
                       date_published="2026-01-01", files=[dict(filename="other.jar", primary=True)])
        def download(_, dest):
            self.jar(dest, "other")
            self.jar(p.mods_dir / "other.jar.disabled", "other")
        with (patch.object(self.app.api, "project_versions", return_value=[version]),
              patch.object(self.app.api, "download", side_effect=download)):
            plan = self.app._cmd_install(p.id, "other", "Other")
            with self.assertRaisesRegex(core.LauncherError, "уже есть"):
                self.app._cmd_commit(plan["token"])
        self.assertEqual(list(p.mods_dir.iterdir()), [p.mods_dir / "other.jar.disabled"])
        self.assertFalse(p.mods_receipt.exists())

    def test_catalog_install_checks_both_exclusion_directions_before_download(self):
        p = self.profile
        self.jar(p.mods_dir / "base.jar", "base")
        base = dict(title="Base", filename="base.jar", version="1", version_id="base1", requires=[])
        version = dict(project_id="other", name="Other", version_number="1", id="other1",
                       loaders=["fabric"], game_versions=[p.version], version_type="release",
                       date_published="2026-01-01", files=[dict(filename="other.jar", primary=True)])
        with patch.object(self.app.api, "project_versions", return_value=[version]), \
                patch.object(self.app.api, "download") as download:
            for reverse in (False, True):
                with self.subTest(reverse=reverse):
                    base["incompatible"] = [{"project_id": "other", "version_id": "other1"}] if reverse else []
                    version["dependencies"] = [] if reverse else [
                        dict(dependency_type="incompatible", project_id="base")]
                    core.write_json(p.mods_receipt, {"base": base})
                    with self.assertRaises(core.ModFileConflict):
                        self.app._cmd_install(p.id, "other", "Other")
                    self.assertIsNone(self.app.pending)
            download.assert_not_called()
        self.assertFalse((p.mods_dir / "other.jar").exists())

    def test_disabled_conflict_can_be_installed_but_not_activated_with_its_peer(self):
        p = self.profile
        base = self.jar(p.mods_dir / "base.jar.disabled", "base")
        core.write_json(p.mods_receipt, {"base": dict(title="Base", filename="base.jar", version="1",
            version_id="base1", requires=[], incompatible=[{"project_id": "other"}])})
        version = dict(project_id="other", name="Other", version_number="1", id="other1",
                       loaders=["fabric"], game_versions=[p.version], version_type="release",
                       date_published="2026-01-01", files=[dict(filename="other.jar", primary=True)])
        with patch.object(self.app.api, "project_versions", return_value=[version]), \
                patch.object(self.app.api, "download", side_effect=lambda _, path: self.jar(path, "other")):
            plan = self.app._cmd_install(p.id, "other", "Other")
            self.app._cmd_commit(plan["token"])
        with self.assertRaises(core.ModFileConflict):
            self.app._cmd_toggle_mod(p.id, base.name)
        self.assertTrue(base.exists())
        base.rename(p.mods_dir / "base.jar")
        self.assertTrue(any("несовместим" in issue for issue in self.app._cmd_health(p.id)["issues"]))
        self.app._cmd_toggle_mod(p.id, "other.jar")
        self.assertTrue((p.mods_dir / "other.jar.disabled").exists())

    def test_activation_rechecks_local_conflict_after_download(self):
        p = self.profile
        version = dict(project_id="other", name="Other", version_number="1", id="other1",
                       loaders=["fabric"], game_versions=[p.version], version_type="release",
                       date_published="2026-01-01", files=[dict(filename="other.jar", primary=True)],
                       dependencies=[dict(dependency_type="incompatible", file_name="late.jar")])

        def download(_, dest):
            self.jar(dest, "other")
            self.jar(p.mods_dir / "late.jar", "late")

        with patch.object(self.app.api, "project_versions", return_value=[version]), \
                patch.object(self.app.api, "download", side_effect=download):
            plan = self.app._cmd_install(p.id, "other", "Other")
            with self.assertRaisesRegex(core.ModFileConflict, "late.jar"):
                self.app._cmd_commit(plan["token"])
        self.assertFalse((p.mods_dir / "other.jar").exists())
        self.assertFalse(p.mods_receipt.exists())

    def test_import_checks_catalog_exclusions_on_preview_and_actual_selection(self):
        p = self.profile
        self.jar(p.mods_dir / "base.jar", "base")
        first = self.jar(self.root / "first.jar", "first")
        second = self.jar(self.root / "second.jar", "second")
        base = dict(title="Base", filename="base.jar", requires=[],
                    incompatible=[{"file_name": "FIRST.jar"}])
        core.write_json(p.mods_receipt, {"base": base})
        plan = self.preview(first, second)
        self.assertEqual([entry.state for entry in plan.entries], ["block", "ok"])
        self.assertIn("Base", plan.entries[0].reason)
        base["incompatible"].append({"file_name": "second.jar"})
        core.write_json(p.mods_receipt, {"base": base})
        with self.assertRaisesRegex(core.ModFileConflict, "second.jar"):
            plan.apply([False, True])
        self.assertFalse((p.mods_dir / "second.jar").exists())

    def test_dependency_disappears_or_is_disabled_between_preview_and_commit(self):
        p = self.profile
        lib = self.jar(p.mods_dir / "lib.jar", "library")
        self.jar(p.mods_dir / "middle.jar", "middle")
        receipt = {
            "lib": dict(title="Library", filename="lib.jar", version_id="lib1", requires=[]),
            "middle": dict(title="Middle", filename="middle.jar", version_id="mid1", requires=["lib"]),
        }
        core.write_json(p.mods_receipt, receipt)
        version = dict(project_id="addon", name="Addon", version_number="1", id="addon1",
                       loaders=["fabric"], game_versions=[p.version], version_type="release",
                       date_published="2026-01-01", files=[dict(filename="addon.jar", primary=True)],
                       dependencies=[dict(dependency_type="required", project_id="middle")])
        for late in (False, True):
            for moved in (self.root / "lib.jar", lib.with_suffix(".jar.disabled")):
                with self.subTest(during_download=late, target=moved):
                    def download(_, dest):
                        lib.rename(moved)
                        self.jar(dest, "addon")

                    with patch.object(self.app.api, "project_versions", return_value=[version]), \
                            patch.object(self.app.api, "download", side_effect=download) as fetch:
                        plan = self.app._cmd_install(p.id, "addon", "Addon")
                        if not late:
                            lib.rename(moved)
                        with self.assertRaises(core.LauncherError):
                            self.app._cmd_commit(plan["token"])
                        self.assertEqual(fetch.call_count, int(late))
                    self.assertFalse((p.mods_dir / "addon.jar").exists())
                    self.assertEqual(core.read_json(p.mods_receipt, None), receipt)
                    self.assertFalse(list(p.directory.glob("mod-download-*")))
                    moved.rename(lib)

    def test_local_mod_requires_library_for_disable_remove_and_enable(self):
        p = self.profile
        lib = self.jar(self.root / "lib.jar", "examplelib", provides=["aliaslib"])
        tool = self.jar(self.root / "tool.jar", "exampletool", depends={"aliaslib": "*"})
        self.assertEqual(self.preview(lib, tool).apply([True, True]), 2)
        for action in (self.app._cmd_toggle_mod, self.app._cmd_remove_mod):
            with self.assertRaisesRegex(core.LauncherError, "aliaslib"):
                action(p.id, "lib.jar")
            self.assertTrue((p.mods_dir / "lib.jar").is_file())
        self.app._cmd_toggle_mod(p.id, "tool.jar")
        self.app._cmd_remove_mod(p.id, "lib.jar")
        with self.assertRaisesRegex(core.LauncherError, "aliaslib"):
            self.app._cmd_toggle_mod(p.id, "tool.jar.disabled")
        self.assertTrue((p.mods_dir / "tool.jar.disabled").is_file())

    def test_older_embedded_library_cannot_replace_required_version(self):
        p = self.profile
        self.jar(p.mods_dir / "tool.jar", "exampletool", depends={"library": ">=2.0"})
        lib = self.jar(p.mods_dir / "lib.jar", "library", version="2.0")
        def embed(version):
            child = self.jar(self.root / "child.jar", "library", version=version)
            host = self.jar(p.mods_dir / "host.jar", "host", jars=[{"file": "libs/child.jar"}])
            with ZipFile(host, "a") as archive:
                archive.write(child, "libs/child.jar")
        embed("1.0")
        for action in (self.app._cmd_toggle_mod, self.app._cmd_remove_mod):
            with self.assertRaisesRegex(core.LauncherError, "library"):
                action(p.id, "lib.jar")
            self.assertTrue(lib.exists())
        embed("2.1")
        self.app._cmd_toggle_mod(p.id, "lib.jar")
        self.assertTrue(lib.with_suffix(".jar.disabled").exists())

    def test_local_check_is_repeated_after_backup_and_allows_unrelated_repairs(self):
        p = self.profile
        lib = self.jar(p.mods_dir / "lib.jar", "library")
        self.jar(p.mods_dir / "unrelated.jar", "unrelated", depends={"absent": "*"})
        self.jar(p.mods_dir / "addon.jar.disabled", "addon", depends={"library": "*"})
        with patch.object(self.app, "_protect", side_effect=lambda _: lib.rename(lib.with_suffix(".jar.disabled"))):
            with self.assertRaisesRegex(core.LauncherError, "library"):
                self.app._cmd_toggle_mod(p.id, "addon.jar.disabled")
        self.app._cmd_toggle_mod(p.id, "lib.jar.disabled")
        self.app._cmd_toggle_mod(p.id, "addon.jar.disabled")
        self.assertTrue((p.mods_dir / "addon.jar").exists())

    def test_local_uses_catalog_library_and_cannot_lose_it(self):
        p = self.profile
        self.jar(p.mods_dir / "lib.jar", "library")
        self.jar(p.mods_dir / "tool.jar", "tool", depends={"library": "*"})
        core.write_json(p.mods_receipt, {"lib": dict(title="Library", filename="lib.jar", requires=[])})
        with self.assertRaisesRegex(core.LauncherError, "library"):
            self.app._cmd_toggle_mod(p.id, "lib.jar")
        with self.assertRaisesRegex(core.LauncherError, "library"):
            self.app._cmd_remove_mod(p.id, "lib.jar")
        self.assertTrue((p.mods_dir / "lib.jar").is_file())

    def test_enabling_mod_rechecks_dependencies_without_blocking_unrelated_repairs(self):
        p = self.profile
        lib = self.jar(p.mods_dir / "lib.jar", "library")
        addon = self.jar(p.mods_dir / "addon.jar.disabled", "addon")
        self.jar(p.mods_dir / "unrelated.jar", "unrelated")
        core.write_json(p.mods_receipt, {
            "lib": dict(title="Library", filename="lib.jar", requires=[]),
            "addon": dict(title="Addon", filename="addon.jar", requires=["lib"]),
            "other": dict(title="Other", filename="unrelated.jar", requires=["missing"]),
        })
        changes, plan = self.app.api.plan_toggle(p, addon.name)
        disabled = lib.rename(lib.with_suffix(".jar.disabled"))
        with self.assertRaisesRegex(core.ModFileConflict, "Library"):
            self.app.api.toggle(p, changes, plan, self.app._status)
        self.assertTrue(addon.exists())
        disabled.rename(lib)
        self.app.api.toggle(p, changes, plan, self.app._status)
        self.assertTrue((p.mods_dir / "addon.jar").exists())

    def test_cancellation_after_world_backup_preserves_local_and_catalog_mods(self):
        p = self.profile
        for tracked in (False, True):
            with self.subTest(tracked=tracked):
                path = self.jar(p.mods_dir / "item.jar", "item")
                receipt = {"item": dict(title="Item", filename="item.jar", requires=[])} if tracked else {}
                core.write_json(p.mods_receipt, receipt)
                with patch.object(self.app, "_protect", side_effect=lambda _: self.app.operation.request_cancel()):
                    result = self.app.invoke("remove_mod", dict(identifier=p.id, filename=path.name))
                self.assertTrue(result["cancelled"])
                self.assertTrue(path.is_file())
                self.assertEqual(core.read_json(p.mods_receipt, None), receipt)
                self.app._cmd_remove_mod(p.id, path.name)
                self.assertFalse(path.exists())
                self.assertEqual(core.read_json(p.mods_receipt, None), {})

    def test_cancellation_cannot_interrupt_a_committed_mod_removal(self):
        p = self.profile
        path = self.jar(p.mods_dir / "item.jar", "item")
        core.write_json(p.mods_receipt, {"item": dict(title="Item", filename=path.name, requires=[])})
        write = core.write_json
        accepted = []

        def save(file, data):
            if file == p.mods_receipt:
                accepted.append(self.app.operation.request_cancel())
            write(file, data)

        with patch.object(core, "write_json", save):
            self.app._cmd_remove_mod(p.id, path.name)
        self.assertEqual(accepted, [False])
        self.assertFalse(path.exists())
        self.assertEqual(core.read_json(p.mods_receipt, None), {})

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

    def test_launch_defaults_are_applied_before_java_and_preserve_player_choices(self):
        options = self.profile.directory / "options.txt"
        with (patch.object(self.game, "installed_version", return_value="test"),
              patch.object(core.minecraft.command, "get_minecraft_command", return_value=["java.exe"]),
              patch.object(core.subprocess, "Popen", side_effect=lambda *a, **kw: options.read_bytes())):
            process, _, _ = self.game.launch(self.profile, "Player", 2048, {})
            self.assertEqual(process, b"lang:ru_ru\nonboardAccessibility:false\n")
            custom = b"lang:de_de\r\nonboardAccessibility:true\r\nnarrator:2\r\nmod:color:blue"
            options.write_bytes(custom)
            with patch.object(Path, "replace", side_effect=AssertionError("Unexpected rewrite")):
                self.game.launch(self.profile, "Player", 2048, {})
            self.assertEqual(options.read_bytes(), custom)

    def test_game_defaults_by_release(self):
        for version, language, welcome in (("1.10.2", "ru_RU", False), ("1.11", "ru_ru", False),
                                            ("1.19.3", "ru_ru", False), ("1.19.4", "ru_ru", True),
                                            ("26.3", "ru_ru", True)):
            with self.subTest(version=version):
                folder = self.root / version
                folder.mkdir()
                core.apply_game_defaults(core.Profile(version, "vanilla", folder))
                lines = (folder / "options.txt").read_text(encoding="utf-8").splitlines()
                self.assertEqual(lines, ["lang:" + language] + (["onboardAccessibility:false"] if welcome else []))

    def test_partial_game_options_keep_existing_bytes_and_line_endings(self):
        options = self.profile.directory / "options.txt"
        original = b"\xef\xbb\xbflang:en_us\r\nnarrator:1\r\nmod:\xff:value"
        options.write_bytes(original)
        core.apply_game_defaults(self.profile)
        core.apply_game_defaults(self.profile)
        self.assertEqual(options.read_bytes(), original + b"\r\nonboardAccessibility:false\r\n")
        options.write_bytes(b"onboardAccessibility:false\n")
        core.apply_game_defaults(self.profile)
        self.assertEqual(options.read_bytes(), b"onboardAccessibility:false\nlang:ru_ru\n")

    def test_game_defaults_preserve_original_if_replace_fails(self):
        options = self.profile.directory / "options.txt"
        original = b"maxFps:60\n"
        options.write_bytes(original)
        with patch.object(Path, "replace", side_effect=PermissionError), self.assertLogs(level="WARNING"):
            core.apply_game_defaults(self.profile)
        self.assertEqual(options.read_bytes(), original)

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

    def test_webview_failure_shows_recovery_and_log_path(self):
        with patch.object(desktop, "windll") as windows:
            desktop.webview_error(self.root)
        message = windows.user32.MessageBoxW.call_args.args[1]
        self.assertIn("WebView2 Runtime", message)
        self.assertIn(str(self.root / "launcher.log"), message)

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
        world.write_bytes(level_data("test world"))
        self.app._cmd_delete(p.id)
        self.assertNotIn(p.id, self.app.profiles)
        self.assertEqual(self.app._cmd_trash()[0]["id"], p.id)
        with self.assertRaises(core.LauncherError):
            self.app._cmd_purge_build("missing")
        self.app._cmd_restore_build(p.id)
        self.assertEqual(world.read_bytes(), level_data("test world"))
        self.app._cmd_delete(p.id)
        self.app._cmd_purge_build(p.id)
        self.assertEqual(self.app._cmd_trash(), [])

    def test_preferences_transfer_excludes_publication_consent_and_java(self):
        with tempfile.TemporaryDirectory() as external:
            path = Path(external) / "settings.json"
            self.app.settings.update(nickname="Saved", java_path="local", skin_consent="secret", theme="glass")
            self.app._cmd_export_preferences(str(path))
            document = core.read_json(path, {})
            self.assertNotIn("skin_consent", document)
            self.assertNotIn("java_path", document)
            self.app.settings.update(nickname="Other", java_path="other", theme="default")
            plan = self.app._cmd_import_preferences(str(path))
            self.assertEqual(self.app.settings["nickname"], "Other")
            self.app._cmd_commit(plan["token"])
            self.assertEqual(self.app.settings["nickname"], "Saved")
            self.assertEqual(self.app.settings["java_path"], "other")
            self.assertEqual(self.app.settings["theme"], "glass")
            del document["theme"]
            path.write_text(json.dumps(document))
            self.app._cmd_theme("inventory")
            self.app._cmd_commit(self.app._cmd_import_preferences(str(path))["token"])
            self.assertEqual(self.app.settings["theme"], "inventory")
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
        from local_mods import read_mod
        count = 1100
        for i in range(count):
            self.jar(self.profile.mods_dir / f"m{i}.jar", f"m{i}")
        first = self.app._cmd_mods(self.profile.id, lazy_icons=True)
        self.assertEqual(len(first), count)
        with patch("mod_cache.read_mod", wraps=read_mod) as parse:
            self.assertEqual(first, self.app._cmd_mods(self.profile.id, lazy_icons=True))
            parse.assert_not_called()
            changed = self.jar(self.profile.mods_dir / "m1.jar", "different", name="New title")
            (self.profile.mods_dir / "m2.jar").unlink()
            rows = self.app._cmd_mods(self.profile.id, lazy_icons=True)
            parse.assert_called_once_with(changed)
            self.assertEqual(len(rows), count - 1)
            self.assertEqual(next(row["name"] for row in rows if row["file"] == changed.name), "New title")
            self.assertEqual(rows, desktop.Desktop(self.root, None)._cmd_mods(self.profile.id, lazy_icons=True))
            parse.assert_called_once_with(changed)
