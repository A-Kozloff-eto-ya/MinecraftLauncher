import hashlib
import json
import io
import gzip
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from zipfile import ZipFile

from desktop import Desktop
from build_archives import export_build
from game_diagnostics import diagnose_game
from launcher_core import LauncherError
from local_mods import check_manifests
from operation import OperationCancelled
from world_fixture import level_data, playable_level


class BuildToolsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = Desktop(self.root, None)
        self.p = self.app.store.create(name="Pack", version="1.21.1", loader="fabric")
        self.p.mods_dir.mkdir()
        self.app._changes(self.p)
        self.id = self.p.id

    def test_backup_survives_purge_and_restores_without_overwriting(self):
        folder = self.p.directory / "saves" / "Village"
        folder.mkdir(parents=True)
        (folder / "level.dat").write_bytes(level_data())
        (folder / "session.lock").write_bytes(b"lock")
        other = self.app.store.create(name="Second", version="1.21.1", loader="fabric")
        self.app._changes(other)
        self.app._cmd_world_copy(self.id, "Village", other.id, "Copy")
        self.app._cmd_delete(self.id)
        self.app._cmd_purge_build(self.id)
        copies = self.app._cmd_backups()
        self.assertEqual(len(copies), 1)
        key = copies[0]["key"]
        with self.assertRaises(LauncherError):
            self.app._cmd_restore_world(other.id, key, "Copy")
        self.app._cmd_restore_world(other.id, key, "Restored")
        path = other.directory / "saves" / "Restored"
        self.assertEqual((path / "level.dat").read_bytes(), level_data())
        self.assertFalse((path / "session.lock").exists())
        self.app._cmd_delete_backup(key)
        self.assertEqual(self.app._cmd_backups(), [])

    def test_backup_bad_path_is_rejected(self):
        key = "a"*32
        self.app.backups.root.mkdir()
        with ZipFile(self.app.backups.path(key), "w") as archive:
            archive.writestr("world.json", json.dumps(dict.fromkeys(["profile","build","title","folder","signature","reason"], "x")))
            archive.writestr("save/../outside", "bad")
        with self.assertRaises(LauncherError):
            self.app._cmd_restore_world(self.id, key, "Restored")
        self.assertFalse((self.p.directory / "saves" / "Restored").exists())

    def make_world(self):
        world = self.p.directory / "saves" / "Village"
        (world / "region").mkdir(parents=True)
        (world / "region/r.0.0.mca").write_bytes(b"old")
        (world / "level.dat").write_bytes(level_data())
        return world

    def test_java_world_title_keeps_supplementary_characters(self):
        world = self.make_world()
        raw = gzip.decompress(level_data("abcdef"))
        (world / "level.dat").write_bytes(gzip.compress(raw.replace(b"abcdef", b"\xed\xa0\xbd\xed\xb8\x80")))
        self.assertEqual(self.app._cmd_worlds(self.id)["worlds"][0]["title"], "😀")
        self.app._cmd_world_backup(self.id, "Village")
        self.assertEqual(self.app._cmd_backups()[0]["title"], "😀")

    def test_world_data_version_takes_priority_over_display_name(self):
        world = self.make_world()
        raw = gzip.decompress(playable_level()).replace(b"1.20.1", b"1.21.1")
        (world / "level.dat").write_bytes(gzip.compress(raw))
        with patch.object(self.app.game, "world_version", return_value=3464):
            self.assertEqual(self.app._cmd_worlds(self.id)["worlds"][0]["state"], "block")
            with self.assertRaisesRegex(LauncherError, "DataVersion"):
                self.app._cmd_world_copy(self.id, "Village", self.id, "Copy")
        self.assertFalse((world.parent / "Copy").exists())

    def test_quick_play_crash_points_to_exact_archive_once(self):
        self.make_world()
        key = self.app._cmd_world_backup(self.id, "Village")
        proc = MagicMock()
        proc.poll.return_value = 1
        with (patch.object(self.app.game, "quick_play_supported", return_value=True),
              patch.object(self.app.game, "launch", return_value=(proc, None, True)) as launch,
              patch.object(self.app, "_pin", return_value=self.p)):
            self.app._cmd_play(self.id, skin_service=False, world="Village", world_mode="original")
            self.assertEqual(self.app._cmd_activity()["worldBackup"], key)
            self.assertNotIn("worldBackup", self.app._cmd_activity())
            proc.poll.return_value = 0
            self.app._cmd_play(self.id, skin_service=False, world="Village", world_mode="original")
            self.assertNotIn("worldBackup", self.app._cmd_activity())
            proc.poll.return_value = 1
            launch.return_value = (proc, None, False)
            self.app._cmd_play(self.id, skin_service=False)
            self.assertNotIn("worldBackup", self.app._cmd_activity())

    def test_quick_play_guards_original_and_launches_a_separate_world(self):
        world = self.make_world()
        (world / "level.dat").write_bytes(playable_level())  # 1.20.1 into 1.21.1
        (world.parent / "Village (копия)").mkdir()
        proc = MagicMock()
        proc.poll.return_value = 0
        with (patch.object(self.app.game, "quick_play_supported", return_value=True),
              patch.object(self.app.game, "installed_version", return_value="test"),
              patch("launcher_core.minecraft.command.get_minecraft_command", return_value=["java.exe"]) as command,
              patch("launcher_core.subprocess.Popen", return_value=proc) as launch,
              patch.object(self.app, "_pin", return_value=self.p)):
            self.assertEqual(self.app._cmd_worlds(self.id)["worlds"][0]["state"], "warn")
            with self.assertRaisesRegex(LauncherError, "оригинала"):
                self.app._cmd_play(self.id, skin_service=False, world="Village")
            launch.assert_not_called()
            self.app._cmd_play(self.id, skin_service=False, world="Village", world_mode="copy")
            copy = world.parent / command.call_args.args[2]["quickPlaySingleplayer"]
            self.assertEqual(copy.name, "Village (копия 2)")
            self.assertEqual((copy / "level.dat").read_bytes(), playable_level())
            (copy / "region/r.0.0.mca").write_bytes(b"updated")
            self.assertEqual((world / "region/r.0.0.mca").read_bytes(), b"old")
            self.app._cmd_play(self.id, skin_service=False, world="Village", world_mode="original")
            self.assertEqual(command.call_args.args[2]["quickPlaySingleplayer"], "Village")
            self.assertTrue(self.app._cmd_backups())

    def test_copy_can_cancel_install_and_retries_leave_no_duplicates(self):
        world = self.make_world()
        def cancel(*args, **kwargs):
            self.assertTrue(self.app.operation.request_cancel())
            raise LauncherError("Offline")

        with (patch.object(self.app.game, "quick_play_supported", return_value=True),
              patch.object(self.app, "_pin", return_value=self.p),
              patch.object(self.app.game, "installed_version", return_value=None),
              patch.object(self.app.game, "install", side_effect=cancel) as install):
            with self.assertRaises(OperationCancelled):
                self.app._cmd_play(self.id, False, "Village", "copy")
            install.side_effect = LauncherError("Offline")
            for _ in range(2):
                with self.assertRaisesRegex(LauncherError, "Offline"):
                    self.app._cmd_play(self.id, False, "Village", "copy")
            self.assertEqual(list(world.parent.iterdir()), [world])

    def test_java_failure_rolls_back_only_an_untouched_copy(self):
        world = self.make_world()
        copy = world.parent / "Village (копия)"
        def fail(*args, **kwargs):
            self.assertTrue((copy / "level.dat").exists())
            if changed:
                (copy / "region/r.0.0.mca").write_bytes(b"new")
            raise OSError("Java failed")

        with (patch.object(self.app.game, "quick_play_supported", return_value=True),
              patch.object(self.app, "_pin", return_value=self.p),
              patch.object(self.app.game, "installed_version", return_value="test"),
              patch("launcher_core.minecraft.command.get_minecraft_command", return_value=["java.exe"]),
              patch("launcher_core.subprocess.Popen", side_effect=fail)):
            for changed in (False, True):
                with self.assertRaisesRegex(OSError, "Java failed"):
                    self.app._cmd_play(self.id, False, "Village", "copy")
                self.assertEqual(copy.exists(), changed)
        self.assertEqual((copy / "region/r.0.0.mca").read_bytes(), b"new")
        self.assertEqual((world / "region/r.0.0.mca").read_bytes(), b"old")

    def test_damaged_world_offers_only_verified_backups_from_its_own_profile(self):
        world = self.make_world()
        good = self.app._cmd_world_backup(self.id, "Village")
        (world / "level.dat").write_bytes(b"truncated")
        # A previous launcher may already have archived the broken save.
        bad = self.app._cmd_world_backup(self.id, "Village")
        other = self.app.store.create(name="Second", version="1.21.1", loader="vanilla")
        self.app._changes(other)
        path = other.directory / "saves/Village"
        path.mkdir(parents=True)
        (path / "level.dat").write_bytes(level_data())
        foreign = self.app._cmd_world_backup(other.id, "Village")
        with (patch.object(self.app.game, "quick_play_supported", return_value=True),
              patch.object(self.app.game, "launch") as launch,
              patch.object(self.app, "_pin", return_value=self.p)):
            for mode in (None, "copy", "original"):
                with self.assertRaisesRegex(LauncherError, "level.dat"):
                    self.app._cmd_play(self.id, skin_service=False, world="Village", world_mode=mode)
            launch.assert_not_called()
        for preferred in (bad, foreign):
            recovered = self.app._cmd_world_recovery(self.id, "Village", preferred)
            self.assertTrue(recovered["fallback"])
            self.assertEqual(recovered["key"], good)
        (world / "level.dat").rename(world / "level.dat_old")
        self.assertTrue(self.app._cmd_worlds(self.id)["worlds"][0]["damaged"])
        self.app.backups.path(good).write_bytes(b"broken zip")
        with self.assertRaisesRegex(LauncherError, "исправной"):
            self.app._cmd_world_recovery(self.id, "Village", bad)
        self.assertEqual((world / "level.dat_old").read_bytes(), b"truncated")

    def test_recovery_prefers_exact_prelaunch_archive_even_if_there_is_a_newer_one(self):
        world = self.make_world()
        first = self.app._cmd_world_backup(self.id, "Village")
        os.utime(self.app.backups.path(first), (1000000000, 1000000000))
        (world / "level.dat").write_bytes(level_data("next"))
        second = self.app._cmd_world_backup(self.id, "Village")
        self.assertEqual(self.app._cmd_world_recovery(self.id, "Village", first)["key"], first)
        self.assertEqual(self.app._cmd_world_recovery(self.id, "Village")["key"], second)

    def test_bad_level_never_replaces_good_backup_or_restores_as_healthy(self):
        world = self.make_world()
        backups = self.app.backups
        backups.policy = dict(count=1, days=0, mib=0)
        self.app._protect(self.p)
        good = backups.path(backups.list()[0]["key"])
        os.utime(good, (1000000000, 1000000000))
        for data in (b"", gzip.compress(b"\x0a\x00\x00\x00"), level_data()[:-4], b"bad gzip"):
            with self.subTest(data=data[:8]):
                (world / "level.dat").write_bytes(data)
                self.app._protect(self.p)
                self.assertTrue(good.is_file())
                self.assertEqual(backups.candidates(backups.policy), [])
                with self.assertRaisesRegex(LauncherError, "level.dat"):
                    self.app._cmd_restore_world(self.id, backups.list()[0]["key"], "Restored")
                self.assertFalse((world.parent / "Restored").exists())
        self.app._cmd_restore_world(self.id, good.stem, "Good")
        self.assertEqual((world.parent / "Good/level.dat").read_bytes(), level_data())

    def test_purge_keeps_incomplete_world_recoverable_in_trash(self):
        world = self.make_world()
        (world / "level.dat").rename(world / "level.dat_old")
        self.app._cmd_delete(self.id)
        with self.assertRaisesRegex(LauncherError, "level.dat"):
            self.app._cmd_purge_build(self.id)
        self.app._cmd_restore_build(self.id)
        self.assertEqual((world / "level.dat_old").read_bytes(), level_data())
        self.assertEqual((world / "region/r.0.0.mca").read_bytes(), b"old")
        (world / "level.dat").touch()
        self.app._cmd_delete(self.id)
        with self.assertRaisesRegex(LauncherError, "level.dat"):
            self.app._cmd_purge_build(self.id)
        self.assertIn(self.id, self.app.store.deleted_profiles())

    def test_same_size_and_mtime_do_not_hide_changes_even_in_trash(self):
        world = self.make_world()
        region = world / "region/r.0.0.mca"
        self.app._protect(self.p)
        stamp = region.stat().st_mtime_ns
        region.write_bytes(b"two")
        os.utime(region, ns=(stamp, stamp))
        self.app._cmd_delete(self.id)
        self.assertEqual(len(self.app._cmd_backups()), 2)
        trash = self.app.store.deleted_profiles()[self.id].directory
        region = trash / region.relative_to(self.p.directory)
        region.write_bytes(b"new")
        os.utime(region, ns=(stamp, stamp))
        self.app._cmd_purge_build(self.id)
        contents = []
        for row in self.app._cmd_backups():
            with ZipFile(self.app.backups.path(row["key"])) as archive:
                contents.append(archive.read("save/region/r.0.0.mca"))
        self.assertCountEqual(contents, [b"old", b"two", b"new"])

    def test_failed_zip_verification_stops_purge(self):
        self.make_world()
        self.app._cmd_delete(self.id)
        with patch("world_backups.matches_world", return_value=False), self.assertRaises(LauncherError):
            self.app._cmd_purge_build(self.id)
        self.assertIn(self.id, self.app.store.deleted_profiles())
        self.assertEqual(len(self.app._cmd_backups()), 1)

    def test_verify_detects_damaged_region_and_protects_older_copy(self):
        world = self.make_world()
        self.app._protect(self.p)
        backups = self.app.backups
        previous = backups.path(backups.list()[0]["key"])
        os.utime(previous, (1000000000, 1000000000))
        (world / "level.dat").write_bytes(level_data("next"))
        self.app._protect(self.p)
        key = backups.list()[0]["key"]
        self.app._cmd_verify_backup(key)
        path = backups.path(key)
        with ZipFile(path) as archive:
            data = [(item.filename, archive.read(item)) for item in archive.infolist()]
        with ZipFile(path, "w") as archive:
            for name, content in data:
                archive.writestr(name, b"region-payload" if name.endswith(".mca") else content)
        raw = path.read_bytes()
        self.assertIn(b"region-payload", raw)
        path.write_bytes(raw.replace(b"region-payload", b"broken-payload"))
        with self.assertRaises(LauncherError):
            self.app._cmd_verify_backup(key)
        self.assertEqual(self.app._cmd_world_recovery(self.id, "Village", key)["key"], previous.stem)
        backups.policy = dict(count=1, days=0, mib=0)
        backups.prune()
        self.assertTrue(previous.exists())

    def test_repacked_archive_missing_region_cannot_displace_complete_copy(self):
        world = self.make_world()
        backups = self.app.backups
        self.app._protect(self.p)
        previous = backups.path(backups.list()[0]["key"])
        os.utime(previous, (1000000000, 1000000000))
        (world / "level.dat").write_bytes(level_data("next"))
        self.app._protect(self.p)
        key = backups.list()[0]["key"]
        path = backups.path(key)
        with ZipFile(path) as archive:
            data = {n: archive.read(n) for n in archive.namelist()}
        for region in (None, b"new"):
            with ZipFile(path, "w") as archive:
                for name, content in data.items():
                    if not name.endswith(".mca"):
                        archive.writestr(name, content)
                    elif region:
                        archive.writestr(name, region)
            with self.assertRaisesRegex(LauncherError, "Состав"):
                self.app._cmd_verify_backup(key)
            with self.assertRaisesRegex(LauncherError, "Состав"):
                self.app._cmd_restore_world(self.id, key, "Restored")
            self.assertFalse((world.parent / "Restored").exists())
            self.assertEqual(self.app._cmd_world_recovery(self.id, "Village", key)["key"], previous.stem)
            backups.policy = dict(count=1, days=0, mib=0)
            backups.prune()
            self.assertTrue(previous.exists())

        meta = json.loads(data["world.json"])
        meta.pop("contentIndex")
        data["world.json"] = json.dumps(meta)
        with ZipFile(path, "w") as archive:
            for name, content in data.items():
                archive.writestr(name, content)
        self.app._cmd_restore_world(self.id, key, "Legacy")
        self.assertEqual((world.parent / "Legacy/region/r.0.0.mca").read_bytes(), b"old")
        backups.prune()
        self.assertTrue(previous.exists())

    def test_manual_backup_closes_cancellation_window_before_publishing(self):
        self.make_world()
        rename = Path.rename
        accepted = []

        def finish(path, destination):
            if path.name == "backup.zip":
                accepted.append(self.app.operation.request_cancel())
            return rename(path, destination)

        with patch.object(Path, "rename", finish):
            key = self.app._cmd_world_backup(self.id, "Village")
        self.assertEqual(accepted, [False])
        self.app._cmd_verify_backup(key)

    def test_verify_does_not_accept_world_fields_nested_in_an_unrelated_list(self):
        world = self.make_world()
        nested = b"\x0a\x00\x00\x09\x00\x04List\x0a\x00\x00\x00\x01"
        (world / "level.dat").write_bytes(gzip.compress(nested + gzip.decompress(level_data())[3:] + b"\x00"))
        key = self.app._cmd_world_backup(self.id, "Village")
        with self.assertRaisesRegex(LauncherError, "level.dat"):
            self.app._cmd_verify_backup(key)

    def test_directory_error_aborts_export_and_both_copy_paths(self):
        world = self.make_world()
        archive = self.root / "backup.zip"
        archive.write_bytes(b"previous")
        scan = os.scandir

        def denied(path):
            if str(path) == str(world / "region"):
                raise PermissionError(13, "access denied", str(path))
            return scan(path)

        with patch("os.scandir", side_effect=denied):
            with self.assertRaisesRegex(LauncherError, "region"):
                export_build(self.p, archive, True, lambda _: None)
            with self.assertRaisesRegex(LauncherError, "region"):
                self.app._cmd_copy(self.id, "Copy", True)
            with self.assertRaisesRegex(LauncherError, "region"):
                self.app._cmd_world_copy(self.id, "Village", self.id, "Other")
        self.assertEqual(archive.read_bytes(), b"previous")
        self.assertEqual(list(self.app.store.root.iterdir()), [self.p.directory])
        self.assertFalse((world.parent / "Other").exists())
        self.assertFalse(list(self.root.glob(".build-export-*")))

    def test_stats_and_java_survive_restart(self):
        exe = self.root / "java.exe"
        exe.touch()
        self.app._cmd_build_java(self.id, str(exe))
        self.app.game.last_launch = {"profile": self.id, "java":str(exe), "loader":"fabric"}
        with patch("desktop_tools.time.monotonic", side_effect=[10, 70]):
            self.app._track(self.id, start=True)
            self.app._track(self.id, start=False)
        reopened = Desktop(self.root, None)
        self.assertEqual(reopened._cmd_statistics()[0]["seconds"], 60)
        self.assertEqual(reopened._java(self.p), str(exe))
        self.assertEqual(reopened._profile_view(self.p)["lastLaunch"]["java"], str(exe))
        reopened._cmd_build_java(self.id)
        self.assertEqual(reopened._java(self.p), "")

    def test_diagnostics(self):
        for name in ("logs/latest.log", "crash-reports/crash-client.txt"):
            path = self.p.directory / name
            path.parent.mkdir()
            path.write_text("MixinApplyError from mod example", encoding="utf-8")
            (self.p.directory / "stdout.log").touch()
            self.assertIn("example", diagnose_game(self.p.directory,"")["advice"])
            path.unlink()

    def test_large_mod_list_defers_local_icons_and_limits_batches(self):
        from PIL import Image
        from mod_cache import image_data
        icon = io.BytesIO()
        Image.new("RGB", (16, 16), "blue").save(icon, "PNG")
        for i in range(101):
            with ZipFile(self.p.mods_dir / f"demo{i}.jar", "w") as archive:
                archive.writestr("fabric.mod.json", json.dumps(dict(
                    id=f"demo{i}", version="1", schemaVersion=1, icon="icon.png")))
                archive.writestr("icon.png", icon.getvalue())
        with patch("desktop_mods.image_data", wraps=image_data) as encode:
            self.assertEqual(self.app._cmd_mods(self.id, catalog_only=True), [])
            rows = self.app._cmd_mods(self.id, lazy_icons=True)
            self.assertEqual(len(rows), 101)
            self.assertTrue(all(row["lazyIcon"] and not row["icon"] for row in rows))
            encode.assert_not_called()
            icons = self.app._cmd_mod_icons(self.id, ["demo100.jar", "missing.jar"])
            self.assertEqual(list(icons), ["demo100.jar"])
            self.assertTrue(icons["demo100.jar"].startswith("data:image/png;base64,"))
            encode.assert_called_once()
            with self.assertRaises(LauncherError):
                self.app._cmd_mod_icons(self.id, [row["file"] for row in rows[:25]])

    def test_nested_fabric_and_disk_cache(self):
        def mod(key, **params):
            return json.dumps(dict(schemaVersion=1, id=key, version="1.0", **params))
        stream = io.BytesIO()
        with ZipFile(stream, "w") as archive:
            archive.writestr("fabric.mod.json", mod("internal"))
        path = self.p.mods_dir / "host.jar"
        with ZipFile(path, "w") as archive:
            archive.writestr("fabric.mod.json", mod("host", jars=[{"file":"lib.jar"}], depends={"internal":"*"}))
            archive.writestr("lib.jar", stream.getvalue())
        self.assertEqual(check_manifests(self.p, {path.name:path}, preview=True, scan=True), {})
        first = self.app._cmd_mods(self.id)
        reopened = Desktop(self.root, None)
        with patch("mod_cache.read_mod", side_effect=AssertionError):
            self.assertEqual(first, reopened._cmd_mods(self.id))

    def test_forge_required_dependency_range_and_side(self):
        from dataclasses import replace
        for loader in ("forge","neoforge"):
            p = replace(self.p, loader=loader)
            name = "META-INF/" + ("neoforge." if loader == "neoforge" else "") + "mods.toml"
            def jar(key, version="1.0", extra=""):
                path = self.root / (key+".jar")
                with ZipFile(path, "w") as archive:
                    archive.writestr(name, f'[[mods]]\nmodId="{key}"\nversion="{version}"\n'+extra)
                return path
            host = jar("host", extra='[[dependencies.host]]\nmodId="lib"\nmandatory=true\ntype="required"\nversionRange="[2,)"\n')
            def check(*paths):
                return check_manifests(p,{f.name:f for f in paths},preview=False)
            with self.assertRaises(LauncherError):
                check(host)
            with self.assertRaises(LauncherError):
                check(host, jar("lib"))
            check(host, jar("lib","2.1"))
            host.replace(p.mods_dir / "host.jar")
            (self.root / "lib.jar").replace(p.mods_dir / "lib.jar")
            with self.assertRaisesRegex(LauncherError, "lib"):
                self.app.api.remove(p, "lib.jar")
            changes, plan = self.app.api.plan_toggle(p, "lib.jar")
            with self.assertRaisesRegex(LauncherError, "lib"):
                self.app.api.toggle(p, changes, plan, lambda _: None)
            (p.mods_dir / "host.jar").rename(p.mods_dir / "host.jar.disabled")
            self.app.api.remove(p, "lib.jar")
            changes, plan = self.app.api.plan_toggle(p, "host.jar.disabled")
            with self.assertRaisesRegex(LauncherError, "lib"):
                self.app.api.toggle(p, changes, plan, lambda _: None)
            (p.mods_dir / "host.jar.disabled").unlink()

    def test_catalog_search_filters_and_paging(self):
        for kind, category in (("mod", "game-mechanics"), ("modpack", "quests"),
                               ("shader", "shadows"), ("resourcepack", "512x+")):
            with self.subTest(kind=kind), patch("launcher_core.fetch_json") as fetch:
                def page(*args, **kwargs):
                    self.assertIn(kind, self.app.searches)
                    return {"hits": [{"project_id": "test", "display_categories": [category]}], "total_hits": 23}
                fetch.side_effect = page
                result = self.app._cmd_search(None if kind == "modpack" else self.id, query=" abc ", kind=kind,
                                              offset=20, category=category, sort="updated", request=kind)
                self.assertFalse(self.app.searches)
                params = fetch.call_args.kwargs
                self.assertEqual((params["limit"], params["offset"], params["index"], params["query"]),
                                 (20, 20, "updated", "abc"))
                facets = json.loads(params["facets"])
                self.assertIn(["project_type:" + kind], facets)
                self.assertIn(["categories:" + category], facets)
                self.assertEqual(["versions:1.21.1"] in facets, kind != "modpack")
                self.assertEqual(["categories:fabric"] in facets, kind == "mod")
                self.assertEqual(result["hits"][0]["display_categories"], [category])
                self.assertEqual(result["total_hits"], 23)
                self.assertEqual(result["installed"], [])

    def test_catalog_rejects_bad_filters(self):
        for args in ({"kind": "other"}, {"kind": "shader", "category": "wrong:filter"},
                     {"kind": "resourcepack", "sort": "bad"}):
            with self.assertRaises(LauncherError):
                self.app._cmd_search(self.id, request="bad", **args)
            self.assertFalse(self.app.searches)

    def test_packs_download_confirm_and_check_destination(self):
        def download(file, path):
            with ZipFile(path,"w") as archive:
                archive.writestr("pack.mcmeta", "{}")
        for kind, directory in (("resourcepack","resourcepacks"),("shader","shaderpacks")):
            info = dict(project_type=kind, id="demo", title="Test")
            versions = [dict(date_published="2026",version_type="release", project_id="demo",
                         version_number="1.0",game_versions=["1.21.1"],files=[dict(filename="pack.zip",size=128)])]
            target = self.p.directory / directory / "pack.zip"
            with patch("desktop_catalog.fetch_json",side_effect=[info,versions,info,versions]),patch.object(self.app.api,"download",download):
                plan = self.app._cmd_pack_plan(kind,"demo",self.id)
                self.assertFalse(target.exists())
                self.app._cmd_commit(plan["token"])
                self.assertTrue(target.is_file())
                plan = self.app._cmd_pack_plan(kind,"demo",self.id)
                with self.assertRaises(LauncherError):
                    self.app._cmd_commit(plan["token"])

    def test_already_installed_mod_returns_current_status_even_if_disabled(self):
        (self.p.mods_dir / "demo.jar.disabled").touch()
        self.p.mods_receipt.write_text(json.dumps({"demo": {"filename": "demo.jar", "version": "1"}}))
        with patch.object(self.app.api, "download") as download:
            result = self.app._cmd_install(self.id, "demo", "Demo")
            self.assertEqual(result, {"existing": True, "installed": ["demo"], "modCount": 0})
            self.assertIsNone(self.app.pending)
            download.assert_not_called()

    def test_pack_status_follows_build_kind_and_verified_zip(self):
        blob = io.BytesIO()
        with ZipFile(blob, "w") as archive:
            archive.writestr("pack.mcmeta", "{}")
        payload = blob.getvalue()
        file = dict(filename="Pack.zip", size=len(payload), hashes={"sha512": hashlib.sha512(payload).hexdigest()})
        version = dict(date_published="2026", version_type="release", project_id="demo",
                       version_number="1.0", game_versions=[self.p.version], files=[file])
        info = dict(project_type="shader", id="demo", title="Demo")
        other = self.app.store.create(name="Other", version=self.p.version, loader="vanilla")
        self.app._changes(other)

        def search(identifier, kind="shader"):
            with patch.object(self.app.api, "search_projects", return_value={"hits": [], "total_hits": 0}):
                return self.app._cmd_search(identifier, kind=kind)["installed"]

        with (patch("desktop_catalog.fetch_json", side_effect=[info, [version]] * 3),
              patch.object(self.app.api, "download", side_effect=lambda _, path: path.write_bytes(payload)) as download):
            plan = self.app._cmd_pack_plan("shader", "demo", self.id)
            self.app._cmd_cancel(plan["token"])
            self.assertEqual(search(self.id), [])
            plan = self.app._cmd_pack_plan("shader", "demo", self.id)
            self.app._cmd_commit(plan["token"])
            self.assertEqual(search(self.id), ["demo"])
            self.assertEqual(search(self.id, "resourcepack"), [])
            self.assertEqual(search(other.id), [])
            copy = self.app._cmd_copy(self.id, "Copy", False)
            self.assertEqual(search(copy), ["demo"])
            target = self.p.directory / "shaderpacks" / file["filename"]
            target.write_bytes(b"x" * len(payload))
            self.assertEqual(search(self.id), [])
            target.unlink()
            self.assertEqual(search(self.id), [])
            self.assertEqual(search(copy), ["demo"])
            # A ZIP installed before the launcher started saving pack metadata.
            legacy = other.directory / "shaderpacks" / file["filename"]
            legacy.parent.mkdir()
            legacy.write_bytes(payload)
            self.assertTrue(self.app._cmd_pack_plan("shader", "demo", other.id)["existing"])
            self.assertEqual(search(other.id), ["demo"])
            download.assert_called_once()

    def test_catalog_automatically_links_local_packs_and_remembers_them(self):
        receipt = self.p.directory / ".launcher-packs.json"
        for kind, directory in (("resourcepack", "resourcepacks"), ("shader", "shaderpacks")):
            folder = self.p.directory / directory
            folder.mkdir()
            local = folder / "Мой набор.ZIP"
            with ZipFile(local, "w") as archive:
                archive.writestr("data", kind)
            payload = local.read_bytes()
            digest = hashlib.sha512(payload).hexdigest()
            version = {"project_id": kind, "files": [{"filename": "original.zip", "hashes": {"sha512": digest}}]}
            (folder / "broken.zip").write_bytes(b"not an archive")
            (folder / "ignored.txt").write_bytes(payload)
            page = {"hits": [{"project_id": kind}], "total_hits": 1}
            with (patch.object(self.app.api, "search_projects", return_value=page),
                  patch.object(self.app.api, "versions_by_hash", return_value={digest: version}) as lookup,
                  patch.object(self.app.api, "download") as download):
                result = self.app._cmd_search(self.id, kind=kind, request=kind)
                self.assertEqual(result["installed"], [kind])
                self.assertEqual(json.loads(receipt.read_text("utf-8"))[kind][kind],
                                 {"filename": local.name, "sha512": digest})
                self.assertEqual(local.read_bytes(), payload)
                self.app.pack_projects.clear()
                renamed = local.rename(folder / "renamed.zip")
                self.assertEqual(self.app._cmd_search(self.id, kind=kind)["installed"], [kind])
                self.assertEqual(json.loads(receipt.read_text("utf-8"))[kind][kind]["filename"], renamed.name)
                renamed.unlink()
                self.assertEqual(self.app._cmd_search(self.id, kind=kind)["installed"], [])
                lookup.assert_called_once_with([digest])
                download.assert_not_called()
        self.assertEqual(set(json.loads(receipt.read_text("utf-8"))), {"shader", "resourcepack"})

    def test_pack_lookup_retries_network_errors_and_ignores_unverified_matches(self):
        folder = self.p.directory / "shaderpacks"
        folder.mkdir()
        digests = []
        for name in ("known", "new", "wrong", "unknown"):
            path = folder / (name + ".zip")
            with ZipFile(path, "w") as archive:
                archive.writestr("data", name)
            digests.append(hashlib.sha512(path.read_bytes()).hexdigest())
        receipt = self.p.directory / ".launcher-packs.json"
        receipt.write_text(json.dumps({"shader": {"old": {"filename": "known.zip", "sha512": digests[0]}}}))
        info = {"project_id": "project", "files": [{"filename": "pack.zip", "hashes": {"sha512": digests[1]}}]}
        wrong = dict(info, project_id="wrong")
        with (patch.object(self.app.api, "search_projects", return_value={"hits": [], "total_hits": 0}),
              patch.object(self.app.api, "versions_by_hash",
                           side_effect=[LauncherError("offline"), {digests[1]: info, digests[2]: wrong}]) as lookup):
            self.assertEqual(self.app._cmd_search(self.id, kind="shader")["installed"], ["old"])
            for offset in (0, 20):
                self.assertCountEqual(self.app._cmd_search(self.id, kind="shader", offset=offset)["installed"],
                                      ["old", "project"])
            self.assertEqual(lookup.call_count, 2)
            self.assertCountEqual(lookup.call_args.args[0], digests[1:])
            self.assertEqual(set(json.loads(receipt.read_text("utf-8"))["shader"]), {"old", "project"})

    def test_pack_search_cannot_register_a_changed_file_or_cancelled_lookup(self):
        folder = self.p.directory / "resourcepacks"
        folder.mkdir()
        path = folder / "pack.zip"
        with ZipFile(path, "w") as archive:
            archive.writestr("pack.mcmeta", "{}")
        def lookup(digests):
            if cancel:
                self.app._cmd_cancel_search("request")
            else:
                path.unlink()
            return {digests[0]: {"project_id": "demo", "files": [{"filename": "pack.zip",
                                                                  "hashes": {"sha512": digests[0]}}]}}
        with (patch.object(self.app.api, "search_projects", return_value={"hits": [], "total_hits": 0}),
              patch.object(self.app.api, "versions_by_hash", side_effect=lookup)):
            cancel = True
            with self.assertRaises(OperationCancelled):
                self.app._cmd_search(self.id, kind="resourcepack", request="request")
            cancel = False
            self.assertEqual(self.app._cmd_search(self.id, kind="resourcepack")["installed"], [])
            self.assertFalse((self.p.directory / ".launcher-packs.json").exists())

    def test_download_progress_and_installer_cancel(self):
        import subprocess
        from game_io import InstallerProcess
        from operation import Operation, OperationCancelled, operation_context, transfer
        op = Operation()
        with operation_context(op):
            with transfer("test.jar", 16) as received:
                received(8)
                self.assertEqual(op.transfers()["files"][0]["bytes"], 8)
                received(8)
            self.assertEqual(op.transfers(), dict(bytes=16, completed=1, files=[]))
            process = MagicMock()
            process.poll.return_value = None
            def wait(timeout=None):
                if timeout:
                    op.request_cancel()
                    raise subprocess.TimeoutExpired("installer", timeout)
                return b"", b""
            process.communicate.side_effect = wait
            with patch("game_io.subprocess.Popen") as popen:
                popen.return_value.__enter__.return_value = process
                with self.assertRaises(OperationCancelled):
                    InstallerProcess.run(["fixture"], check=True)
            process.terminate.assert_called_once()

    def test_modpack_two_confirmations(self):
        def download(file, path):
            with ZipFile(path,"w") as archive:
                archive.writestr("modrinth.index.json", json.dumps({
                    "formatVersion":1,"game":"minecraft","name":"Small",
                    "dependencies":{"minecraft":"1.21.1","fabric-loader":"0.16.0"},"files":[]}))
                archive.writestr("overrides/options.txt", "test")
        info = dict(project_type="modpack", id="demo", title="Test")
        versions = [dict(date_published="2026",version_type="release", project_id="demo",
                         version_number="1.0",game_versions=["1.21.1"],loaders=["fabric"],
                         files=[dict(filename="pack.mrpack",size=128)])]
        with patch("desktop_catalog.fetch_json",side_effect=[info,versions]),patch.object(self.app.api,"download",download):
            first = self.app._cmd_pack_plan("modpack","demo")
            plan = self.app._cmd_commit(first["token"])
            self.assertEqual(len(self.app.profiles),1)
            key = self.app._cmd_commit(plan["token"],{"name":"New"})
            self.assertEqual((self.app.profiles[key].directory/"options.txt").read_text(),"test")
            self.assertFalse(list(self.root.glob(".launcher-pack-*")))

    def test_backup_cleanup_keeps_manual_and_last_automatic_per_world(self):
        root = self.p.directory / "saves"
        for name in ("A", "B"):
            world = root / name
            world.mkdir(parents=True)
            (world / "level.dat").write_bytes(level_data("first"))
        self.app._protect(self.p)
        manual = self.app._cmd_world_backup(self.id, "A")
        for row in self.app._cmd_backups():
            os.utime(self.app.backups.path(row["key"]), (1000000000, 1000000000))
        (root / "A/level.dat").write_bytes(level_data("second"))
        self.app._protect(self.p)
        policy = dict(count=1, days=0, mib=0)
        self.assertEqual(self.app._cmd_retention(policy)["count"], 1)
        self.assertEqual(self.app._cmd_retention(dict(count=0, days=2, mib=0))["count"], 1)
        self.app._cmd_retention(policy, True)
        self.assertEqual(len(self.app._cmd_backups()),4)
        new = Desktop(self.root,None)
        self.assertEqual(new._cmd_retention(), policy)
        (root / "A/level.dat").write_bytes(level_data("third file"))
        new._protect(self.p)
        remaining = new._cmd_backups()
        self.assertEqual(len(remaining),3)
        self.assertTrue(new.backups.path(manual).exists())
        self.assertEqual({r["folder"] for r in remaining},{"A","B"})
        with self.assertRaises(LauncherError):
            new._cmd_retention(dict(count=-1,days=0,mib=0), True)

    def test_cleanup_after_batch_preserves_reverted_world_and_checks_size(self):
        saves = self.p.directory / "saves"
        for name in ("A", "B"):
            (saves / name).mkdir(parents=True)
            (saves / name / "level.dat").write_bytes(level_data(name, os.urandom(600000)))
        self.app._protect(self.p)
        backups = self.app.backups
        b = saves / "B/level.dat"
        original, mtime = b.read_bytes(), b.stat().st_mtime_ns
        b.write_bytes(level_data("new"))
        self.app._protect(self.p)
        self.assertEqual(self.app._cmd_retention(dict(count=0, days=0, mib=1))["count"], 1)
        b.write_bytes(original)
        os.utime(b, ns=(mtime, mtime))
        (saves / "A/level.dat").write_bytes(level_data("changed"))
        backups.policy = dict(count=1, days=0, mib=0)
        with patch.object(backups, "prune", wraps=backups.prune) as prune:
            self.app._protect(self.p)
            prune.assert_called_once()
        rows = backups.list()
        self.assertEqual(len(rows), 2)
        key = next(row["key"] for row in rows if row["folder"] == "B")
        with ZipFile(backups.path(key)) as archive:
            self.assertEqual(archive.read("save/level.dat"), original)

    def test_invalid_newest_copy_never_evicts_previous(self):
        world = self.p.directory / "saves/A"
        world.mkdir(parents=True)
        for data in (level_data("original"), level_data("changed world")):
            (world / "level.dat").write_bytes(data)
            self.app._protect(self.p)
        backups = self.app.backups
        path = backups.path(backups.list()[0]["key"])
        with ZipFile(path) as archive:
            index = archive.read("world.json")
        with ZipFile(path, "w") as archive:
            archive.writestr("world.json", index)
        self.assertEqual(backups.candidates(dict(count=1, days=0, mib=0)), [])

    def test_neoforge_26_uses_maven_mapping(self):
        from dataclasses import replace
        p = replace(self.p,loader="neoforge",version="26.3",loader_version="26.3.0.119")
        java = self.root / "java.exe"
        java.touch()
        game = self.app.game
        with patch("launcher_core.minecraft.install.install_minecraft_version"), \
                patch.object(game, "neoforge_versions", return_value={"26.3": ["26.3.0.119"]}), \
                patch("minecraft_launcher_lib.mod_loader._neoforge.Neoforge.install") as install:
            self.assertEqual(game.install(p,self.app._callbacks(),java_path=str(java)), "neoforge-26.3.0.119")
            self.assertEqual(install.call_args.args[0], "26.3")
            with self.assertRaises(LauncherError):
                game.install(replace(p, loader_version="21.1.1"),self.app._callbacks(),java_path=str(java))
            install.assert_called_once()
