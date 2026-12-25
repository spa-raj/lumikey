"""Settings and profiles, stored as JSON in ~/.config/lumikey/config.json."""

import copy
import json
import os
import tempfile
import threading

from .devices.sequencer import KEYS as SEQ_KEYS
from .layout import EVDEV_TO_NAME, GEOMETRY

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
    "macro_key": {"code": 194, "node_name": None},   # F24: OMEN and P1-P5 all send it
    "omen_key_opens_app": True,
    "macros": {},
    "profiles": default_profiles(),
}


MACRO_KEYS = ("p1", "p2", "p3", "p4", "p5", "omen")
MODIFIER_KEYS = ("ctrl", "alt", "shift", "super")
MOD_ALIASES = {
    "lctrl": "ctrl", "rctrl": "ctrl", "control": "ctrl",
    "lalt": "alt", "ralt": "alt",
    "lshift": "shift", "rshift": "shift",
    "lmeta": "super", "rmeta": "super", "meta": "super", "win": "super", "cmd": "super",
}
_REGULAR_KEYS = frozenset(
    k for k in (set(GEOMETRY) | set(EVDEV_TO_NAME.values()))
    if k not in MACRO_KEYS and k not in MOD_ALIASES and k != "fn"
)
_KEY_LABELS = {
    "ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "super": "Super",
    "p1": "P1", "p2": "P2", "p3": "P3", "p4": "P4", "p5": "P5", "omen": "OMEN",
    "esc": "Esc", "space": "Space", "enter": "Enter", "backspace": "Backspace",
    "tab": "Tab", "capslock": "CapsLock", "grave": "`", "minus": "-", "equal": "=",
    "leftbrace": "[", "rightbrace": "]", "backslash": "\\", "semicolon": ";",
    "apostrophe": "'", "comma": ",", "dot": ".", "slash": "/",
    "up": "Up", "down": "Down", "left": "Left", "right": "Right",
    "pageup": "PgUp", "pagedown": "PgDn", "insert": "Ins", "delete": "Del",
    "home": "Home", "end": "End", "print": "PrtSc", "pause": "Pause",
    "scrolllock": "ScrLk", "numlock": "NumLock", "menu": "Menu",
    "media_prev": "Prev", "media_play": "Play", "media_stop": "Stop", "media_next": "Next",
}
# 0.3.0 picked macros by gesture, before the per-key query was known.
_GESTURE_TO_KEY = {"press": "p1", "double": "p2", "hold": "p3",
                   "ctrl+press": "p4", "shift+press": "p5", "alt+press": "omen"}


def normalize_trigger(trigger):
    """Validate and canonicalize a macro trigger such as 'p1', 'p1+p2', 'ctrl+p1', or 'shift+0+1'."""
    if isinstance(trigger, str):
        raw = [p.strip().lower() for p in trigger.split("+")]
    else:
        raw = [str(p).strip().lower() for p in trigger]
    if not raw or any(not p for p in raw):
        raise ValueError("empty trigger")
    seen = set()
    for p in raw:
        canon = MOD_ALIASES.get(p, p)
        if canon not in MODIFIER_KEYS and canon not in MACRO_KEYS and canon not in _REGULAR_KEYS:
            raise ValueError(f"unknown trigger key {p!r}")
        seen.add(canon)
    mods = [k for k in MODIFIER_KEYS if k in seen]
    macros = [k for k in MACRO_KEYS if k in seen]
    regs = sorted(k for k in seen if k in _REGULAR_KEYS)
    total = len(mods) + len(macros) + len(regs)
    if total == 1:
        if len(macros) != 1:
            raise ValueError("a single-key trigger must be one of P1–P5 or OMEN")
    else:
        if not macros and not regs:
            raise ValueError("a combo must include at least one non-modifier key")
        if not mods and not macros:
            raise ValueError("a combo must include a modifier or a macro key (P1–P5 / OMEN)")
    return "+".join(mods + macros + regs)


def is_valid_trigger(trigger):
    if not isinstance(trigger, str):
        return False
    try:
        return normalize_trigger(trigger) == trigger
    except ValueError:
        return False


def trigger_parts(trigger):
    """Return (mods_frozenset, macros_frozenset, regular_keys_frozenset) for a trigger."""
    parts = normalize_trigger(trigger).split("+")
    return (
        frozenset(p for p in parts if p in MODIFIER_KEYS),
        frozenset(p for p in parts if p in MACRO_KEYS),
        frozenset(p for p in parts if p in _REGULAR_KEYS),
    )


def format_trigger(trigger):
    """Human-readable label for a trigger, e.g. 'ctrl+p1' -> 'Ctrl + P1'."""
    if trigger == "omen":
        return "OMEN key"
    out = []
    for p in str(trigger).split("+"):
        if p in _KEY_LABELS:
            out.append(_KEY_LABELS[p])
        elif p.startswith("kp"):
            out.append("Num " + p[2:].upper())
        else:
            out.append(p.upper())
    return " + ".join(out)


def _migrate(data):
    """Move 0.3.0's gesture macros back onto the keys they came from."""
    if not isinstance(data.get("macros"), dict):
        data["macros"] = {}
    for prof in data.get("profiles", {}).values():
        macros = prof.get("macros") or {}
        if all(is_valid_trigger(k) for k in macros):
            continue
        new = {k: v for k, v in macros.items() if is_valid_trigger(k)}
        extra = []
        for k, v in macros.items():
            if is_valid_trigger(k):
                continue
            key = _GESTURE_TO_KEY.get(k)
            if key and key not in new:
                new[key] = v
            else:
                extra.append(v)
        for v in extra:                       # other gestures take any key that's still free
            free = [k for k in MACRO_KEYS if k not in new]
            if not free:
                break
            new[free[0]] = v
        prof["macros"] = new
    for old in ("pkey_codes", "grab_nodes"):
        data.pop(old, None)


def all_active_triggers(data, profile_name=None):
    """Return the set of valid trigger strings that currently have an active macro (or OMEN default)."""
    if not isinstance(data, dict):
        return set()
    name = data.get("active") if profile_name is None else profile_name
    prof = (data.get("profiles") or {}).get(name) or {}
    keys = set(data.get("macros") or {}) | set(prof.get("macros") or {})
    out = {k for k in keys if is_valid_trigger(k) and resolve_macro(data, k, name) is not None}
    if data.get("omen_key_opens_app", True):
        out.add("omen")
    return out


def resolve_macro(data, key, profile_name=None):
    """Return the active macro for `key`, checking the profile override before global defaults.

    A profile entry with ``disabled: True`` suppresses any global default for that key.
    An entry with no actions (``actions: []``) does not block fallback to the global default
    or (for ``omen``) the ``omen_key_opens_app`` behaviour.
    """
    if not isinstance(data, dict):
        return None
    name = data.get("active") if profile_name is None else profile_name
    prof = (data.get("profiles") or {}).get(name) or {}
    pm = (prof.get("macros") or {}).get(key)
    if isinstance(pm, dict):
        if pm.get("disabled"):
            return None
        if pm.get("actions"):
            return pm
    gm = (data.get("macros") or {}).get(key)
    if isinstance(gm, dict) and not gm.get("disabled") and gm.get("actions"):
        return gm
    return None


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
            _migrate(merged)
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
