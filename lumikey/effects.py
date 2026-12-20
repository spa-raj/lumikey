"""Software lighting effects.

Each effect lights one layer: a set of keys. Layers are stacked like in
OMEN Light Studio, so a wave can run on the letters while the macro column
breathes and the arrows react to key presses.

An effect returns {key: (r, g, b)} for the keys it lights. Keys it leaves out
are transparent and show the layer underneath.
"""

import math
import random

from . import color as C
from . import layout

RAINBOW = [(255, 0, 0), (255, 160, 0), (255, 255, 0), (0, 255, 0), (0, 160, 255), (0, 0, 255), (160, 0, 255)]
THEMES = {
    "rainbow": RAINBOW,
    "volcano": [(255, 30, 0), (255, 110, 0), (180, 0, 0), (255, 200, 40)],
    "jungle": [(0, 255, 40), (120, 255, 0), (0, 120, 30), (200, 255, 80)],
    "ocean": [(0, 80, 255), (0, 200, 255), (0, 255, 200), (20, 20, 160)],
    "galaxy": [(120, 0, 255), (255, 0, 200), (0, 60, 255), (255, 255, 255)],
    "omen": [(230, 0, 18), (255, 255, 255)],
}
SPEED_WORDS = {"slow": 0.5, "medium": 1.0, "fast": 2.0}

REGISTRY = {}


def effect(name):
    def deco(cls):
        cls.kind = name
        REGISTRY[name] = cls
        return cls
    return deco


def _speed(v, default=1.0):
    if v is None:
        return default
    if isinstance(v, str):
        return SPEED_WORDS.get(v, default)
    return max(0.05, float(v))


def _colors(params, default):
    if params.get("theme") and params["theme"] in THEMES:
        return THEMES[params["theme"]]
    cols = params.get("colors")
    if cols:
        return [C.parse(c) for c in cols]
    if params.get("color"):
        return [C.parse(params["color"])]
    return default


class Effect:
    animated = False
    reactive = False
    needs = ()           # "audio", "screen"
    PARAMS = {}          # name -> (type, default, extra) ; drives the UI form

    def __init__(self, keys, params=None):
        self.keys = [k for k in keys if k in layout.GEOMETRY]
        self.params = params or {}
        x0, y0, x1, y1 = layout.bounds(self.keys)
        self.box = (x0, y0, max(x1 - x0, 1e-6), max(y1 - y0, 1e-6))
        self.cx, self.cy = (x0 + x1) / 2, (y0 + y1) / 2
        self.setup()

    def setup(self):
        pass

    def norm(self, k):
        """Key position normalised to 0..1 inside this layer's bounding box."""
        x, y = layout.GEOMETRY[k]
        return (x - self.box[0]) / self.box[2], (y - self.box[1]) / self.box[3]

    def on_key(self, key, t):
        pass

    def render(self, t, ctx):
        raise NotImplementedError

    @classmethod
    def describe(cls):
        return {"kind": cls.kind, "animated": cls.animated, "reactive": cls.reactive,
                "needs": list(cls.needs), "params": cls.PARAMS, "doc": (cls.__doc__ or "").strip()}


@effect("static")
class Static(Effect):
    """One solid colour."""
    PARAMS = {"color": ["color", "#e60012"]}

    def render(self, t, ctx):
        c = C.parse(self.params.get("color", "#e60012"))
        return {k: c for k in self.keys}


@effect("perkey")
class PerKey(Effect):
    """Paint individual keys. Unpainted keys are transparent."""
    PARAMS = {"colors": ["keymap", {}]}

    def render(self, t, ctx):
        m = self.params.get("colors", {})
        return {k: C.parse(m[k]) for k in self.keys if k in m}


@effect("gradient")
class Gradient(Effect):
    """A still gradient across the keys."""
    PARAMS = {"colors": ["colors", ["#e60012", "#5000ff"]], "angle": ["number", 0, [0, 360, 5]]}

    def render(self, t, ctx):
        cols = _colors(self.params, [(230, 0, 18), (80, 0, 255)])
        a = math.radians(float(self.params.get("angle", 0)))
        dx, dy = math.cos(a), math.sin(a)
        out = {}
        for k in self.keys:
            u, v = self.norm(k)
            p = ((u - 0.5) * dx + (v - 0.5) * dy) / (abs(dx) + abs(dy)) + 0.5
            out[k] = _ramp(cols, p)
        return out


@effect("breathing")
class Breathing(Effect):
    """Fade in and out, moving through the colours on each breath."""
    animated = True
    PARAMS = {"colors": ["colors", ["#e60012"]], "theme": ["theme", ""], "speed": ["speed", "medium"]}

    def render(self, t, ctx):
        cols = _colors(self.params, [(230, 0, 18)])
        period = 4.0 / _speed(self.params.get("speed"))
        phase = t / period
        c = cols[int(phase) % len(cols)]
        level = (1 - math.cos(2 * math.pi * phase)) / 2
        c = C.scale(c, level ** 1.6)
        return {k: c for k in self.keys}


@effect("color_cycle")
class ColorCycle(Effect):
    """All keys smoothly change colour together."""
    animated = True
    PARAMS = {"colors": ["colors", []], "theme": ["theme", "rainbow"], "speed": ["speed", "medium"]}

    def render(self, t, ctx):
        cols = _colors(self.params, RAINBOW)
        c = C.gradient(cols, t * _speed(self.params.get("speed")) / (2.0 * len(cols)))
        return {k: c for k in self.keys}


@effect("wave")
class Wave(Effect):
    """Colours roll across the keyboard."""
    animated = True
    PARAMS = {"colors": ["colors", []], "theme": ["theme", "rainbow"], "speed": ["speed", "medium"],
              "direction": ["choice", "right", ["left", "right", "up", "down", "outwards", "inwards"]],
              "width": ["number", 1.0, [0.2, 4, 0.1]]}

    def render(self, t, ctx):
        cols = _colors(self.params, RAINBOW)
        d = self.params.get("direction", "right")
        width = float(self.params.get("width", 1.0))
        shift = t * _speed(self.params.get("speed")) * 0.35
        out = {}
        for k in self.keys:
            u, v = self.norm(k)
            if d == "right":
                p = -u
            elif d == "left":
                p = u
            elif d == "down":
                p = -v * 0.4
            elif d == "up":
                p = v * 0.4
            else:
                r = math.hypot((u - 0.5), (v - 0.5) * 0.35)
                p = -r if d == "outwards" else r
            out[k] = C.gradient(cols, p / width + shift)
        return out


@effect("starlight")
class Starlight(Effect):
    """Random keys twinkle like stars."""
    animated = True
    PARAMS = {"colors": ["colors", ["#ffffff"]], "theme": ["theme", ""], "background": ["color", "#000010"],
              "density": ["number", 0.08, [0.01, 0.5, 0.01]], "speed": ["speed", "medium"]}

    def setup(self):
        self.stars = {}   # key -> (start, colour)
        self.last = None

    def render(self, t, ctx):
        cols = _colors(self.params, [(255, 255, 255)])
        bg = C.parse(self.params.get("background", "#000010"))
        sp = _speed(self.params.get("speed"))
        life = 1.6 / sp
        dt = 0 if self.last is None else max(0.0, t - self.last)
        self.last = t
        rate = float(self.params.get("density", 0.08)) * len(self.keys) / life
        for _ in range(_poisson(rate * dt)):
            k = random.choice(self.keys) if self.keys else None
            if k and k not in self.stars:
                self.stars[k] = (t, random.choice(cols))
        out = {}
        for k in self.keys:
            s = self.stars.get(k)
            if s:
                a = (t - s[0]) / life
                if a >= 1:
                    del self.stars[k]
                    out[k] = bg
                    continue
                out[k] = C.lerp(bg, s[1], math.sin(math.pi * a))
            else:
                out[k] = bg
        return out


@effect("raindrop")
class Raindrop(Effect):
    """Drops fall down the columns."""
    animated = True
    PARAMS = {"colors": ["colors", ["#00a0ff"]], "theme": ["theme", ""], "background": ["color", "#000000"],
              "density": ["number", 0.6, [0.1, 3, 0.1]], "speed": ["speed", "medium"]}

    def setup(self):
        self.drops = []   # (x, start_time, colour)
        self.last = None
        xs = sorted({round(layout.GEOMETRY[k][0]) for k in self.keys})
        self.columns = xs or [0]

    def render(self, t, ctx):
        cols = _colors(self.params, [(0, 160, 255)])
        bg = C.parse(self.params.get("background", "#000000"))
        sp = _speed(self.params.get("speed"))
        dt = 0 if self.last is None else max(0.0, t - self.last)
        self.last = t
        for _ in range(_poisson(float(self.params.get("density", 0.6)) * sp * 4 * dt)):
            self.drops.append((random.choice(self.columns), t, random.choice(cols)))
        fall = 6.0 * sp  # rows per second
        y0, h = self.box[1], self.box[3]
        self.drops = [d for d in self.drops if (t - d[1]) * fall < h + 3]
        out = {k: bg for k in self.keys}
        for x, st, c in self.drops:
            head = y0 + (t - st) * fall
            for k in self.keys:
                kx, ky = layout.GEOMETRY[k]
                if abs(round(kx) - x) < 0.5:
                    dist = head - ky
                    if 0 <= dist < 2.5:
                        out[k] = C.lerp(out[k], c, 1 - dist / 2.5)
        return out


@effect("reactive")
class Reactive(Effect):
    """Interactive: pressed keys light up, then fade (Light Studio 'Interactive',
    firmware 'Ghosting')."""
    animated = True
    reactive = True
    PARAMS = {"color": ["color", "#ffffff"], "colors": ["colors", []], "theme": ["theme", ""],
              "background": ["color", ""], "fade": ["number", 0.8, [0.1, 5, 0.1]],
              "spread": ["number", 0.0, [0, 3, 0.25]]}

    def setup(self):
        self.hits = {}
        self.i = 0

    def on_key(self, key, t):
        if key in layout.GEOMETRY:
            self.i += 1
            self.hits[key] = (t, self.i)

    def render(self, t, ctx):
        cols = _colors(self.params, [C.parse(self.params.get("color", "#ffffff"))])
        bg = self.params.get("background")
        bg = C.parse(bg) if bg else None
        fade = float(self.params.get("fade", 0.8))
        spread = float(self.params.get("spread", 0.0))
        out = {k: bg for k in self.keys} if bg else {}
        for key, (st, i) in list(self.hits.items()):
            a = (t - st) / fade
            if a >= 1:
                del self.hits[key]
                continue
            c = cols[i % len(cols)]
            hx, hy = layout.GEOMETRY[key]
            for k in self.keys:
                kx, ky = layout.GEOMETRY[k]
                d = math.hypot(kx - hx, ky - hy)
                if d <= spread + 0.01:
                    w = (1 - a) * (1 - d / (spread + 1))
                    base = out.get(k) or (0, 0, 0)
                    out[k] = C.lerp(base, c, w)
        return out


@effect("ripple")
class Ripple(Effect):
    """Rings spread out from each key you press."""
    animated = True
    reactive = True
    PARAMS = {"colors": ["colors", []], "theme": ["theme", "rainbow"], "background": ["color", ""],
              "speed": ["speed", "medium"], "size": ["choice", "medium", ["small", "medium", "big"]],
              "width": ["number", 1.2, [0.3, 4, 0.1]]}

    def setup(self):
        self.rings = []
        self.i = 0

    def on_key(self, key, t):
        if key in layout.GEOMETRY:
            self.i += 1
            self.rings.append((layout.GEOMETRY[key], t, self.i))

    def render(self, t, ctx):
        cols = _colors(self.params, RAINBOW)
        bg = self.params.get("background")
        bg = C.parse(bg) if bg else None
        sp = _speed(self.params.get("speed")) * 9.0
        maxr = {"small": 4, "medium": 8, "big": 16}.get(self.params.get("size", "medium"), 8)
        w = float(self.params.get("width", 1.2))
        self.rings = [r for r in self.rings if (t - r[1]) * sp < maxr + w]
        out = {k: bg for k in self.keys} if bg else {}
        for (hx, hy), st, i in self.rings:
            radius = (t - st) * sp
            life = 1 - radius / (maxr + w)
            c = cols[i % len(cols)]
            for k in self.keys:
                kx, ky = layout.GEOMETRY[k]
                d = abs(math.hypot(kx - hx, (ky - hy) * 1.1) - radius)
                if d < w:
                    base = out.get(k) or (0, 0, 0)
                    out[k] = C.lerp(base, c, (1 - d / w) * life)
        return out


@effect("line_streak")
class LineStreak(Effect):
    """A streak shoots along the row of each pressed key."""
    animated = True
    reactive = True
    PARAMS = {"colors": ["colors", ["#00ffff"]], "theme": ["theme", ""], "background": ["color", ""],
              "speed": ["speed", "medium"]}

    def setup(self):
        self.streaks = []
        self.i = 0

    def on_key(self, key, t):
        if key in layout.GEOMETRY:
            self.i += 1
            self.streaks.append((layout.GEOMETRY[key], t, self.i))

    def render(self, t, ctx):
        cols = _colors(self.params, [(0, 255, 255)])
        bg = self.params.get("background")
        bg = C.parse(bg) if bg else None
        sp = _speed(self.params.get("speed")) * 22.0
        self.streaks = [s for s in self.streaks if (t - s[1]) * sp < 26]
        out = {k: bg for k in self.keys} if bg else {}
        for (hx, hy), st, i in self.streaks:
            reach = (t - st) * sp
            c = cols[i % len(cols)]
            for k in self.keys:
                kx, ky = layout.GEOMETRY[k]
                if abs(ky - hy) < 0.3:
                    d = abs(abs(kx - hx) - reach)
                    if d < 1.5:
                        base = out.get(k) or (0, 0, 0)
                        out[k] = C.lerp(base, c, 1 - d / 1.5)
        return out


@effect("audio")
class Audio(Effect):
    """Music visualizer: each column is a frequency band of what is playing."""
    animated = True
    needs = ("audio",)
    PARAMS = {"colors": ["colors", ["#00ff40", "#ffff00", "#ff0000"]], "theme": ["theme", ""],
              "background": ["color", "#000000"], "sensitivity": ["number", 1.0, [0.2, 4, 0.1]],
              "style": ["choice", "bars", ["bars", "pulse"]]}

    def render(self, t, ctx):
        cols = _colors(self.params, [(0, 255, 64), (255, 255, 0), (255, 0, 0)])
        bg = C.parse(self.params.get("background", "#000000"))
        sens = float(self.params.get("sensitivity", 1.0))
        bands = ctx.audio_bands() if ctx else []
        if not bands:
            return {k: bg for k in self.keys}
        out = {}
        if self.params.get("style") == "pulse":
            level = min(1.0, sum(bands) / len(bands) * sens * 1.5)
            c = _ramp(cols, level)
            return {k: C.lerp(bg, c, level) for k in self.keys}
        n = len(bands)
        for k in self.keys:
            u, v = self.norm(k)
            level = min(1.0, bands[min(n - 1, int(u * n))] * sens)
            height = 1 - v   # bottom row = 0
            if height <= level:
                out[k] = _ramp(cols, height)
            else:
                out[k] = bg
        return out


@effect("ambient")
class Ambient(Effect):
    """Screen sync: keys take the colours of the matching part of your screen."""
    animated = True
    needs = ("screen",)
    PARAMS = {"saturation": ["number", 1.3, [0.5, 3, 0.1]], "smoothing": ["number", 0.6, [0, 0.95, 0.05]],
              "mode": ["choice", "zones", ["zones", "average"]]}

    def setup(self):
        self.prev = {}

    def render(self, t, ctx):
        img = ctx.screen_image() if ctx else None
        if not img:
            return {}
        w, h, px = img
        sat = float(self.params.get("saturation", 1.3))
        sm = float(self.params.get("smoothing", 0.6))
        avg = None
        if self.params.get("mode") == "average":
            n = w * h
            avg = (sum(px[i] for i in range(0, len(px), 3)) / n,
                   sum(px[i] for i in range(1, len(px), 3)) / n,
                   sum(px[i] for i in range(2, len(px), 3)) / n)
        out = {}
        for k in self.keys:
            if avg:
                c = avg
            else:
                u, v = self.norm(k)
                x = min(w - 1, int(u * w))
                y = min(h - 1, int(v * h))
                i = (y * w + x) * 3
                c = (px[i], px[i + 1], px[i + 2])
            c = _saturate(c, sat)
            p = self.prev.get(k)
            if p:
                c = C.lerp(c, p, sm)
            self.prev[k] = c
            out[k] = c
        return out


def _ramp(cols, p):
    """Non-looping gradient: p=0 -> first colour, p=1 -> last colour."""
    if len(cols) == 1:
        return cols[0]
    p = 0.0 if p < 0 else 1.0 if p > 1 else p
    x = p * (len(cols) - 1)
    i = min(int(x), len(cols) - 2)
    return C.lerp(cols[i], cols[i + 1], x - i)


def _saturate(c, k):
    m = (c[0] + c[1] + c[2]) / 3
    return tuple(C.clamp(m + (v - m) * k) for v in c)


def _poisson(lam):
    if lam <= 0:
        return 0
    n, p, l = 0, 1.0, math.exp(-min(lam, 50))
    while True:
        p *= random.random()
        if p < l:
            return n
        n += 1


def create(kind, keys, params=None):
    if kind not in REGISTRY:
        raise ValueError(f"unknown effect {kind!r}; choose from {', '.join(REGISTRY)}")
    return REGISTRY[kind](keys, params)
