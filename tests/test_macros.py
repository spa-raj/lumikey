import os
import tempfile
import unittest
from unittest import mock

from lumikey import macros
from lumikey.config import expand, format_trigger, normalize_trigger, resolve_macro


class Keys(unittest.TestCase):
    def test_empty_means_no_keys(self):
        self.assertEqual(expand([]), [])
        self.assertEqual(len(expand(None)), 113)


class Migration(unittest.TestCase):
    def test_gesture_macros_return_to_their_keys(self):
        from lumikey.config import _migrate
        data = {"pkey_codes": {"p1": {"code": 194}}, "profiles": {"A": {"macros": {
            "press": 1, "double": 2, "hold": 3, "ctrl+press": 4, "shift+press": 5, "alt+press": 6}},
            "B": {"macros": {"p3": 7, "ctrl+double": 8}}}}
        _migrate(data)
        self.assertEqual(data["profiles"]["A"]["macros"], {"p1": 1, "p2": 2, "p3": 3, "p4": 4, "p5": 5, "omen": 6})
        self.assertEqual(data["profiles"]["B"]["macros"], {"p3": 7, "p1": 8})
        self.assertEqual(data["macros"], {})
        self.assertNotIn("pkey_codes", data)

    def test_migration_preserves_custom_combos(self):
        from lumikey.config import _migrate
        data = {"profiles": {"A": {"macros": {
            "p1+p2": {"mode": "once", "actions": []},
            "ctrl+p1": {"mode": "once", "actions": []},
            "shift+0+1": {"mode": "once", "actions": []},
        }}}}
        _migrate(data)
        self.assertEqual(set(data["profiles"]["A"]["macros"]), {"p1+p2", "ctrl+p1", "shift+0+1"})


class TriggerNormalization(unittest.TestCase):
    def test_valid_triggers(self):
        self.assertEqual(normalize_trigger("p1"), "p1")
        self.assertEqual(normalize_trigger("p2+p1"), "p1+p2")
        self.assertEqual(normalize_trigger("Shift+lctrl+P3"), "ctrl+shift+p3")
        self.assertEqual(normalize_trigger("shift+1+0"), "shift+0+1")
        self.assertEqual(format_trigger("omen"), "OMEN key")
        self.assertEqual(format_trigger("p1+p2"), "P1 + P2")
        self.assertEqual(format_trigger("ctrl+shift+p3"), "Ctrl + Shift + P3")
        self.assertEqual(format_trigger("shift+0+1"), "Shift + 0 + 1")

    def test_invalid_triggers(self):
        for bad in ("", "q", "ctrl", "ctrl+shift", "a+b", "p1+nonexistent"):
            with self.assertRaises(ValueError, msg=f"should reject {bad!r}"):
                normalize_trigger(bad)


class MacroResolution(unittest.TestCase):
    def _cfg(self, global_macros=None, profile_macros=None):
        return {
            "active": "A",
            "macros": global_macros or {},
            "profiles": {
                "A": {"macros": profile_macros or {}},
                "B": {"macros": {}},
            },
        }

    def test_falls_back_to_global_default(self):
        g = {"mode": "once", "actions": [{"type": "combo", "keys": "ctrl+c"}]}
        cfg = self._cfg(global_macros={"p1": g})
        self.assertEqual(resolve_macro(cfg, "p1"), g)
        self.assertEqual(resolve_macro(cfg, "p1", "B"), g)

    def test_profile_override_wins_over_global(self):
        g = {"mode": "once", "actions": [{"type": "combo", "keys": "ctrl+c"}]}
        p = {"mode": "once", "actions": [{"type": "combo", "keys": "ctrl+v"}]}
        cfg = self._cfg(global_macros={"p1": g}, profile_macros={"p1": p})
        self.assertEqual(resolve_macro(cfg, "p1", "A"), p)
        self.assertEqual(resolve_macro(cfg, "p1", "B"), g)

    def test_profile_disabled_suppresses_global(self):
        g = {"mode": "once", "actions": [{"type": "combo", "keys": "ctrl+c"}]}
        cfg = self._cfg(global_macros={"p1": g}, profile_macros={"p1": {"mode": "once", "actions": [], "disabled": True}})
        self.assertIsNone(resolve_macro(cfg, "p1", "A"))
        self.assertEqual(resolve_macro(cfg, "p1", "B"), g)

    def test_empty_actions_does_not_block_fallback(self):
        g = {"mode": "once", "actions": [{"type": "combo", "keys": "ctrl+c"}]}
        cfg = self._cfg(
            global_macros={"p1": g, "p2": {"mode": "once", "actions": []}},
            profile_macros={"p1": {"mode": "once", "actions": []}, "omen": {"mode": "once", "actions": []}},
        )
        self.assertEqual(resolve_macro(cfg, "p1", "A"), g)
        self.assertIsNone(resolve_macro(cfg, "p2", "A"))
        self.assertIsNone(resolve_macro(cfg, "omen", "A"))

    def test_stop_held_preserves_toggle_and_once_macros(self):
        import threading
        player = macros.MacroPlayer(mock.Mock(log=lambda *_: None))
        ev_toggle = threading.Event()
        ev_held = threading.Event()
        player._running["p1"] = (ev_toggle, "toggle")
        player._running["p2"] = (ev_held, "while_held")
        player.stop_held("p1")
        player.stop_held("p2")
        self.assertFalse(ev_toggle.is_set())
        self.assertIn("p1", player._running)
        self.assertTrue(ev_held.is_set())
        self.assertNotIn("p2", player._running)


class Launch(unittest.TestCase):
    def setUp(self):
        self.calls = []
        p = mock.patch.object(macros, "_spawn", side_effect=lambda argv, name, log=print: self.calls.append(argv))
        p.start()
        self.addCleanup(p.stop)

    def test_command_uses_login_shell(self):
        with mock.patch.dict(os.environ, {"SHELL": "/usr/bin/zsh"}):
            macros.run_command("echo hi | wc -c && true")
        self.assertEqual(self.calls[-1], ["/usr/bin/zsh", "-lc", "echo hi | wc -c && true"])

    def test_unusual_shell_falls_back_to_bash(self):
        with mock.patch.dict(os.environ, {"SHELL": "/usr/bin/fish"}), \
                mock.patch.object(macros.shutil, "which", side_effect=lambda p: "/run/current-system/sw/bin/bash" if p == "bash" else None):
            macros.run_command("ls")
        self.assertEqual(self.calls[-1][0], "/run/current-system/sw/bin/bash")

    def test_no_bash_falls_back_to_sh(self):
        with mock.patch.dict(os.environ, {"SHELL": ""}), \
                mock.patch.object(macros.shutil, "which", return_value=None):
            macros.run_command("ls")
        self.assertEqual(self.calls[-1][0], "/bin/sh")

    def test_terminal(self):
        with mock.patch.object(macros.shutil, "which", side_effect=lambda p: "/usr/bin/" + p if p in ("ptyxis", "bash") else None), \
                mock.patch.dict(os.environ, {"TERMINAL": ""}):
            macros.run_command("htop", terminal=True)
        argv = self.calls[-1]
        self.assertEqual(argv[:4], ["ptyxis", "--", "/usr/bin/bash", "-lc"])
        self.assertTrue(argv[4].startswith("htop\n"))
        self.assertIn("read -r _", argv[4])

    def test_cosmic_terminal(self):
        with mock.patch.object(macros.shutil, "which", side_effect=lambda p: "/usr/bin/" + p if p in ("cosmic-term", "bash") else None), \
                mock.patch.dict(os.environ, {"TERMINAL": ""}):
            macros.run_command("htop", terminal=True)
        self.assertEqual(self.calls[-1][:2], ["cosmic-term", "-e"])

    def test_session_env_imports_from_systemd(self):
        with mock.patch.object(macros.shutil, "which", return_value="/usr/bin/systemctl"), \
                mock.patch.object(macros.subprocess, "check_output", return_value="WAYLAND_DISPLAY=wayland-0\nDISPLAY=:0\nUNRELATED=1\n"):
            env = macros._session_env({"PATH": "/usr/bin"})
        self.assertEqual(env["WAYLAND_DISPLAY"], "wayland-0")
        self.assertEqual(env["DISPLAY"], ":0")
        self.assertNotIn("UNRELATED", env)

    def test_empty_command(self):
        with self.assertRaises(ValueError):
            macros.run_command("   ")

    def test_open_app(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "applications", "vendor"))
        path = os.path.join(d, "applications", "demo.desktop")
        nested = os.path.join(d, "applications", "vendor", "sub.desktop")
        with open(path, "w") as f:
            f.write("[Desktop Entry]\nType=Application\nName=Demo\nExec=true\n")
        with open(nested, "w") as f:
            f.write("[Desktop Entry]\nType=Application\nName=Sub\nExec=true\n")
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": d, "XDG_DATA_DIRS": d}), \
                mock.patch.object(macros.shutil, "which", side_effect=lambda p: "/usr/bin/gio" if p == "gio" else None):
            macros.open_app("demo")
            self.assertEqual(self.calls[-1], ["gio", "launch", path])
            apps = macros._scan_desktop_apps()
            self.assertIn(("demo.desktop", "Demo"), apps)
            self.assertIn(("vendor-sub.desktop", "Sub"), apps)
            macros.open_app("vendor-sub.desktop")
            self.assertEqual(self.calls[-1], ["gio", "launch", nested])
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": d, "XDG_DATA_DIRS": d}), \
                mock.patch.object(macros.shutil, "which", side_effect=lambda p: "/usr/bin/gtk-launch" if p == "gtk-launch" else None):
            macros.open_app("vendor-sub.desktop")
            self.assertEqual(self.calls[-1], ["gtk-launch", "vendor-sub.desktop"])
        with self.assertRaises(RuntimeError):
            macros.open_app("not-installed.desktop")

    def test_open_app_uses_gnome_focus_helper_with_maximize(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "applications"))
        path = os.path.join(d, "applications", "spotify_spotify.desktop")
        with open(path, "w") as f:
            f.write("[Desktop Entry]\nType=Application\nName=Spotify\nStartupWMClass=spotify\nExec=spotify\n")
        fake_res = mock.Mock(returncode=0, stdout="(true,)\n")
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": d, "XDG_DATA_DIRS": d, "WAYLAND_DISPLAY": "wayland-0"}), \
                mock.patch.object(macros.shutil, "which", side_effect=lambda p: "/usr/bin/" + p if p in ("gdbus", "gio") else None), \
                mock.patch.object(macros.subprocess, "run", return_value=fake_res) as run_mock:
            macros.open_app("spotify_spotify.desktop", maximize=True)
        self.assertEqual(self.calls, [])
        args = run_mock.call_args[0][0]
        self.assertEqual(args[-4:], ["io.github.spa_raj.Lumikey.WindowHelper.OpenOrFocus",
                                     "spotify_spotify.desktop", "spotify", "true"])

    def test_open_app_falls_back_when_gnome_helper_returns_false(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "applications"))
        path = os.path.join(d, "applications", "demo.desktop")
        with open(path, "w") as f:
            f.write("[Desktop Entry]\nType=Application\nName=Demo\nExec=true\n")
        fake_res = mock.Mock(returncode=0, stdout="(false,)\n")
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": d, "XDG_DATA_DIRS": d, "WAYLAND_DISPLAY": "wayland-0"}), \
                mock.patch.object(macros.shutil, "which", side_effect=lambda p: "/usr/bin/" + p if p in ("gdbus", "gio") else None), \
                mock.patch.object(macros.subprocess, "run", return_value=fake_res):
            macros.open_app("demo.desktop", maximize=True)
        self.assertEqual(self.calls[-1], ["gio", "launch", path])

    def test_wmctrl_focus_and_maximize_on_x11(self):
        run_calls = []
        with mock.patch.object(macros.shutil, "which", side_effect=lambda p: "/usr/bin/wmctrl" if p == "wmctrl" else None), \
                mock.patch.object(macros.subprocess, "check_output",
                                  return_value="0x02a00003  0 spotify.Spotify  host Spotify\n"), \
                mock.patch.object(macros.subprocess, "run", side_effect=lambda argv, **kw: run_calls.append(argv)):
            ok = macros.focus_app("spotify_spotify.desktop", wm_class="spotify", maximize=True,
                                  env={"DISPLAY": ":0", "XDG_SESSION_TYPE": "x11"})
        self.assertTrue(ok)
        self.assertEqual(run_calls, [
            ["wmctrl", "-i", "-a", "0x02a00003"],
            ["wmctrl", "-i", "-r", "0x02a00003", "-b", "add,maximized_vert,maximized_horz"],
        ])

    def test_wmctrl_skipped_on_wayland(self):
        with mock.patch.object(macros.shutil, "which", side_effect=lambda p: "/usr/bin/wmctrl" if p == "wmctrl" else None), \
                mock.patch.object(macros.subprocess, "check_output") as check_mock:
            ok = macros.focus_app("spotify_spotify.desktop", wm_class="spotify", maximize=True,
                                  env={"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0", "XDG_SESSION_TYPE": "wayland"})
        self.assertFalse(ok)
        check_mock.assert_not_called()

    def test_sway_focus_and_maximize(self):
        tree = '{"nodes": [{"id": 42, "app_id": "spotify", "fullscreen_mode": 0, "focused": false}]}'
        run_calls = []
        with mock.patch.object(macros.shutil, "which", side_effect=lambda p: "/usr/bin/swaymsg" if p == "swaymsg" else None), \
                mock.patch.object(macros.subprocess, "check_output", return_value=tree), \
                mock.patch.object(macros.subprocess, "run", side_effect=lambda argv, **kw: run_calls.append(argv)):
            ok = macros.focus_app("spotify_spotify.desktop", wm_class="spotify", maximize=True,
                                  env={"SWAYSOCK": "/run/user/1000/sway-ipc.sock"})
        self.assertTrue(ok)
        self.assertEqual(run_calls, [["swaymsg", "[con_id=42] focus, fullscreen enable"]])

    def test_sway_minimizes_when_already_focused_and_maximized(self):
        tree = '{"nodes": [{"id": 42, "app_id": "spotify", "fullscreen_mode": 1, "focused": true}]}'
        run_calls = []
        with mock.patch.object(macros.shutil, "which", side_effect=lambda p: "/usr/bin/swaymsg" if p == "swaymsg" else None), \
                mock.patch.object(macros.subprocess, "check_output", return_value=tree), \
                mock.patch.object(macros.subprocess, "run", side_effect=lambda argv, **kw: run_calls.append(argv)):
            ok = macros.focus_app("spotify_spotify.desktop", wm_class="spotify", maximize=True,
                                  env={"SWAYSOCK": "/run/user/1000/sway-ipc.sock"})
        self.assertTrue(ok)
        self.assertEqual(run_calls, [["swaymsg", "[con_id=42] move scratchpad"]])

    def test_wmctrl_minimizes_when_already_focused_and_maximized(self):
        run_calls = []

        def fake_check(argv, **kw):
            if argv[0] == "wmctrl":
                return "0x02a00003  0 spotify.Spotify  host Spotify\n"
            if argv[:2] == ["xprop", "-root"]:
                return "_NET_ACTIVE_WINDOW(WINDOW): window id # 0x2a00003\n"
            return "_NET_WM_STATE(ATOM) = _NET_WM_STATE_MAXIMIZED_VERT, _NET_WM_STATE_MAXIMIZED_HORZ\n"

        with mock.patch.object(macros.shutil, "which",
                               side_effect=lambda p: "/usr/bin/" + p if p in ("wmctrl", "xprop", "xdotool") else None), \
                mock.patch.object(macros.subprocess, "check_output", side_effect=fake_check), \
                mock.patch.object(macros.subprocess, "run", side_effect=lambda argv, **kw: run_calls.append(argv)):
            ok = macros.focus_app("spotify_spotify.desktop", wm_class="spotify", maximize=True,
                                  env={"DISPLAY": ":0", "XDG_SESSION_TYPE": "x11"})
        self.assertTrue(ok)
        self.assertEqual(run_calls, [["xdotool", "windowminimize", "0x02a00003"]])

    def test_hyprland_minimizes_when_already_focused_and_maximized(self):
        run_calls = []

        def fake_check(argv, **kw):
            if argv[1] == "clients":
                return '[{"address": "0xabc", "class": "spotify", "fullscreen": 1}]'
            return '{"address": "0xabc"}'

        with mock.patch.object(macros.shutil, "which", side_effect=lambda p: "/usr/bin/hyprctl" if p == "hyprctl" else None), \
                mock.patch.object(macros.subprocess, "check_output", side_effect=fake_check), \
                mock.patch.object(macros.subprocess, "run", side_effect=lambda argv, **kw: run_calls.append(argv)):
            ok = macros.focus_app("spotify_spotify.desktop", wm_class="spotify", maximize=True,
                                  env={"HYPRLAND_INSTANCE_SIGNATURE": "sig"})
        self.assertTrue(ok)
        self.assertEqual(run_calls, [["hyprctl", "dispatch", "movetoworkspacesilent", "special:minimized,address:0xabc"]])

    def test_install_and_uninstall_gnome_helper(self):
        d = tempfile.mkdtemp()
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": d, "XDG_CURRENT_DESKTOP": "ubuntu:GNOME",
                                          "WAYLAND_DISPLAY": "wayland-0"}), \
                mock.patch.object(macros.shutil, "which", return_value=None):
            st = macros.install_gnome_helper(enable=False)
            self.assertTrue(st["installed"])
            self.assertTrue(st["gnome"])
            self.assertFalse(st["active"])
            self.assertTrue(st["needs_relogin"])
            self.assertTrue(os.path.isfile(os.path.join(d, "gnome-shell", "extensions",
                                                        macros.GNOME_EXT_UUID, "extension.js")))
            st2 = macros.uninstall_gnome_helper()
            self.assertFalse(st2["installed"])


if __name__ == "__main__":
    unittest.main()
