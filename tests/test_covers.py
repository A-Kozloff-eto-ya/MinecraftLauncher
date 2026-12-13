import base64
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch, MagicMock

from PIL import Image

from desktop import Desktop
from desktop_covers import Covers, gallery_cover
from launcher_core import LauncherError


def decode(uri):
    return Image.open(BytesIO(base64.b64decode(uri.split(",")[1])))


class CoverTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = Desktop(self.root, None)
        self.p = self.app.store.create(name="Pack", version="1.21.1", loader="fabric")
        self.key = self.app._changes(self.p)
        self.shots = self.p.directory / "screenshots"
        self.shots.mkdir()
        for name, color in [("дом.png", "red"), ("закат.jpg", "yellow"), ("снег.webp", "blue")]:
            Image.new("RGB", (192, 128), color).save(self.shots / name)

    def test_home_metadata_and_profile_avatar(self):
        self.p.mods_dir.mkdir(exist_ok=True)
        for filename in ("first.jar", "second.JAR", "off.jar.disabled", "notes.txt"):
            (self.p.mods_dir / filename).touch()
        self.app.stats[self.key] = {"date": 1750000000}
        skin = self.app.appearance.texture_path("skin")
        skin.parent.mkdir(exist_ok=True, parents=True)
        image = Image.new("RGBA", (64, 64))
        image.paste("blue", (8, 8, 16, 16))
        image.paste("red", (40, 8, 44, 12))
        image.save(skin)
        data = self.app._cmd_snapshot()
        self.assertEqual(data["profiles"][0]["modCount"], 2)
        self.assertEqual(data["profiles"][0]["lastPlayed"], 1750000000)
        face = decode(data["face"])
        self.assertEqual(face.getpixel((1, 1))[:3], (255, 0, 0))
        self.assertEqual(face.getpixel((6, 6))[:3], (0, 0, 255))

    def test_artwork_is_offline_and_copied_with_profile(self):
        source = self.shots / "дом.png"
        self.app._cmd_cover_save(self.key, {"mode": "custom", "x": 0, "zoom": 160, "accent": "#fa62b3"},
                                 path=str(source), icon=str(self.shots / "снег.webp"))
        source.unlink()
        self.assertEqual(decode(self.app._cmd_cover_image(self.key, "banner")).size, (1600, 600))
        self.assertEqual(decode(self.app._cmd_cover_image(self.key, "card")).size, (480, 240))
        other = self.app._cmd_copy(self.key, "Copy", False)
        new = Desktop(self.root, None)
        for profile in (self.key, other):
            summary = Covers(new.profiles[profile]).summary()
            self.assertEqual(summary["zoom"], 160)
            self.assertEqual(summary["accent"], "#fa62b3")
            self.assertEqual(decode(summary["icon"]).size, (96, 96))
            self.assertTrue(new._cmd_cover_image(profile, "card"))
        new._cmd_cover_save(self.key, {"mode": "auto"}, icon="")
        self.assertFalse(Covers(self.p).assets)
        self.assertIsNone(new._cmd_cover_image(self.key, "card"))

    def test_slides_random_latest_and_deleted_files(self):
        import os
        for i, name in enumerate(["дом.png", "закат.jpg", "снег.webp"]):
            os.utime(self.shots / name, (1000000000 + i, 1000000000 + i))
        cmd = self.app._cmd_cover_image
        self.app._cmd_cover_save(self.key, {"mode": "random"})
        first = cmd(self.key, "card")
        self.assertEqual(first, cmd(self.key, "card"))
        self.app._cmd_cover_save(self.key, {"mode": "latest"})
        self.assertGreater(decode(cmd(self.key, "card")).getpixel((0, 0))[2], 220)
        self.app._cmd_cover_save(self.key, {"mode": "slides", "favorites": ["дом.png", "снег.webp"]})
        self.assertNotEqual(cmd(self.key, "card", 0), cmd(self.key, "card", 1))
        (self.shots / "дом.png").unlink()
        self.assertEqual(cmd(self.key, "card", 0), cmd(self.key, "card", 1))
        (self.shots / "снег.webp").unlink()
        self.assertIsNone(cmd(self.key, "card"))
        self.assertEqual(self.app._cmd_cover_shots(self.key), ["закат.jpg"])

    def test_bad_image_or_unsafe_name_leaves_selection(self):
        self.app._cmd_cover_save(self.key, {"mode": "builtin", "theme": 3})
        bad = self.root / "no.png"
        bad.write_bytes(b"no")
        for values in (dict(path=str(bad)), dict(shot="../no.png"), dict(shot=r"..\no.png")):
            with self.assertRaises(LauncherError):
                self.app._cmd_cover_save(self.key, {"mode": "custom"}, **values)
        for data in ({"accent": "url()"}, {"zoom": 0}, {"theme": -2}, {"mode": "slides", "favorites": ["дом.png"]}):
            with self.assertRaises(LauncherError):
                self.app._cmd_cover_save(self.key, data)
        self.assertEqual(Covers(self.p).data["theme"], 3)
        self.assertFalse(any("no.png" in str(x) for x in self.app._cmd_snapshot()["profiles"]))

    def test_gallery_prefers_featured_and_rejects_foreign_host(self):
        cdn = "https://cdn.modrinth.com/data/demo/images/"
        fake = MagicMock(status_code=200)
        fake.iter_content.return_value = [(self.shots / "дом.png").read_bytes()]
        with patch("desktop_covers.requests.get") as request:
            request.return_value.__enter__.return_value = fake
            gallery_cover(self.p, {"gallery": [{"url": "https://example.com/data/a"}]})
            request.assert_not_called()
            gallery_cover(self.p, {"gallery": [{"url": cdn + "a"}, {"url": cdn + "b", "featured": True}]})
            self.assertEqual(request.call_args.args[0], cdn + "b")
            self.assertFalse(request.call_args.kwargs["allow_redirects"])
        self.assertEqual(Covers(self.p).data["mode"], "gallery")
        self.assertTrue(self.app._cmd_cover_image(self.key, "banner"))

    def test_cache_and_cropping(self):
        image = Image.new("RGB", (600, 100), "red")
        image.paste("blue", (300, 0, 600, 100))
        image.save(self.shots / "crop.png")
        self.app._cmd_cover_save(self.key, {"mode": "custom", "x": 0}, shot="crop.png")
        self.assertGreater(decode(self.app._cmd_cover_image(self.key, "card")).getpixel((240, 120))[0], 230)
        with patch("desktop_covers.load_image", side_effect=AssertionError("cache missed")):
            self.assertTrue(self.app._cmd_cover_image(self.key, "card"))
        self.app._cmd_cover_save(self.key, {"mode": "custom", "x": 100})
        self.assertGreater(decode(self.app._cmd_cover_image(self.key, "card")).getpixel((240, 120))[2], 230)
