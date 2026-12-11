import tempfile
import unittest
from pathlib import Path

from appearance import AppearanceStore, LOCAL_SOURCE_NAME, SHARED_SOURCE_NAME
from launcher_core import read_json, write_json


class SkinLoaderSourceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data_dir = Path(directory.name) / "CustomSkinLoader"
        self.config = self.data_dir / "CustomSkinLoader.json"
        self.shared = {"name": SHARED_SOURCE_NAME, "type": "CustomSkinAPI", "root": "https://example.com/csl/"}
        self.local = {"name": LOCAL_SOURCE_NAME, "type": "Legacy", "skin": "skins/{USERNAME}.png"}

    def test_creates_restricted_configuration_before_first_game_launch(self):
        AppearanceStore.update_skin_loader(self.data_dir, None, self.shared)

        self.assertEqual(read_json(self.config, None), {"loadlist": [self.shared]})
        self.assertFalse((self.data_dir / "ExtraList").exists())

    def test_restricts_existing_config_and_archives_extra_sources(self):
        mojang = {"name": "Mojang", "type": "MojangAPI"}
        original = {"loadlist": [mojang], "cacheExpiry": 45}
        write_json(self.config, original)
        extra_list = self.data_dir / "ExtraList"
        write_json(extra_list / "custom.TXT", mojang)
        write_json(extra_list / "custom.json", mojang)
        (extra_list / "note.md").write_text("note", encoding="utf-8")

        for _ in range(2):
            AppearanceStore.update_skin_loader(self.data_dir, self.local, self.shared)

        self.assertEqual(read_json(self.config, None), {"loadlist": [self.shared, self.local], "cacheExpiry": 45})
        self.assertEqual({path.name for path in extra_list.iterdir()}, {"note.md"})
        backup, = self.data_dir.glob("LauncherDisabledSources-*")
        self.assertEqual(read_json(backup / self.config.name, None), original)
        self.assertEqual(read_json(backup / "ExtraList" / "custom.TXT", None), mojang)
        self.assertEqual(read_json(backup / "ExtraList" / "custom.json", None), mojang)

    def test_does_not_remove_other_sources_from_profiles_without_shared_service(self):
        mojang = {"name": "Mojang", "type": "MojangAPI"}
        write_json(self.config, {"loadlist": [self.shared, mojang]})

        AppearanceStore.update_skin_loader(self.data_dir, self.local, None)

        self.assertEqual(read_json(self.config, None), {"loadlist": [self.local, mojang]})
