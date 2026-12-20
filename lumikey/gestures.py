"""Turn presses of the shared macro key into gestures.

The OMEN Sequencer's OMEN and P1-P5 keys all send the same key (F24), so Lumikey
tells macros apart by how the key is pressed instead of which key it was:

    press, double, hold     and the same with Ctrl, Shift or Alt held:
    ctrl+press, ctrl+double, ctrl+hold, shift+..., alt+...
"""

import threading
import time

GESTURES = ("press", "double", "hold")
MODIFIERS = ("", "ctrl", "shift", "alt")
TRIGGERS = [f"{m}+{g}" if m else g for m in MODIFIERS for g in GESTURES]
LABELS = {t: (t.split("+")[0].capitalize() + " + " if "+" in t else "") +
          {"press": "press", "double": "double press", "hold": "press and hold"}[t.split("+")[-1]]
          for t in TRIGGERS}
LABELS = {k: v[0].upper() + v[1:] for k, v in LABELS.items()}

# The six keys' old names, mapped onto gestures when an older profile is loaded.
LEGACY = {"p1": "press", "p2": "double", "p3": "hold",
          "p4": "ctrl+press", "p5": "shift+press", "omen": "alt+press"}

MOD_KEYS = {29: "ctrl", 97: "ctrl", 42: "shift", 54: "shift", 56: "alt", 100: "alt"}
MACRO_KEY_CODE = 194   # KEY_F24


class Modifiers:
    """Tracks which modifiers are held, across all of the keyboard's input nodes."""

    def __init__(self):
        self.down = set()

    def key(self, code, value):
        m = MOD_KEYS.get(code)
        if m is None:
            return False
        if value:
            self.down.add(code)
        else:
            self.down.discard(code)
        return True

    def prefix(self):
        held = {MOD_KEYS[c] for c in self.down}
        for m in ("ctrl", "shift", "alt"):   # one modifier wins, in this order
            if m in held:
                return m
        return ""


class GestureDetector:
    """Feed it the macro key's presses; it calls fire(trigger, pressed).

    pressed is True when a gesture starts. For "hold" it is followed by
    fire(trigger, False) on release, so "repeat while held" macros can stop.
    `wanted(trigger)` says whether a macro exists, so a lone press fires at once
    when there's no double press or hold to wait for.
    """

    def __init__(self, fire, wanted=lambda t: True, hold_s=0.45, double_s=0.3):
        self.fire = fire
        self.wanted = wanted
        self.hold_s = hold_s
        self.double_s = double_s
        self.lock = threading.Lock()
        self._down_at = None
        self._mod = ""
        self._holding = None
        self._pending = None      # (mod, timer) waiting to see if a second tap follows
        self._seq = 0

    @staticmethod
    def name(mod, gesture):
        return f"{mod}+{gesture}" if mod else gesture

    def key(self, down, mod=""):
        with self.lock:
            if down:
                self._press(mod)
            else:
                self._release()

    def _press(self, mod):
        if self._down_at is not None:      # autorepeat or a missed release
            return
        self._down_at = time.monotonic()
        self._mod = mod
        self._seq += 1
        seq = self._seq
        if self._pending and self._pending[0] == mod:
            self._pending[1].cancel()
            self._pending = None
            self._down_at = None           # second tap: done, ignore its release
            self._call(self.name(mod, "double"), True)
            return
        if self._pending:                   # a different modifier: settle the old tap first
            self._pending[1].cancel()
            self._call(self.name(self._pending[0], "press"), True)
            self._pending = None
        if not self.wanted(self.name(mod, "double")) and not self.wanted(self.name(mod, "hold")):
            self._down_at = None
            self._call(self.name(mod, "press"), True)
            return
        if self.wanted(self.name(mod, "hold")):
            t = threading.Timer(self.hold_s, self._hold_timeout, args=(seq,))
            t.daemon = True
            t.start()

    def _hold_timeout(self, seq):
        with self.lock:
            if self._down_at is not None and seq == self._seq and not self._holding:
                self._holding = self.name(self._mod, "hold")
                self._call(self._holding, True)

    def _release(self):
        if self._down_at is None:
            return
        self._down_at = None
        if self._holding:
            trig, self._holding = self._holding, None
            self._call(trig, False)
            return
        mod = self._mod
        if self.wanted(self.name(mod, "double")):
            t = threading.Timer(self.double_s, self._double_timeout, args=(mod,))
            t.daemon = True
            self._pending = (mod, t)
            t.start()
        else:
            self._call(self.name(mod, "press"), True)

    def _double_timeout(self, mod):
        with self.lock:
            if self._pending and self._pending[0] == mod:
                self._pending = None
                self._call(self.name(mod, "press"), True)

    def _call(self, trigger, pressed):
        threading.Thread(target=self.fire, args=(trigger, pressed), daemon=True).start()
