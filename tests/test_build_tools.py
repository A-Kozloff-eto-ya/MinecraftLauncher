import json
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from zipfile import ZipFile

from desktop import Desktop
from game_diagnostics import diagnose_game
from launcher_core import LauncherError
from local_mods import check_manifests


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
        (folder / "level.dat").write_bytes(b"world data")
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
        self.assertEqual((path / "level.dat").read_bytes(), b"world data")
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
        from mod_cache import inspect_mod_file
        inspect_mod_file.cache_clear()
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
        import os
        root = self.p.directory / "saves"
        for name in ("A", "B"):
            world = root / name
            world.mkdir(parents=True)
            (world / "level.dat").write_bytes(b"first")
        self.app._protect(self.p)
        manual = self.app._cmd_world_backup(self.id, "A")
        for row in self.app._cmd_backups():
            os.utime(self.app.backups.path(row["key"]), (1000000000, 1000000000))
        (root / "A/level.dat").write_bytes(b"second")
        self.app._protect(self.p)
        policy = dict(count=1, days=0, mib=0)
        self.assertEqual(self.app._cmd_retention(policy)["count"], 1)
        self.assertEqual(self.app._cmd_retention(dict(count=0, days=2, mib=0))["count"], 1)
        self.app._cmd_retention(policy, True)
        self.assertEqual(len(self.app._cmd_backups()),4)
        new = Desktop(self.root,None)
        self.assertEqual(new._cmd_retention(), policy)
        (root / "A/level.dat").write_bytes(b"third file")
        new._protect(self.p)
        remaining = new._cmd_backups()
        self.assertEqual(len(remaining),3)
        self.assertTrue(new.backups.path(manual).exists())
        self.assertEqual({r["folder"] for r in remaining},{"A","B"})
        with self.assertRaises(LauncherError):
            new._cmd_retention(dict(count=-1,days=0,mib=0), True)

    def test_cleanup_after_batch_preserves_reverted_world_and_checks_size(self):
        import os
        saves = self.p.directory / "saves"
        for name in ("A", "B"):
            (saves / name).mkdir(parents=True)
            (saves / name / "level.dat").write_bytes(os.urandom(600000))
        self.app._protect(self.p)
        backups = self.app.backups
        b = saves / "B/level.dat"
        original, mtime = b.read_bytes(), b.stat().st_mtime_ns
        b.write_bytes(b"new")
        self.app._protect(self.p)
        self.assertEqual(self.app._cmd_retention(dict(count=0, days=0, mib=1))["count"], 1)
        b.write_bytes(original)
        os.utime(b, ns=(mtime, mtime))
        (saves / "A/level.dat").write_bytes(b"changed")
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
        for data in (b"original", b"changed world"):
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
