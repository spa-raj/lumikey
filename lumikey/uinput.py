"""A virtual keyboard through /dev/uinput, used to play macros."""

import fcntl
import os
import struct
import time

UI_SET_EVBIT = 0x40045564
UI_SET_KEYBIT = 0x40045565
UI_DEV_SETUP = 0x405C5503
UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502
EV_SYN, EV_KEY, SYN_REPORT = 0x00, 0x01, 0
EVENT = struct.Struct("llHHi")

# Names accepted in macros -> evdev key codes.
KEYS = {
    "esc": 1, "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "8": 9, "9": 10, "0": 11,
    "minus": 12, "equal": 13, "backspace": 14, "tab": 15, "q": 16, "w": 17, "e": 18, "r": 19,
    "t": 20, "y": 21, "u": 22, "i": 23, "o": 24, "p": 25, "leftbrace": 26, "rightbrace": 27,
    "enter": 28, "ctrl": 29, "lctrl": 29, "a": 30, "s": 31, "d": 32, "f": 33, "g": 34, "h": 35,
    "j": 36, "k": 37, "l": 38, "semicolon": 39, "apostrophe": 40, "grave": 41, "shift": 42,
    "lshift": 42, "backslash": 43, "z": 44, "x": 45, "c": 46, "v": 47, "b": 48, "n": 49, "m": 50,
    "comma": 51, "dot": 52, "slash": 53, "rshift": 54, "kpasterisk": 55, "alt": 56, "lalt": 56,
    "space": 57, "capslock": 58, "f1": 59, "f2": 60, "f3": 61, "f4": 62, "f5": 63, "f6": 64,
    "f7": 65, "f8": 66, "f9": 67, "f10": 68, "numlock": 69, "scrolllock": 70, "f11": 87,
    "f12": 88, "rctrl": 97, "print": 99, "ralt": 100, "home": 102, "up": 103, "pageup": 104,
    "left": 105, "right": 106, "end": 107, "down": 108, "pagedown": 109, "insert": 110,
    "delete": 111, "mute": 113, "volumedown": 114, "volumeup": 115, "pause": 119,
    "super": 125, "meta": 125, "lmeta": 125, "rmeta": 126, "menu": 127,
    "nextsong": 163, "playpause": 164, "previoussong": 165, "stopcd": 166,
    **{f"f{n}": 183 + n - 13 for n in range(13, 25)},
}
ALIASES = {"control": "ctrl", "win": "super", "cmd": "super", "return": "enter", "escape": "esc",
           "del": "delete", "pgup": "pageup", "pgdn": "pagedown", "arrowup": "up", "arrowdown": "down",
           "arrowleft": "left", "arrowright": "right", "-": "minus", "=": "equal", ".": "dot",
           ",": "comma", "/": "slash", ";": "semicolon", "'": "apostrophe", "`": "grave",
           "[": "leftbrace", "]": "rightbrace", "\\": "backslash", " ": "space"}

# US layout: character -> (key, shift)
_SHIFTED = {"!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8",
            "(": "9", ")": "0", "_": "minus", "+": "equal", "{": "leftbrace", "}": "rightbrace",
            "|": "backslash", ":": "semicolon", '"': "apostrophe", "~": "grave", "<": "comma",
            ">": "dot", "?": "slash"}


def key_code(name):
    n = name.strip().lower()
    n = ALIASES.get(n, n)
    if n not in KEYS:
        raise ValueError(f"unknown key {name!r}")
    return KEYS[n]


def char_to_key(ch):
    if ch == "\n":
        return "enter", False
    if ch == "\t":
        return "tab", False
    if ch.isalpha() and ch.isascii():
        return ch.lower(), ch.isupper()
    if ch in _SHIFTED:
        return _SHIFTED[ch], True
    n = ALIASES.get(ch, ch)
    if n in KEYS:
        return n, False
    raise ValueError(f"can't type {ch!r} with a US layout")


class VirtualKeyboard:
    def __init__(self, name=b"Lumikey macros", codes=None):
        self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        fcntl.ioctl(self.fd, UI_SET_EVBIT, EV_KEY)
        fcntl.ioctl(self.fd, UI_SET_EVBIT, EV_SYN)
        for code in (codes if codes is not None else set(KEYS.values())):
            fcntl.ioctl(self.fd, UI_SET_KEYBIT, code)
        setup = struct.pack("HHHH80sI", 0x03, 0x1209, 0x4C4B, 1, name[:79], 0)
        fcntl.ioctl(self.fd, UI_DEV_SETUP, setup)
        fcntl.ioctl(self.fd, UI_DEV_CREATE)
        time.sleep(0.2)  # let the desktop notice the new device

    def _emit(self, typ, code, value):
        os.write(self.fd, EVENT.pack(0, 0, typ, code, value))

    def key(self, code, value):
        self._emit(EV_KEY, code, value)
        self._emit(EV_SYN, SYN_REPORT, 0)

    def tap(self, codes, hold=0.012):
        for c in codes:
            self.key(c, 1)
        time.sleep(hold)
        for c in reversed(codes):
            self.key(c, 0)
        time.sleep(0.008)

    def combo(self, text):
        """Press a combination like 'ctrl+shift+t'."""
        self.tap([key_code(p) for p in text.split("+") if p])

    def type(self, text, delay=0.01):
        shift = KEYS["shift"]
        for ch in text:
            name, shifted = char_to_key(ch)
            self.tap(([shift] if shifted else []) + [KEYS[name]])
            if delay:
                time.sleep(delay)

    def close(self):
        if self.fd is not None:
            try:
                fcntl.ioctl(self.fd, UI_DEV_DESTROY)
            finally:
                os.close(self.fd)
                self.fd = None
