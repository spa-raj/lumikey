"""Small colour helpers. Colours are (r, g, b) tuples of ints 0-255."""

import colorsys

NAMED = {
    "black": (0, 0, 0), "off": (0, 0, 0), "white": (255, 255, 255),
    "red": (255, 0, 0), "green": (0, 255, 0), "blue": (0, 0, 255),
    "yellow": (255, 255, 0), "cyan": (0, 255, 255), "magenta": (255, 0, 255),
    "orange": (255, 100, 0), "purple": (140, 0, 255), "pink": (255, 60, 160),
    "omen": (230, 0, 18),
}


def parse(value):
    """Parse '#ff8800', 'ff8800', 'f80', 'red', [r, g, b] or (r, g, b)."""
    if isinstance(value, (list, tuple)) and len(value) == 3:
        return tuple(clamp(int(v)) for v in value)
    if not isinstance(value, str):
        raise ValueError(f"not a colour: {value!r}")
    v = value.strip().lower()
    if v in NAMED:
        return NAMED[v]
    if v.startswith("#"):
        v = v[1:]
    if len(v) == 3:
        v = "".join(c * 2 for c in v)
    if len(v) == 8:  # tolerate ARGB like the reference CLI (FFrrggbb)
        v = v[2:]
    if len(v) != 6 or any(c not in "0123456789abcdef" for c in v):
        raise ValueError(f"not a colour: {value!r}")
    return (int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16))


def to_hex(c):
    return "#%02x%02x%02x" % tuple(clamp(x) for x in c)


def clamp(x):
    return 0 if x < 0 else 255 if x > 255 else int(x)


def lerp(a, b, t):
    t = 0.0 if t < 0 else 1.0 if t > 1 else t
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def scale(c, k):
    return (c[0] * k, c[1] * k, c[2] * k)


def hsv(h, s=1.0, v=1.0):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return (r * 255, g * 255, b * 255)


def gradient(colors, t):
    """Sample a looping gradient through `colors` at t in [0, 1)."""
    n = len(colors)
    if n == 0:
        return (0, 0, 0)
    if n == 1:
        return colors[0]
    t = (t % 1.0) * n
    i = int(t)
    return lerp(colors[i % n], colors[(i + 1) % n], t - i)


def finalize(c, brightness=1.0):
    return (clamp(c[0] * brightness), clamp(c[1] * brightness), clamp(c[2] * brightness))
