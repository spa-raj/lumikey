"""Settings and profiles, stored as JSON in ~/.config/lumikey/config.json."""

import copy
import json
import os
import tempfile
import threading

from .devices.sequencer import KEYS as SEQ_KEYS

CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "lumikey")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")

GROUPS = {
    "all": SEQ_KEYS,
    "letters": list("qwertyuiopasdfghjklzxcvbnm"),
    "numbers": list("1234567890"),
    "fkeys": [f"f{i}" for i in range(1, 13)],
    "pkeys": ["p1", "p2", "p3", "p4", "p5"],
    "wasd": ["w", "a", "s", "d"],
    "arrows": ["up", "down", "left", "right"],
    "numpad": ["numlock", "kpslash", "kpasterisk", "kpminus", "kp7", "kp8", "kp9", "kpplus",
               "kp4", "kp5", "kp6", "kp1", "kp2", "kp3", "kpenter", "kp0", "kpdot"],
    "nav": ["print", "scrolllock", "pause", "insert", "home", "pageup", "delete", "end", "pagedown"],
    "media": ["media_prev", "media_play", "media_stop", "media_next"],
    "modifiers": ["lshift", "rshift", "lctrl", "rctrl", "lalt", "ralt", "lmeta", "menu", "fn",
                  "capslock", "tab"],
    "typing": list("qwertyuiopasdfghjklzxcvbnm1234567890") + [
        "grave", "minus", "equal", "leftbrace", "rightbrace", "backslash", "semicolon",
        "apostrophe", "comma", "dot", "slash", "space", "enter", "backspace"],
}


def expand(selection):
    """Turn ['letters', 'esc', ...] into a list of key names (order kept, no dups).

    None (no "keys" in a layer) means the whole keyboard; [] means no keys yet.
    """
    out, seen = [], set()
    for item in (["all"] if selection is None else selection):
        for k in GROUPS.get(item, [item]):
            if k in SEQ_KEYS and k not in seen:
                seen.add(k)
                out.append(k)
    return out


def default_profiles():
    return {
        "OMEN Red": {
            "mode": "layers",
            "layers": [
                {"name": "Base", "effect": "static", "keys": ["all"], "params": {"color": "#e60012"}},
                {"name": "Macro keys", "effect": "static", "keys": ["pkeys"], "params": {"color": "#ffffff"}},
            ],
            "macros": {},
        },
        "Rainbow wave": {
            "mode": "hardware",
            "hardware": {"effect": "wave", "theme": "galaxy", "speed": "medium", "direction": "right"},
            "layers": [], "macros": {},
        },
        "Gaming": {
            "mode": "layers",
            "layers": [
                {"name": "Base", "effect": "static", "keys": ["all"], "params": {"color": "#140010"}},
                {"name": "WASD", "effect": "breathing", "keys": ["wasd", "arrows"],
                 "params": {"colors": ["#e60012"], "speed": "fast"}},
                {"name": "Ripples", "effect": "ripple", "keys": ["all"],
                 "params": {"theme": "rainbow", "speed": "medium", "size": "medium"}},
            ],
            "macros": {},
        },
        "Music": {
            "mode": "layers",
            "layers": [{"name": "Visualizer", "effect": "audio", "keys": ["all"], "params": {}}],
            "macros": {},
        },
        "Screen sync": {
            "mode": "layers",
            "layers": [{"name": "Ambient", "effect": "ambient", "keys": ["all"], "params": {}}],
            "macros": {},
        },
    }


DEFAULT = {
    "active": "OMEN Red",
    "brightness": 100,
    "fps": 30,
    "pkey_codes": {},       # "p1" -> evdev key code, learned with `lumikey learn`
    "omen_key_opens_app": True,
    "profiles": default_profiles(),
}


class Config:
    def __init__(self, path=CONFIG_FILE):
        self.path = path
        self.lock = threading.RLock()
        self.data = copy.deepcopy(DEFAULT)
        self.load()

    def load(self):
        try:
            with open(self.path) as f:
                data = json.load(f)
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            os.replace(self.path, self.path + ".broken")
            return
        with self.lock:
            merged = copy.deepcopy(DEFAULT)
            merged.update(data)
            if not merged.get("profiles"):
                merged["profiles"] = default_profiles()
            if merged["active"] not in merged["profiles"]:
                merged["active"] = next(iter(merged["profiles"]))
            self.data = merged

    def save(self):
        with self.lock:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(self.path), prefix=".config.")
            with os.fdopen(fd, "w") as f:
                json.dump(self.data, f, indent=2)
            os.replace(tmp, self.path)

    @property
    def active_profile(self):
        with self.lock:
            return self.data["profiles"][self.data["active"]]

    def snapshot(self):
        with self.lock:
            return copy.deepcopy(self.data)
