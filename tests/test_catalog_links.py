import unittest
from unittest.mock import patch

from desktop import Desktop
from launcher_core import LauncherError


class CatalogLinkTest(unittest.TestCase):
    @patch("desktop.webbrowser.open", return_value=True)
    def test_explicit_external_page_opens_in_default_browser(self, launch):
        url = "https://example.com/guide?chapter=2#setup"
        Desktop._cmd_open_catalog_link(None, url)
        launch.assert_called_once_with(url, new=2)

    @patch("desktop.webbrowser.open")
    def test_only_web_links_are_sent_to_the_browser(self, launch):
        for value in (None, "/local", "file:///C:/test", "mailto:example@example.com",
                      "https://user@example.com", "https://example.com/\n", "https:///path"):
            with self.subTest(value=value), self.assertRaises(LauncherError):
                Desktop._cmd_open_catalog_link(None, value)
        launch.assert_not_called()
