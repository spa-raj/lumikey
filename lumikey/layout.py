"""Canonical key names, physical geometry and code tables.

Every driver maps its own LED slots onto these canonical names, so effects can
be written once against (x, y) positions and work on any keyboard.

Positions are key centres in "key units" (1u = width of a letter key) on a
full-size ANSI board. Laptop keyboards reuse the same coordinates; effects only
care about relative position, so small differences don't matter.
"""

# name: (x, y)
GEOMETRY = {
    # function row
    "esc": (0.5, 0.0),
    "f1": (2.5, 0.0), "f2": (3.5, 0.0), "f3": (4.5, 0.0), "f4": (5.5, 0.0),
    "f5": (7.0, 0.0), "f6": (8.0, 0.0), "f7": (9.0, 0.0), "f8": (10.0, 0.0),
    "f9": (11.5, 0.0), "f10": (12.5, 0.0), "f11": (13.5, 0.0), "f12": (14.5, 0.0),
    "print": (15.75, 0.0), "scrolllock": (16.75, 0.0), "pause": (17.75, 0.0),
    "media_prev": (19.25, 0.0), "media_play": (20.25, 0.0),
    "media_stop": (21.25, 0.0), "media_next": (22.25, 0.0),
    # number row
    "grave": (0.5, 1.5),
    "1": (1.5, 1.5), "2": (2.5, 1.5), "3": (3.5, 1.5), "4": (4.5, 1.5), "5": (5.5, 1.5),
    "6": (6.5, 1.5), "7": (7.5, 1.5), "8": (8.5, 1.5), "9": (9.5, 1.5), "0": (10.5, 1.5),
    "minus": (11.5, 1.5), "equal": (12.5, 1.5), "backspace": (14.0, 1.5),
    "insert": (15.75, 1.5), "home": (16.75, 1.5), "pageup": (17.75, 1.5),
    "numlock": (19.25, 1.5), "kpslash": (20.25, 1.5), "kpasterisk": (21.25, 1.5), "kpminus": (22.25, 1.5),
    # top letter row
    "tab": (0.75, 2.5),
    "q": (2.0, 2.5), "w": (3.0, 2.5), "e": (4.0, 2.5), "r": (5.0, 2.5), "t": (6.0, 2.5),
    "y": (7.0, 2.5), "u": (8.0, 2.5), "i": (9.0, 2.5), "o": (10.0, 2.5), "p": (11.0, 2.5),
    "leftbrace": (12.0, 2.5), "rightbrace": (13.0, 2.5), "backslash": (14.25, 2.5),
    "delete": (15.75, 2.5), "end": (16.75, 2.5), "pagedown": (17.75, 2.5),
    "kp7": (19.25, 2.5), "kp8": (20.25, 2.5), "kp9": (21.25, 2.5), "kpplus": (22.25, 3.0),
    # home row
    "capslock": (0.875, 3.5),
    "a": (2.25, 3.5), "s": (3.25, 3.5), "d": (4.25, 3.5), "f": (5.25, 3.5), "g": (6.25, 3.5),
    "h": (7.25, 3.5), "j": (8.25, 3.5), "k": (9.25, 3.5), "l": (10.25, 3.5),
    "semicolon": (11.25, 3.5), "apostrophe": (12.25, 3.5), "hash": (13.25, 3.5), "enter": (13.875, 3.5),
    "kp4": (19.25, 3.5), "kp5": (20.25, 3.5), "kp6": (21.25, 3.5),
    # bottom letter row
    "lshift": (1.125, 4.5), "nonus_backslash": (1.75, 4.5),
    "z": (2.75, 4.5), "x": (3.75, 4.5), "c": (4.75, 4.5), "v": (5.75, 4.5), "b": (6.75, 4.5),
    "n": (7.75, 4.5), "m": (8.75, 4.5), "comma": (9.75, 4.5), "dot": (10.75, 4.5), "slash": (11.75, 4.5),
    "rshift": (13.625, 4.5), "up": (16.75, 4.5),
    "kp1": (19.25, 4.5), "kp2": (20.25, 4.5), "kp3": (21.25, 4.5), "kpenter": (22.25, 5.0),
    # space row
    "lctrl": (0.625, 5.5), "lmeta": (1.875, 5.5), "lalt": (3.125, 5.5), "space": (6.875, 5.5),
    "ralt": (10.625, 5.5), "fn": (11.875, 5.5), "rmeta": (11.875, 5.5), "menu": (13.125, 5.5),
    "rctrl": (14.375, 5.5),
    "left": (15.75, 5.5), "down": (16.75, 5.5), "right": (17.75, 5.5),
    "kp0": (19.75, 5.5), "kpdot": (21.25, 5.5),
    # OMEN Sequencer macro column
    "p1": (-1.25, 1.5), "p2": (-1.25, 2.5), "p3": (-1.25, 3.5), "p4": (-1.25, 4.5), "p5": (-1.25, 5.5),
}

# Linux evdev key codes (linux/input-event-codes.h) -> canonical name.
EVDEV_TO_NAME = {
    1: "esc", 2: "1", 3: "2", 4: "3", 5: "4", 6: "5", 7: "6", 8: "7", 9: "8", 10: "9", 11: "0",
    12: "minus", 13: "equal", 14: "backspace", 15: "tab",
    16: "q", 17: "w", 18: "e", 19: "r", 20: "t", 21: "y", 22: "u", 23: "i", 24: "o", 25: "p",
    26: "leftbrace", 27: "rightbrace", 28: "enter", 29: "lctrl",
    30: "a", 31: "s", 32: "d", 33: "f", 34: "g", 35: "h", 36: "j", 37: "k", 38: "l",
    39: "semicolon", 40: "apostrophe", 41: "grave", 42: "lshift", 43: "backslash",
    44: "z", 45: "x", 46: "c", 47: "v", 48: "b", 49: "n", 50: "m",
    51: "comma", 52: "dot", 53: "slash", 54: "rshift", 55: "kpasterisk", 56: "lalt", 57: "space",
    58: "capslock", 59: "f1", 60: "f2", 61: "f3", 62: "f4", 63: "f5", 64: "f6", 65: "f7",
    66: "f8", 67: "f9", 68: "f10", 69: "numlock", 70: "scrolllock",
    71: "kp7", 72: "kp8", 73: "kp9", 74: "kpminus", 75: "kp4", 76: "kp5", 77: "kp6",
    78: "kpplus", 79: "kp1", 80: "kp2", 81: "kp3", 82: "kp0", 83: "kpdot",
    86: "nonus_backslash", 87: "f11", 88: "f12", 96: "kpenter", 97: "rctrl", 98: "kpslash",
    99: "print", 100: "ralt", 102: "home", 103: "up", 104: "pageup", 105: "left", 106: "right",
    107: "end", 108: "down", 109: "pagedown", 110: "insert", 111: "delete", 119: "pause",
    125: "lmeta", 126: "rmeta", 127: "menu",
    163: "media_next", 164: "media_play", 165: "media_prev", 166: "media_stop",
}

ROWS = sorted({y for _, y in GEOMETRY.values()})


def position(name):
    """Return (x, y) for a key name, or None if it has no known position."""
    return GEOMETRY.get(name)


def bounds(names):
    pts = [GEOMETRY[n] for n in names if n in GEOMETRY]
    if not pts:
        return (0.0, 0.0, 1.0, 1.0)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))
