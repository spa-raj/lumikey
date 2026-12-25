"""Run the service against a fake keyboard and check the API and its guards."""
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

TMP = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = TMP

from lumikey import daemon, devices  # noqa: E402

_HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class FakeKeyboard:
    name = "fake"
    path = "/dev/null"

    def __init__(self):
        self.frames, self.effects = [], []

    def set_colors(self, c):
        self.frames.append(dict(c))

    stream_frame = set_colors

    def set_effect(self, effect, **kw):
        self.effects.append((effect, kw))

    next_key = None
    key_queue = None

    def read_macro_key(self, *a, **kw):
        if self.key_queue:
            return self.key_queue.pop(0)
        return self.next_key

    def close(self):
        pass


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kb = FakeKeyboard()
        cls.p1 = mock.patch.object(devices, "open_first", return_value=cls.kb)
        cls.p2 = mock.patch.object(devices, "any_present", return_value=True)
        cls.p1.start(); cls.p2.start()
        cls.app = daemon.App(port=0)
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), None)
        cls.app.port = cls.srv.server_address[1]
        cls.srv.RequestHandlerClass = daemon.make_handler(cls.app)
        cls.app.engine.start()
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.app.engine.stop()
        cls.p1.stop(); cls.p2.stop()

    def req(self, method, path, body=None, token=True, host=None):
        r = urllib.request.Request(f"http://127.0.0.1:{self.app.port}{path}", method=method,
                                   data=None if body is None else json.dumps(body).encode())
        if token:
            r.add_header("X-Lumikey-Token", self.app.token)
        if host:
            r.add_header("Host", host)
        try:
            with _HTTP.open(r, timeout=5) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_guards(self):
        self.assertEqual(self.req("GET", "/api/state", token=False)[0], 401)
        self.assertEqual(self.req("GET", "/api/state", host="evil.example:80")[0], 403)
        self.assertEqual(self.req("GET", "/", host="evil.example")[0], 403)
        code, html = self.req("GET", "/", token=False)
        self.assertEqual(code, 200)
        self.assertIn(b"Lumikey", html)
        self.assertNotIn(self.app.token.encode(), html)

    def test_open_ui_omits_token_from_opener_args(self):
        from lumikey import gui
        spawned = []
        with mock.patch.object(gui, "available", return_value=False), \
                mock.patch.object(daemon.shutil, "which", side_effect=lambda p: "/usr/bin/xdg-open" if p == "xdg-open" else None), \
                mock.patch.object(daemon, "_spawn", side_effect=lambda argv, *a, **kw: spawned.append(argv)):
            self.app.open_ui()
        self.assertEqual(spawned, [["/usr/bin/xdg-open", f"http://127.0.0.1:{self.app.port}/"]])
        self.assertNotIn(self.app.token, " ".join(spawned[0]))

    def test_port_fallback_when_default_busy(self):
        import socket
        blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        busy_port = blocker.getsockname()[1]
        try:
            with mock.patch.object(daemon, "DEFAULT_PORT", busy_port):
                other = daemon.App(port=busy_port)
                srv = other._bind_server()
                try:
                    self.assertNotEqual(other.port, busy_port)
                    self.assertEqual(other.port, srv.server_address[1])
                finally:
                    srv.server_close()
        finally:
            blocker.close()

    def test_profile_flow(self):
        prof = {"mode": "layers", "layers": [{"name": "x", "effect": "static", "keys": ["wasd"],
                                              "params": {"color": "#00ff00"}}], "macros": {}}
        self.assertEqual(self.req("PUT", "/api/profiles/Test", prof)[0], 200)
        self.assertEqual(self.req("POST", "/api/active", {"name": "Test"})[0], 200)
        time.sleep(0.3)
        frame = json.loads(self.req("GET", "/api/frame")[1])["frame"]
        self.assertEqual(frame, {k: "#00ff00" for k in "wasd"})
        self.assertEqual(self.kb.frames[-1]["w"], (0, 255, 0))
        self.assertEqual(self.req("POST", "/api/brightness", {"value": 50})[0], 200)
        time.sleep(0.3)
        self.assertEqual(self.kb.frames[-1]["w"], (0, 127, 0))
        hw = {"mode": "hardware", "hardware": {"effect": "ripple", "theme": "jungle", "size": "big"}}
        self.assertEqual(self.req("PUT", "/api/profiles/Test", hw)[0], 200)
        time.sleep(0.3)
        self.assertEqual(self.kb.effects[-1][0], "ripple")
        with open(os.path.join(TMP, "lumikey", "config.json")) as f:
            saved = json.load(f)
        self.assertEqual(saved["profiles"]["Test"]["hardware"]["size"], "big")

    def test_rejects_bad_profiles(self):
        self.assertEqual(self.req("PUT", "/api/profiles/Bad", {"mode": "disco"})[0], 400)
        self.assertEqual(self.req("PUT", "/api/profiles/Bad", {"layers": [{"effect": "nope"}]})[0], 400)
        self.assertEqual(self.req("PUT", "/api/profiles/Bad", {"macros": {"q": {"actions": []}}})[0], 400)

    def test_macro_keys_are_told_apart(self):
        prof = self.app.cfg.data["profiles"][self.app.cfg.data["active"]]
        prof["macros"] = {"p2": {"actions": [{"type": "combo", "keys": "ctrl+c"}]},
                          "p5": {"actions": [{"type": "combo", "keys": "ctrl+v"}]}}
        with mock.patch.object(self.app.macros, "run_action") as run, \
                mock.patch.object(self.app, "open_ui") as open_ui:
            for key, expect in (("p2", "ctrl+c"), ("p5", "ctrl+v")):
                self.kb.next_key = key
                self.app._on_key(194, 1, "/dev/input/event99")
                self.app._on_key(194, 0, "/dev/input/event99")
                time.sleep(0.2)
                run.assert_called_with({"type": "combo", "keys": expect})
            run.reset_mock()
            self.kb.next_key = "omen"            # no macro: opens the app
            self.app._on_key(194, 1, "/dev/input/event99")
            self.app._on_key(194, 0, "/dev/input/event99")
            time.sleep(0.2)
            open_ui.assert_called_once()
            self.kb.next_key = None              # keyboard didn't answer: nothing runs
            self.app._on_key(194, 1, "/dev/input/event99")
            time.sleep(0.2)
            run.assert_not_called()
        self.assertEqual(json.loads(self.req("GET", "/api/state")[1])["last_macro_key"]["label"], "Not recognised")

    def test_global_macros_overrides_and_empty_omen_fallback(self):
        global_m = {
            "p1": {"mode": "once", "actions": [{"type": "combo", "keys": "ctrl+a"}]},
            "p2": {"mode": "once", "actions": [{"type": "combo", "keys": "ctrl+b"}]},
        }
        self.assertEqual(self.req("PUT", "/api/macros", global_m)[0], 200)
        self.assertEqual(json.loads(self.req("GET", "/api/macros")[1])["macros"], global_m)
        self.assertEqual(self.req("PUT", "/api/macros", {"q": {"actions": []}})[0], 400)
        self.assertEqual(self.req("POST", "/api/macros", {})[0], 405)

        prof_a = {"mode": "layers", "layers": [], "macros": {
            "p2": {"mode": "once", "actions": [], "disabled": True},
            "omen": {"mode": "once", "actions": []},
        }}
        prof_b = {"mode": "layers", "layers": [], "macros": {}}
        self.assertEqual(self.req("PUT", "/api/profiles/MacroA", prof_a)[0], 200)
        self.assertEqual(self.req("PUT", "/api/profiles/MacroB", prof_b)[0], 200)
        self.assertEqual(self.req("POST", "/api/active", {"name": "MacroA"})[0], 200)

        with mock.patch.object(self.app.macros, "run_action") as run, \
                mock.patch.object(self.app, "open_ui") as open_ui:
            # p1 inherits global macro in MacroA
            self.kb.next_key = "p1"
            self.app._on_key(194, 1, "/dev/input/event99")
            self.app._on_key(194, 0, "/dev/input/event99")
            time.sleep(0.2)
            run.assert_called_with({"type": "combo", "keys": "ctrl+a"})

            # p2 is explicitly disabled in MacroA -> suppresses global
            run.reset_mock()
            self.kb.next_key = "p2"
            self.app._on_key(194, 1, "/dev/input/event99")
            self.app._on_key(194, 0, "/dev/input/event99")
            time.sleep(0.2)
            run.assert_not_called()

            # omen has empty actions: [] in MacroA -> falls back to open_ui
            self.kb.next_key = "omen"
            self.app._on_key(194, 1, "/dev/input/event99")
            self.app._on_key(194, 0, "/dev/input/event99")
            time.sleep(0.2)
            open_ui.assert_called_once()

            # Switch to MacroB -> both p1 and p2 inherit global defaults
            self.assertEqual(self.req("POST", "/api/active", {"name": "MacroB"})[0], 200)
            self.kb.next_key = "p2"
            self.app._on_key(194, 1, "/dev/input/event99")
            self.app._on_key(194, 0, "/dev/input/event99")
            time.sleep(0.2)
            run.assert_called_with({"type": "combo", "keys": "ctrl+b"})

        # Clean up global macros so other tests stay isolated
        self.assertEqual(self.req("PUT", "/api/macros", {})[0], 200)

    def test_app_maximize_validation_and_gnome_focus_endpoint(self):
        self.assertEqual(self.req("PUT", "/api/macros", {
            "p1": {"mode": "once", "actions": [{"type": "app", "app": "demo.desktop", "maximize": True}]},
        })[0], 200)
        self.assertEqual(self.req("PUT", "/api/macros", {
            "p1": {"mode": "once", "actions": [{"type": "app", "app": "demo.desktop", "maximize": "yes"}]},
        })[0], 400)
        self.assertEqual(self.req("PUT", "/api/macros", {})[0], 200)
        with mock.patch.object(daemon, "gnome_helper_status", return_value={"gnome": True, "installed": False, "active": False}):
            code, body = self.req("GET", "/api/gnome-focus")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body), {"gnome": True, "installed": False, "active": False})
        self.assertEqual(self.req("DELETE", "/api/gnome-focus")[0], 405)

    def test_custom_combos_and_trigger_capture(self):
        # Reject unnormalized or invalid triggers; accept canonical combos
        self.assertEqual(self.req("PUT", "/api/macros", {"p2+p1": {"actions": []}})[0], 400)
        self.assertEqual(self.req("PUT", "/api/macros", {"a+b": {"actions": []}})[0], 400)
        combos = {
            "p1": {"mode": "once", "actions": [{"type": "combo", "keys": "a"}]},
            "p1+p2": {"mode": "once", "actions": [{"type": "combo", "keys": "b"}]},
            "ctrl+p1": {"mode": "once", "actions": [{"type": "combo", "keys": "c"}]},
            "shift+0+1": {"mode": "once", "actions": [{"type": "combo", "keys": "d"}]},
        }
        self.assertEqual(self.req("PUT", "/api/macros", combos)[0], 200)
        self.assertEqual(self.req("PUT", "/api/profiles/ComboTest", {"mode": "layers", "layers": [], "macros": {}})[0], 200)
        self.assertEqual(self.req("POST", "/api/active", {"name": "ComboTest"})[0], 200)

        with mock.patch.object(self.app.macros, "run_action") as run:
            # 1. Ctrl+P1 with the OMEN Sequencer firmware quirk (lctrl releases 1ms before F24)
            self.kb.key_queue = ["p1", None]
            self.app._on_key(29, 1, "/dev/input/event11")   # lctrl down
            self.app._on_key(29, 0, "/dev/input/event11")   # firmware releases lctrl right before F24
            self.app._on_key(194, 1, "/dev/input/event11")  # F24 down
            self.app._on_key(194, 0, "/dev/input/event11")
            time.sleep(0.32)
            run.assert_called_with({"type": "combo", "keys": "c"})

            # 2. P1+P2 simultaneous chord
            run.reset_mock()
            self.kb.key_queue = ["p2", "p1"]
            self.app._on_key(194, 1, "/dev/input/event11")
            self.app._on_key(194, 0, "/dev/input/event11")
            time.sleep(0.25)
            run.assert_called_with({"type": "combo", "keys": "b"})

            # 3. Shift+0+1 regular-key combo
            run.reset_mock()
            self.app._on_key(42, 1, "/dev/input/event11")   # lshift
            self.app._on_key(11, 1, "/dev/input/event11")   # 0
            self.app._on_key(2, 1, "/dev/input/event11")    # 1
            time.sleep(0.15)
            run.assert_called_with({"type": "combo", "keys": "d"})
            self.app._on_key(2, 0, "/dev/input/event11")
            self.app._on_key(11, 0, "/dev/input/event11")
            self.app._on_key(42, 0, "/dev/input/event11")

            # 4. Trigger capture mode records without firing macros
            run.reset_mock()
            self.assertEqual(self.req("POST", "/api/capture/start", {"mode": "trigger"})[0], 200)
            self.app._on_key(42, 1, "/dev/input/event11")   # lshift
            self.app._on_key(11, 1, "/dev/input/event11")   # 0
            self.app._on_key(2, 1, "/dev/input/event11")    # 1
            self.app._on_key(2, 0, "/dev/input/event11")
            self.app._on_key(11, 0, "/dev/input/event11")
            self.app._on_key(42, 0, "/dev/input/event11")
            cap = json.loads(self.req("GET", "/api/capture")[1])
            self.assertEqual(cap["trigger"], "shift+0+1")
            self.assertEqual(cap["label"], "Shift + 0 + 1")
            stopped = json.loads(self.req("POST", "/api/capture/stop")[1])
            self.assertEqual(stopped["trigger"], "shift+0+1")
            run.assert_not_called()

            # 5. Releasing F24 during chord window still stops a while_held macro
            self.assertEqual(self.req("PUT", "/api/macros", {
                "p1": {"mode": "while_held", "repeat_delay_ms": 20, "actions": [{"type": "combo", "keys": "x"}]},
                "p1+p2": {"mode": "once", "actions": [{"type": "combo", "keys": "b"}]},
            })[0], 200)
            self.kb.key_queue = ["p1", None]
            self.app._on_key(194, 1, "/dev/input/event11")
            self.app._on_key(194, 0, "/dev/input/event11")
            time.sleep(0.32)
            self.assertNotIn("p1", self.app.macros._running)

        self.kb.key_queue = None
        self.assertEqual(self.req("PUT", "/api/macros", {})[0], 200)


if __name__ == "__main__":
    unittest.main()
