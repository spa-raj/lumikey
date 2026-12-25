"""lumikeyd: the background service.

Runs the lighting engine, reads key presses for reactive effects and macros,
and serves the control panel + JSON API on http://127.0.0.1:<port>/.

The API is local-only and protected two ways: the Host header must be
127.0.0.1/localhost (blocks DNS rebinding) and every /api call must carry the
X-Lumikey-Token header (a custom header, so other web pages can't send it).
The token is written to ~/.config/lumikey/token (mode 600) for the CLI, native
app, and unlocking the browser panel (never leaked by unauthenticated HTTP
responses or process arguments).
"""

import collections
import copy
import errno
import json
import os
import queue
import re
import secrets
import shutil
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from . import __version__
from . import color as C
from . import effects as E
from . import layout
from .audio import AudioSource
from .config import (
    CONFIG_DIR,
    GROUPS,
    MOD_ALIASES,
    MODIFIER_KEYS,
    Config,
    all_active_triggers,
    format_trigger,
    normalize_trigger,
    resolve_macro,
    trigger_parts,
)
from .devices import sequencer as SEQ
from .engine import Engine
from .inputdev import KeyReader
from .macros import (
    MacroPlayer,
    _spawn,
    focus_app,
    gnome_helper_status,
    install_gnome_helper,
    uninstall_gnome_helper,
)
from .screen import ScreenSource

DEFAULT_PORT = 47271
TOKEN_FILE = os.path.join(CONFIG_DIR, "token")
PORT_FILE = os.path.join(CONFIG_DIR, "port")
WEB_DIR = os.path.join(os.path.dirname(__file__), "web")
PKEYS = SEQ.MACRO_KEYS
KEY_LABELS = {"p1": "P1", "p2": "P2", "p3": "P3", "p4": "P4", "p5": "P5", "omen": "OMEN key"}
MACRO_KEY_CODE = 194   # KEY_F24: what OMEN and P1-P5 all send
MOD_GRACE_S = 0.06     # firmware drops held modifiers 0-5 ms before emitting F24
CHORD_WINDOW_S = 0.22  # chord window for multi-macro combos (only used when one is configured)
CHORD_ABSORB_S = 0.12  # absorb partner key's simultaneous F24 after firing a multi-macro chord
TRIGGER_CAPTURE_CHORD_S = 0.28


def log(msg):
    print(f"[lumikey] {msg}", flush=True)


class App:
    def __init__(self, port=DEFAULT_PORT):
        self.port = port
        self.log = log
        self.cfg = Config()
        self.audio = AudioSource()
        self.screen = ScreenSource(os.path.join(CONFIG_DIR, "screencast-token"))
        self.engine = Engine(self.cfg, self.audio, self.screen, log=log)
        self.macros = MacroPlayer(self)
        self.token = secrets.token_urlsafe(24)
        self.capture = None            # list while learning/recording
        self.capture_mode = None
        self._capture_t = 0.0
        self._capture_trigger = None
        self._capture_keys = set()
        self._capture_error = None
        self._input_lock = threading.RLock()
        self._held_mods = set()        # raw modifier key names currently held
        self._mod_released_at = {}     # canonical modifier -> monotonic timestamp
        self._held_regs = set()        # regular (non-modifier) keys currently held
        self._active_reg_triggers = set()
        self._chord_consumed_until = 0.0
        self.recent = collections.deque(maxlen=40)
        self.last_macro_key = None
        self._macro_events = queue.Queue()
        threading.Thread(target=self._macro_worker, name="lumikey-macro-keys", daemon=True).start()
        self.reader = KeyReader(self._input_nodes, self._on_key, grab_fn=self._grab_nodes)

    # ---- input ---------------------------------------------------------------
    def _input_nodes(self):
        return [n for n, _ in SEQ.hidraw.input_nodes(SEQ.VENDOR, SEQ.PRODUCT)]

    def _grab_nodes(self):
        return set()

    def _macro_key(self):
        spec = self.cfg.data.get("macro_key") or {}
        return spec.get("code", MACRO_KEY_CODE), spec.get("node_name")

    def _is_macro_key(self, code, node):
        want, node_name = self._macro_key()
        return code == want and (not node_name or node_name == _node_name(node))

    def _fire(self, key, pressed):
        with self.cfg.lock:
            macro = resolve_macro(self.cfg.data, key)
            if macro is not None:
                macro = copy.deepcopy(macro)
            open_omen = self.cfg.data.get("omen_key_opens_app", True)
        if not macro:
            if key == "omen" and pressed and open_omen:
                self.open_ui()
            elif not pressed:
                self.macros.stop_held(key)
            return
        self.macros.trigger(key, macro, pressed)

    def _active_mods(self, now):
        """Canonical modifiers currently held, or released within MOD_GRACE_S (OMEN firmware quirk)."""
        mods = {MOD_ALIASES[m] for m in self._held_mods if m in MOD_ALIASES}
        for mod, ts in list(self._mod_released_at.items()):
            if now - ts <= MOD_GRACE_S:
                mods.add(mod)
        return frozenset(mods)

    def _resolve_macro_chord(self, chord_mods, chord_macros, chord_regs, active_triggers):
        """Pick the highest-priority configured trigger for a pressed macro-key chord."""
        candidates = []
        if chord_regs:
            try:
                candidates.append(normalize_trigger(chord_mods | chord_macros | chord_regs))
            except ValueError:
                pass
        if chord_mods:
            try:
                candidates.append(normalize_trigger(chord_mods | chord_macros))
            except ValueError:
                pass
        try:
            candidates.append(normalize_trigger(chord_macros))
        except ValueError:
            pass
        for cand in candidates:
            if cand in active_triggers:
                return cand
        return candidates[-1] if len(chord_macros) == 1 else None

    def _macro_worker(self):
        """Handles macro-key presses in order: ask the keyboard which key(s) were pressed, then act."""
        down = None
        while True:
            item = self._macro_events.get()
            if item is None:
                return
            if isinstance(item, tuple):
                value, mods, regs, ts = item
            else:
                value, mods, regs, ts = item, frozenset(), frozenset(), time.monotonic()
            if value == 1:
                if ts < self._chord_consumed_until:
                    continue
                key = None
                dev = self.engine.dev
                try:
                    key = dev.read_macro_key() if dev else None
                except (OSError, AttributeError) as e:
                    self.log(f"couldn't ask the keyboard which macro key was pressed: {e}")
                if not key:
                    if self.capture_mode != "trigger":
                        self.last_macro_key = (None, time.time())
                    continue

                if self.capture_mode == "trigger":
                    keys = set(mods) | set(regs) | {key}
                    deadline = time.monotonic() + TRIGGER_CAPTURE_CHORD_S
                    poll_fn = getattr(dev, "poll_macro_key", dev.read_macro_key) if dev else None
                    while time.monotonic() < deadline:
                        try:
                            ev = self._macro_events.get_nowait()
                            if isinstance(ev, tuple) and ev[0] == 1:
                                keys |= set(ev[1]) | set(ev[2])
                        except queue.Empty:
                            pass
                        if poll_fn:
                            try:
                                k2 = poll_fn()
                            except (OSError, AttributeError):
                                k2 = None
                            if k2 and k2 not in keys:
                                keys.add(k2)
                        time.sleep(0.012)
                    try:
                        norm = normalize_trigger(keys)
                    except ValueError as e:
                        with self._input_lock:
                            self._capture_error = str(e)
                    else:
                        with self._input_lock:
                            if self.capture_mode == "trigger" and self._capture_trigger is None:
                                self._capture_trigger = norm
                                self._capture_error = None
                                self._capture_keys.clear()
                    self._chord_consumed_until = time.monotonic() + CHORD_ABSORB_S
                    continue

                chord_macros = {key}
                chord_mods = set(mods)
                chord_regs = set(regs)
                with self.cfg.lock:
                    active_triggers = all_active_triggers(self.cfg.data)
                parsed = [trigger_parts(t) for t in active_triggers]

                def can_extend(cur_macros):
                    return any(cur_macros < tmac for _, tmac, _ in parsed)

                saw_release = False
                if can_extend(chord_macros):
                    deadline = ts + CHORD_WINDOW_S
                    poll_fn = getattr(dev, "poll_macro_key", dev.read_macro_key) if dev else None
                    while time.monotonic() < deadline and can_extend(chord_macros):
                        try:
                            ev = self._macro_events.get_nowait()
                            if ev is None:
                                return
                            ev_val = ev[0] if isinstance(ev, tuple) else ev
                            if ev_val == 1:
                                saw_release = False
                                if isinstance(ev, tuple):
                                    chord_mods |= set(ev[1])
                                    chord_regs |= set(ev[2])
                            elif ev_val == 0:
                                saw_release = True
                        except queue.Empty:
                            pass
                        if poll_fn:
                            try:
                                k2 = poll_fn()
                            except (OSError, AttributeError):
                                k2 = None
                            if k2 and k2 not in chord_macros:
                                chord_macros.add(k2)
                                if not can_extend(chord_macros):
                                    break
                        time.sleep(0.01)

                if len(chord_macros) >= 2:
                    self._chord_consumed_until = time.monotonic() + CHORD_ABSORB_S

                trig = self._resolve_macro_chord(chord_mods, chord_macros, chord_regs, active_triggers)
                down = None if saw_release else trig
                self.last_macro_key = (trig or key, time.time())
                for mk in chord_macros:
                    self.engine.key_event("home" if mk == "omen" else mk)
                if trig:
                    self._fire(trig, True)
                    if saw_release:
                        self._fire(trig, False)
            elif down:
                trig, down = down, None
                self._fire(trig, False)

    def _on_key(self, code, value, node):
        now = time.monotonic()
        is_macro = self._is_macro_key(code, node)
        if self.capture is not None:
            if self.capture_mode == "record" and value in (0, 1) and not is_macro:
                gap = int((now - self._capture_t) * 1000)
                self._capture_t = now
                key = _uinput_name(code)
                if key:
                    if gap > 15 and self.capture:
                        self.capture.append({"type": "delay", "ms": gap})
                    self.capture.append({"type": "key", "key": key, "state": "press" if value else "release"})
        if is_macro:
            if value == 1:
                with self._input_lock:
                    mods = self._active_mods(now)
                    regs = frozenset(self._held_regs)
                self._macro_events.put((1, mods, regs, now))
            elif value == 0:
                self._macro_events.put((0, frozenset(), frozenset(), now))
            return
        name = layout.EVDEV_TO_NAME.get(code)
        if value == 1 and name:
            self.engine.key_event(name)
        if value not in (0, 1) or not name:
            return
        fire_press = None
        fire_releases = []
        with self._input_lock:
            mod = MOD_ALIASES.get(name)
            if mod:
                if value == 1:
                    self._held_mods.add(name)
                else:
                    self._held_mods.discard(name)
                    if not any(MOD_ALIASES.get(m) == mod for m in self._held_mods):
                        self._mod_released_at[mod] = now
            else:
                if value == 1:
                    self._held_regs.add(name)
                else:
                    self._held_regs.discard(name)

            if self.capture_mode == "trigger":
                if self._capture_trigger is None:
                    if value == 1:
                        self._capture_keys.add(mod or name)
                        self._capture_error = None
                    elif not self._held_mods and not self._held_regs:
                        if any(k not in MODIFIER_KEYS for k in self._capture_keys):
                            try:
                                self._capture_trigger = normalize_trigger(self._capture_keys)
                                self._capture_error = None
                            except ValueError:
                                self._capture_error = (
                                    "Hold a modifier (Ctrl, Shift, Alt, Super) with a key, "
                                    "or combine macro keys like P1 + P2."
                                )
                        self._capture_keys.clear()
                return

            cur_mods = {MOD_ALIASES[m] for m in self._held_mods if m in MOD_ALIASES}
            if value == 1 and cur_mods and self._held_regs:
                try:
                    cand = normalize_trigger(cur_mods | self._held_regs)
                except ValueError:
                    cand = None
                if cand and cand not in self._active_reg_triggers:
                    with self.cfg.lock:
                        has_macro = resolve_macro(self.cfg.data, cand) is not None
                    if has_macro:
                        self._active_reg_triggers.add(cand)
                        fire_press = cand
            elif value == 0 and self._active_reg_triggers:
                for t in list(self._active_reg_triggers):
                    t_mods, _, t_regs = trigger_parts(t)
                    if not (t_mods <= cur_mods and t_regs <= self._held_regs):
                        self._active_reg_triggers.discard(t)
                        fire_releases.append(t)
        if fire_press:
            self.last_macro_key = (fire_press, time.time())
            self._fire(fire_press, True)
        for t in fire_releases:
            self._fire(t, False)

    def open_ui(self):
        from . import gui
        if gui.available():
            if focus_app("io.github.spa_raj.Lumikey.desktop", maximize=False):
                return
            pkg_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            env = dict(os.environ)
            env["PYTHONPATH"] = pkg_root + (":" + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
            _spawn([sys.executable, "-m", "lumikey", "gui"], "ui", log=self.log, env=env)
            return
        url = f"http://127.0.0.1:{self.port}/"
        opener = shutil.which("xdg-open") or shutil.which("gio")
        if opener:
            args = [opener, url] if opener.endswith("xdg-open") else [opener, "open", url]
            _spawn(args, "ui", log=self.log)

    # ---- state changes (all persist) ----------------------------------------
    def set_active(self, name):
        with self.cfg.lock:
            if name not in self.cfg.data["profiles"]:
                raise KeyError(f"no profile named {name!r}")
            self.cfg.data["active"] = name
            self.cfg.save()
        self.engine.load()

    def set_brightness(self, value):
        with self.cfg.lock:
            self.cfg.data["brightness"] = max(0, min(100, int(value)))
            self.cfg.save()
        self.engine.dirty.set()

    def put_macros(self, macros):
        if not isinstance(macros, dict):
            raise ValueError("macros must be an object")
        validate_macros(macros)
        with self.cfg.lock:
            self.cfg.data["macros"] = macros
            self.cfg.save()

    def put_profile(self, name, prof):
        validate_profile(prof)
        with self.cfg.lock:
            self.cfg.data["profiles"][name] = prof
            self.cfg.save()
            active = self.cfg.data["active"] == name
        if active:
            self.engine.load()

    def delete_profile(self, name):
        with self.cfg.lock:
            profs = self.cfg.data["profiles"]
            if name not in profs:
                raise KeyError(name)
            if len(profs) == 1:
                raise ValueError("can't delete the last profile")
            del profs[name]
            if self.cfg.data["active"] == name:
                self.cfg.data["active"] = next(iter(profs))
            self.cfg.save()
        self.engine.load()

    def rename_profile(self, name, to):
        to = to.strip()
        if not to:
            raise ValueError("empty name")
        with self.cfg.lock:
            profs = self.cfg.data["profiles"]
            if to in profs:
                raise ValueError(f"{to!r} already exists")
            self.cfg.data["profiles"] = {(to if k == name else k): v for k, v in profs.items()}
            if self.cfg.data["active"] == name:
                self.cfg.data["active"] = to
            self.cfg.save()

    def update_settings(self, s):
        allowed = {"fps", "omen_key_opens_app"}
        with self.cfg.lock:
            for k, v in s.items():
                if k not in allowed:
                    raise ValueError(f"unknown setting {k!r}")
                self.cfg.data[k] = v
            self.cfg.save()
        self.engine.dirty.set()

    def state(self):
        d = self.cfg.snapshot()
        dev = self.engine.dev
        return {
            "version": __version__,
            "config": d,
            "device": {"connected": bool(dev), "name": getattr(dev, "name", None),
                       "path": getattr(dev, "path", None), "error": self.engine.dev_error},
            "input": {"nodes": [{"path": p, "name": _node_name(p)} for p in self._input_nodes()],
                      "errors": self.reader.errors},
            "sources": {"audio_error": self.audio.error, "screen_error": self.screen.error,
                        "macro_error": self.macros.error},
            "effects": {k: v.describe() for k, v in E.REGISTRY.items()},
            "themes": {k: [C.to_hex(c) for c in v] for k, v in E.THEMES.items()},
            "hardware": {"effects": list(SEQ.EFFECTS), "themes": list(SEQ.THEMES),
                         "galaxy_effects": sorted(SEQ.GALAXY_EFFECTS), "speeds": list(SEQ.SPEEDS),
                         "directions": list(SEQ.WAVE_DIRECTIONS), "sizes": list(SEQ.RIPPLE_SIZES)},
            "keys": {k: layout.GEOMETRY[k] for k in SEQ.KEYS},
            "groups": GROUPS,
            "capture": self.capture_status(),
            "macro_triggers": {k: KEY_LABELS[k] for k in PKEYS},
            "last_macro_key": {"key": self.last_macro_key[0],
                               "label": format_trigger(self.last_macro_key[0]) if self.last_macro_key[0] else "Not recognised",
                               "ago": round(time.time() - self.last_macro_key[1], 1)} if self.last_macro_key else None,
        }

    # ---- capture (record macros / record trigger combos) ----------------------
    def capture_status(self):
        with self._input_lock:
            trig = self._capture_trigger
            return {
                "mode": self.capture_mode,
                "events": list(self.capture or []),
                "trigger": trig,
                "label": format_trigger(trig) if trig else None,
                "error": self._capture_error,
            }

    def capture_start(self, mode):
        if mode not in ("record", "trigger"):
            raise ValueError("mode must be record or trigger")
        with self._input_lock:
            self.capture_mode = mode
            self._capture_t = time.monotonic()
            self.capture = []
            self._capture_trigger = None
            self._capture_keys = set()
            self._capture_error = None

    def capture_stop(self):
        with self._input_lock:
            events = list(self.capture or [])
            trig = self._capture_trigger
            self.capture = None
            self.capture_mode = None
            self._capture_trigger = None
            self._capture_keys = set()
            self._capture_error = None
        return {"events": events, "trigger": trig, "label": format_trigger(trig) if trig else None}

    # ---- lifecycle -----------------------------------------------------------
    def _bind_server(self):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", self.port), None)
        except OSError as e:
            if e.errno != errno.EADDRINUSE or self.port != DEFAULT_PORT:
                raise
            server = ThreadingHTTPServer(("127.0.0.1", 0), None)
        self.port = server.server_address[1]
        server.RequestHandlerClass = make_handler(self)
        server.daemon_threads = True
        return server

    def run(self):
        server = self._bind_server()
        os.makedirs(CONFIG_DIR, exist_ok=True)
        for path, val in ((TOKEN_FILE, self.token), (PORT_FILE, str(self.port))):
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(val)
        self.engine.start()
        self.reader.start()
        log(f"control panel: http://127.0.0.1:{self.port}/ (open with `lumikey ui --web`)")

        def shutdown(*_):
            threading.Thread(target=server.shutdown, daemon=True).start()

        signal.signal(signal.SIGTERM, shutdown)
        signal.signal(signal.SIGINT, shutdown)
        try:
            server.serve_forever(poll_interval=0.5)
        finally:
            self.reader.stop()
            self.audio.stop()
            self.screen.stop()
            self.macros.close()
            self.engine.stop()


def _node_name(path):
    try:
        with open(f"/sys/class/input/{os.path.basename(path)}/device/name") as f:
            return f.read().strip()
    except OSError:
        return None


_CODE_TO_UINPUT = None


def _uinput_name(code):
    global _CODE_TO_UINPUT
    if _CODE_TO_UINPUT is None:
        from .uinput import KEYS
        _CODE_TO_UINPUT = {}
        for k, v in KEYS.items():
            _CODE_TO_UINPUT.setdefault(v, k)
    return _CODE_TO_UINPUT.get(code)


def validate_macros(macros):
    if macros is None:
        return
    if not isinstance(macros, dict):
        raise ValueError("macros must be an object")
    for k, m in macros.items():
        try:
            norm = normalize_trigger(k)
        except ValueError as e:
            raise ValueError(f"invalid macro trigger {k!r}: {e}")
        if norm != k:
            raise ValueError(f"macro trigger {k!r} should be normalized as {norm!r}")
        if not isinstance(m, dict):
            raise ValueError(f"macro for {k!r} must be an object")
        if m.get("mode", "once") not in ("once", "while_held", "toggle"):
            raise ValueError("macro mode must be once, while_held or toggle")
        actions = m.get("actions", [])
        if not isinstance(actions, list):
            raise ValueError("macro actions must be a list")
        for a in actions:
            if not isinstance(a, dict) or a.get("type") not in (
                    "combo", "text", "key", "delay", "command", "app", "profile", "brightness"):
                bad = a.get("type") if isinstance(a, dict) else a
                raise ValueError(f"unknown macro action {bad!r}")
            if a.get("type") == "app" and "maximize" in a and not isinstance(a["maximize"], bool):
                raise ValueError("maximize must be true or false")


def validate_profile(p):
    if not isinstance(p, dict):
        raise ValueError("profile must be an object")
    mode = p.get("mode", "layers")
    if mode not in ("layers", "hardware"):
        raise ValueError("mode must be 'layers' or 'hardware'")
    if mode == "hardware":
        hw = p.get("hardware") or {}
        SEQ.effect_packets(hw.get("effect", "wave"), theme=hw.get("theme", "ocean"),
                           colors=hw.get("colors") or [], speed=hw.get("speed", "medium"),
                           direction=hw.get("direction", "right"), size=hw.get("size", "medium"))
    for layer in p.get("layers", []):
        if layer.get("effect") not in E.REGISTRY:
            raise ValueError(f"unknown effect {layer.get('effect')!r}")
        E.create(layer["effect"], [], layer.get("params") or {})
    validate_macros(p.get("macros"))


def make_handler(app):
    allowed_hosts = {f"127.0.0.1:{app.port}", f"localhost:{app.port}"}

    class Handler(BaseHTTPRequestHandler):
        server_version = "lumikey/" + __version__

        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            if not isinstance(body, (bytes, bytearray)):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def _guard(self, api):
            if self.headers.get("Host") not in allowed_hosts:
                self._send(403, {"error": "bad host"})
                return False
            if api and not secrets.compare_digest(self.headers.get("X-Lumikey-Token", ""), app.token):
                self._send(401, {"error": "missing or wrong token"})
                return False
            return True

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > 2_000_000:
                raise ValueError("request too large")
            return json.loads(self.rfile.read(n) or b"{}")

        def do_GET(self):
            path = urlparse(self.path).path
            if not path.startswith("/api/"):
                if not self._guard(False):
                    return
                if path in ("/", "/index.html"):
                    with open(os.path.join(WEB_DIR, "index.html"), "rb") as f:
                        html = f.read().replace(b"__LUMIKEY_TOKEN__", b"")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(html)))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Security-Policy",
                                     "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                     "script-src 'self' 'unsafe-inline'; img-src 'self' data:")
                    self.send_header("X-Frame-Options", "DENY")
                    self.end_headers()
                    self.wfile.write(html)
                    return
                return self._send(404, {"error": "not found"})
            if not self._guard(True):
                return
            try:
                if path == "/api/state":
                    return self._send(200, app.state())
                if path == "/api/macros":
                    return self._send(200, {"macros": app.cfg.snapshot().get("macros", {})})
                if path == "/api/gnome-focus":
                    return self._send(200, gnome_helper_status())
                if path == "/api/capture":
                    return self._send(200, app.capture_status())
                if path == "/api/apps":
                    from .macros import installed_apps
                    return self._send(200, {"apps": [{"id": i, "name": n} for i, n in installed_apps()]})
                if path == "/api/frame":
                    frame = app.engine.frame
                    return self._send(200, {"mode": app.engine.mode,
                                            "frame": {k: C.to_hex(c) for k, c in frame.items()}})
                m = re.fullmatch(r"/api/profiles/(.+)", path)
                if m:
                    name = unquote(m.group(1))
                    return self._send(200, {"name": name, "profile": app.cfg.data["profiles"][name]})
                self._send(404, {"error": "not found"})
            except KeyError as e:
                self._send(404, {"error": f"not found: {e}"})

        def do_POST(self):
            self._write("POST")

        def do_PUT(self):
            self._write("PUT")

        def do_DELETE(self):
            self._write("DELETE")

        def _write(self, method):
            if not self._guard(True):
                return
            path = urlparse(self.path).path
            try:
                body = self._body() if method != "DELETE" else {}
                m = re.fullmatch(r"/api/profiles/([^/]+)(/rename)?", path)
                if m:
                    name = unquote(m.group(1))
                    if method == "PUT":
                        app.put_profile(name, body)
                    elif method == "DELETE":
                        app.delete_profile(name)
                    elif m.group(2):
                        app.rename_profile(name, body.get("to", ""))
                    return self._send(200, {"ok": True})
                if path == "/api/macros":
                    if method != "PUT":
                        return self._send(405, {"error": "method not allowed"})
                    app.put_macros(body)
                elif path == "/api/active":
                    app.set_active(body["name"])
                elif path == "/api/brightness":
                    app.set_brightness(body["value"])
                elif path == "/api/settings":
                    app.update_settings(body)
                elif path == "/api/capture/start":
                    app.capture_start(body.get("mode", "learn"))
                elif path == "/api/capture/stop":
                    return self._send(200, app.capture_stop())
                elif path == "/api/macro/test":
                    validate_profile({"macros": {"p1": body}})
                    acts = body.get("actions", [])
                    # launch errors (missing app, no terminal) come straight back to the caller
                    for a in acts:
                        if a.get("type") in ("command", "app") and len(acts) == 1:
                            app.macros.run_action(a)
                            return self._send(200, {"ok": True})
                    threading.Thread(target=lambda: [app.macros.run_action(a) for a in acts], daemon=True).start()
                elif path == "/api/identify":
                    keys = body.get("keys") or []
                    slots = [int(s) for s in body.get("slots") or []]
                    app.engine.identify(keys + slots, float(body.get("seconds", 2)))
                elif path == "/api/gnome-focus":
                    if method != "POST":
                        return self._send(405, {"error": "method not allowed"})
                    action = body.get("action", "install")
                    if action == "install":
                        return self._send(200, install_gnome_helper())
                    if action == "uninstall":
                        return self._send(200, uninstall_gnome_helper())
                    raise ValueError(f"unknown action {action!r}")
                elif path == "/api/open":
                    app.open_ui()
                else:
                    return self._send(404, {"error": "not found"})
                self._send(200, {"ok": True})
            except (KeyError, ValueError, TypeError, RuntimeError) as e:
                self._send(400, {"error": str(e)})
            except OSError as e:
                self._send(500, {"error": str(e)})

    return Handler


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="lumikeyd", description="Lumikey lighting service")
    ap.add_argument("--port", type=int, default=int(os.environ.get("LUMIKEY_PORT", DEFAULT_PORT)))
    a = ap.parse_args(argv)
    App(a.port).run()


if __name__ == "__main__":
    sys.exit(main())
