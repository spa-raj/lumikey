import io
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace
from unittest import mock

from lumikey import cli, gui


class VersionCheck(unittest.TestCase):
    def test_needs_libadwaita_1_5(self):
        self.assertTrue(gui.version_ok(1, 5))
        self.assertTrue(gui.version_ok(1, 10))
        self.assertTrue(gui.version_ok(2, 0))
        self.assertFalse(gui.version_ok(1, 2))  # Debian 12
        self.assertFalse(gui.version_ok(1, 4))

    def test_available_follows_the_version(self):
        with mock.patch.object(gui, "adw_version", return_value=(1, 2)):
            self.assertFalse(gui.available())
        with mock.patch.object(gui, "adw_version", return_value=(1, 5)):
            self.assertTrue(gui.available())
        with mock.patch.object(gui, "adw_version", return_value=None):
            self.assertFalse(gui.available())


class UiFallback(unittest.TestCase):
    def run_ui(self, version, web=False):
        api = SimpleNamespace(alive=lambda: True, port=47271, token="tok123")
        err = io.StringIO()
        with mock.patch.object(gui, "adw_version", return_value=version), \
                mock.patch.object(gui, "main") as app, \
                mock.patch("webbrowser.open") as browser, redirect_stderr(err):
            cli.cmd_ui(SimpleNamespace(web=web), api)
        return app, browser, err.getvalue()

    def test_old_libadwaita_opens_the_browser_panel(self):
        app, browser, err = self.run_ui((1, 2))
        app.assert_not_called()
        browser.assert_called_once_with("http://127.0.0.1:47271/#token=tok123")
        self.assertIn("libadwaita 1.2 is older than 1.5", err)

    def test_missing_libadwaita_opens_the_browser_panel(self):
        app, browser, err = self.run_ui(None)
        app.assert_not_called()
        browser.assert_called_once()
        self.assertIn("isn't installed", err)

    def test_new_libadwaita_opens_the_app(self):
        app, browser, _ = self.run_ui((1, 9))
        app.assert_called_once()
        browser.assert_not_called()

    def test_web_flag_always_uses_the_browser(self):
        app, browser, err = self.run_ui((1, 9), web=True)
        app.assert_not_called()
        browser.assert_called_once()
        self.assertEqual(err, "")


if __name__ == "__main__":
    unittest.main()
