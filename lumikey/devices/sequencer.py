"""HP OMEN Sequencer (USB 03f0:1f41) lighting protocol.

Protocol facts come from two community projects, used as references only:
  * slysherz/lights-for-omen-sequencer  (per-key static colours, LED slot order)
  * simrat39/sequencer_lighting_linux    (built-in animations, themes, speeds)

Lighting lives on USB interface 2. Every packet is 64 bytes.

Per-key colours ("multizone"):
    09 00 01 00 ff ...          select lighting mode
    04 00 02 00 fc ea ...       begin colour upload
    04 01 12 00 ff x18 ...      zone enable mask
    05 0n LL 00 <LL red bytes>  n = 0,1,2 ; LL = 0x3c, 0x3c, 0x18
    06 0n LL 00 <green bytes>
    07 0n LL 00 <blue bytes>
    04 01 12 00 ff x18 ...      commit
  The 144 slots per channel are LED indices 0..143 (60 + 60 + 24).

Macro keys (decoded by RizwanNaasir/hp-sequenser from OMEN Gaming Hub):
  OMEN and P1-P5 all send KEY_F24. The keyboard also latches a code for the key:
    80 04 00 00 ...             query; reply 80 04 01 00 <code>   (16-20 = P1-P5, 32 = OMEN, ff = none)
    01 04 01 00 ff ...          clear the latch, so the next key can be reported
  Every command is answered on the same interface: <cmd> <index> .. .. ec ac (ok) or ec fa (rejected).

Built-in animations:
    09 00 01 00 ff ...
    03 <effect> 16 00 00 <theme> <ncolors-1> 00 00 00 <rgb x4> <speed> <size> <direction>
"""

import os
import select
import threading
import time

from .. import color as C
from . import hidraw

VENDOR = 0x03F0
PRODUCT = 0x1F41
LIGHTING_INTERFACE = 2
PACKET = 64
SLOTS = 144
CHUNKS = ((0, 60), (60, 60), (120, 24))

# LED slot -> canonical key name (see lumikey.layout). Slots not listed have no LED.
SLOT_TO_KEY = {
    0: "esc", 1: "grave", 2: "tab", 3: "capslock", 4: "lshift", 5: "lctrl",
    6: "f12", 7: "equal", 8: "f9", 9: "9", 10: "o", 11: "l", 12: "comma",
    13: "menu", 15: "left",
    16: "f1", 17: "1", 18: "q", 19: "a", 21: "lmeta", 22: "print",
    24: "f10", 25: "0", 26: "p", 27: "semicolon", 28: "dot", 30: "enter", 31: "down",
    32: "f2", 33: "2", 34: "w", 35: "s", 36: "z", 37: "lalt", 38: "scrolllock", 39: "backspace",
    40: "f11", 41: "minus", 42: "leftbrace", 43: "apostrophe", 44: "slash", 47: "right",
    48: "f3", 49: "3", 50: "e", 51: "d", 52: "x", 54: "pause", 55: "delete",
    57: "kp7", 58: "p1",
    60: "numlock", 61: "kp6",
    64: "f4", 65: "4", 66: "r", 67: "f", 68: "c", 69: "space", 70: "insert", 71: "end",
    73: "kp8", 74: "p2", 76: "kpslash", 77: "kp1",
    80: "f5", 81: "5", 82: "t", 83: "g", 84: "v", 86: "home", 87: "pagedown", 88: "media_stop",
    89: "kp9", 90: "p3", 92: "kpasterisk", 93: "kp2",
    96: "f6", 97: "6", 98: "y", 99: "h", 100: "b", 102: "pageup", 103: "rshift",
    104: "media_prev", 106: "p4", 108: "kpminus", 109: "kp3",
    112: "f7", 113: "7", 114: "u", 115: "j", 116: "n", 117: "ralt", 118: "rightbrace",
    119: "rctrl", 120: "media_play", 121: "kp4", 122: "p5", 124: "kpplus", 125: "kp0",
    128: "f8", 129: "8", 130: "i", 131: "k", 132: "m", 133: "fn", 134: "backslash",
    135: "up", 136: "media_next", 137: "kp5", 140: "kpenter", 141: "kpdot",
}
KEY_TO_SLOT = {v: k for k, v in SLOT_TO_KEY.items()}
KEYS = [SLOT_TO_KEY[s] for s in sorted(SLOT_TO_KEY)]

# ---- built-in (firmware) animations -------------------------------------
EFFECTS = {
    "color_cycle": 0x01,
    "starlight": 0x02,
    "breathing": 0x03,
    "ghosting": 0x04,     # reactive: pressed keys light up and fade
    "ripple": 0x05,       # reactive: rings spread from pressed keys
    "wave": 0x06,
    "line_streak": 0x07,  # reactive
    "raindrop": 0x08,
}
THEMES = {"custom": 0x01, "volcano": 0x02, "jungle": 0x03, "ocean": 0x04, "galaxy": 0x05}
GALAXY_EFFECTS = {"color_cycle", "wave"}
SPEEDS = {"slow": 0x00, "medium": 0x01, "fast": 0x02}
WAVE_DIRECTIONS = {"outwards": 0x00, "inwards": 0x01, "left": 0x02, "right": 0x03, "up": 0x04, "down": 0x05}
RIPPLE_SIZES = {"small": 0x00, "medium": 0x01, "big": 0x02}

MACRO_KEY_CODES = {16: "p1", 17: "p2", 18: "p3", 19: "p4", 20: "p5", 32: "omen"}
MACRO_KEYS = ("p1", "p2", "p3", "p4", "p5", "omen")
QUERY, QUERY_KEY_EVENT, CLEAR_EVENT, NO_EVENT = 0x80, 0x04, 0x01, 0xFF

MODE_SELECT = 0x09
UPLOAD_BEGIN = (0x04, 0x00, 0x02, 0x00, 0xFC, 0xEA)
ZONE_MASK = (0x04, 0x01, 0x12, 0x00) + (0xFF,) * 18


def _packet(prefix):
    p = bytearray(PACKET)
    p[: len(prefix)] = bytes(prefix)
    return p


def mode_packet(level=0xFF):
    return _packet((MODE_SELECT, 0x00, 0x01, 0x00, level & 0xFF))


def query_packet(index):
    return _packet((QUERY, index, 0x00, 0x00))


def clear_key_event_packet():
    return _packet((CLEAR_EVENT, QUERY_KEY_EVENT, 0x01, 0x00, 0xFF))


def frame_packets(colors, header=True):
    """Packets that set every LED. `colors` maps key name or slot -> (r, g, b)."""
    slots = [(0, 0, 0)] * SLOTS
    for k, c in colors.items():
        s = k if isinstance(k, int) else KEY_TO_SLOT.get(k)
        if s is not None and 0 <= s < SLOTS:
            slots[s] = (C.clamp(c[0]), C.clamp(c[1]), C.clamp(c[2]))
    out = []
    if header:
        out += [mode_packet(), _packet(UPLOAD_BEGIN), _packet(ZONE_MASK)]
    for channel, report in enumerate((0x05, 0x06, 0x07)):
        for n, (start, length) in enumerate(CHUNKS):
            p = _packet((report, n, length, 0x00))
            for i in range(length):
                p[4 + i] = slots[start + i][channel]
            out.append(p)
    if header:
        out.append(_packet(ZONE_MASK))
    return out


def effect_packets(effect, theme="ocean", colors=(), speed="medium",
                   direction="right", size="medium"):
    """Packets that start one of the keyboard's built-in animations."""
    if effect not in EFFECTS:
        raise ValueError(f"unknown effect {effect!r}; choose from {', '.join(EFFECTS)}")
    if theme not in THEMES:
        raise ValueError(f"unknown theme {theme!r}; choose from {', '.join(THEMES)}")
    if theme == "galaxy" and effect not in GALAXY_EFFECTS:
        raise ValueError("the galaxy theme only works with color_cycle and wave")
    if speed not in SPEEDS:
        raise ValueError(f"unknown speed {speed!r}; choose from {', '.join(SPEEDS)}")
    p = bytearray(PACKET)
    p[0] = 0x03
    p[1] = EFFECTS[effect]
    p[2] = 0x16
    p[5] = THEMES[theme]
    p[6] = 0x04
    if theme == "custom":
        cols = [C.parse(c) for c in colors][:4]
        if len(cols) < 2:
            raise ValueError("the custom theme needs 2 to 4 colours")
        p[6] = len(cols) - 1
        for i, c in enumerate(cols):
            p[10 + i * 3: 13 + i * 3] = bytes(C.clamp(x) for x in c)
    p[22] = SPEEDS[speed]
    if effect == "ripple":
        if size not in RIPPLE_SIZES:
            raise ValueError(f"unknown ripple size {size!r}")
        p[23] = RIPPLE_SIZES[size]
    if effect == "wave":
        if direction not in WAVE_DIRECTIONS:
            raise ValueError(f"unknown wave direction {direction!r}")
        p[24] = WAVE_DIRECTIONS[direction]
    return [mode_packet(), p]


def _reply(fd, cmd, index, timeout):
    """Wait for the keyboard's answer to one command, skipping answers to other packets."""
    end = time.monotonic() + timeout
    while True:
        left = end - time.monotonic()
        if left <= 0:
            return None
        ready, _, _ = select.select([fd], [], [], left)
        if not ready:
            return None
        try:
            data = os.read(fd, PACKET)
        except BlockingIOError:
            continue
        if len(data) >= 5 and data[0] == cmd and data[1] == index:
            return data


class Sequencer:
    name = "HP OMEN Sequencer"
    keys = KEYS

    def __init__(self, path=None):
        self.path = path or hidraw.find(VENDOR, PRODUCT, LIGHTING_INTERFACE)
        if not self.path:
            raise FileNotFoundError("HP OMEN Sequencer not found. Is it plugged in?")
        try:
            self.out = hidraw.HidrawWriter(self.path)
        except PermissionError as e:
            raise PermissionError(
                f"No permission to write {self.path}. Run the installer once "
                "(it adds a udev rule), then unplug and replug the keyboard."
            ) from e
        self._streaming = False
        self.lock = threading.RLock()   # keeps a key query from landing inside a colour upload
        try:
            self.out.write([clear_key_event_packet()])   # forget a key pressed before we started
        except OSError:
            pass

    def read_macro_key(self, timeout=0.06, tries=4):
        """Which macro key sent the last F24: 'p1'..'p5', 'omen', or None if the keyboard won't say."""
        with self.lock:
            fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK)
            try:
                code = None
                for _ in range(tries):
                    os.write(fd, bytes(query_packet(QUERY_KEY_EVENT)))
                    reply = _reply(fd, QUERY, QUERY_KEY_EVENT, timeout)
                    if reply is not None and reply[4] != NO_EVENT:
                        code = reply[4]
                        break
                    time.sleep(0.01)   # the F24 can arrive a moment before the code is latched
                if code is not None:
                    os.write(fd, bytes(clear_key_event_packet()))
                    _reply(fd, CLEAR_EVENT, QUERY_KEY_EVENT, timeout)
            finally:
                os.close(fd)
        return MACRO_KEY_CODES.get(code)

    def poll_macro_key(self):
        """Fast single-try poll of the macro key latch (used during chord detection)."""
        return self.read_macro_key(timeout=0.015, tries=1)

    @staticmethod
    def present():
        return hidraw.find(VENDOR, PRODUCT, LIGHTING_INTERFACE) is not None

    def input_nodes(self):
        return hidraw.input_nodes(VENDOR, PRODUCT)

    def set_colors(self, colors):
        """One-off per-key upload (full handshake)."""
        with self.lock:
            self.out.write(frame_packets(colors, header=True))
        self._streaming = True

    def stream_frame(self, colors):
        """Fast path for animation frames: after the first full upload only the
        nine colour packets plus the commit packet are sent."""
        if not self._streaming:
            self.set_colors(colors)
            return
        with self.lock:
            self.out.write(frame_packets(colors, header=False) + [_packet(ZONE_MASK)])

    def set_effect(self, effect, **kw):
        with self.lock:
            self.out.write(effect_packets(effect, **kw))
        self._streaming = False

    def close(self):
        self.out.close()
