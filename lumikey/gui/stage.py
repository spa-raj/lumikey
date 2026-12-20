"""The keyboard stage: a live, glowing drawing of the OMEN Sequencer."""


import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
gi.require_version("Pango", "1.0")
from gi.repository import GObject, Gdk, Graphene, Gsk, Gtk, Pango  # noqa: E402

from .. import layout
from ..devices.sequencer import KEYS

LABELS = {
    "esc": "Esc", "grave": "`", "minus": "-", "equal": "=", "backspace": "Backspace", "tab": "Tab",
    "leftbrace": "[", "rightbrace": "]", "backslash": "\\", "capslock": "Caps", "semicolon": ";",
    "apostrophe": "'", "enter": "Enter", "lshift": "Shift", "rshift": "Shift", "comma": ",", "dot": ".",
    "slash": "/", "lctrl": "Ctrl", "rctrl": "Ctrl", "lmeta": "Win", "lalt": "Alt", "ralt": "Alt",
    "fn": "Fn", "menu": "Menu", "space": "", "print": "PrtSc", "scrolllock": "ScrLk", "pause": "Pause",
    "insert": "Ins", "home": "OMEN", "pageup": "PgUp", "delete": "Del", "end": "End", "pagedown": "PgDn",
    "up": "↑", "down": "↓", "left": "←", "right": "→", "numlock": "Num", "kpslash": "/",
    "kpasterisk": "*", "kpminus": "-", "kpplus": "+", "kpenter": "Enter", "kpdot": ".",
    "media_prev": "◂◂", "media_play": "▸", "media_stop": "■", "media_next": "▸▸",
}
WIDTH = {"backspace": 2, "tab": 1.5, "backslash": 1.5, "capslock": 1.75, "enter": 2.25, "lshift": 2.25,
         "rshift": 2.75, "space": 6.25, "lctrl": 1.25, "lmeta": 1.25, "lalt": 1.25, "ralt": 1.25,
         "fn": 1.25, "menu": 1.25, "rctrl": 1.25, "kp0": 2}
HEIGHT = {"kpplus": 2, "kpenter": 2}
GAP = 0.09  # key units between caps


def label(k):
    if k in LABELS:
        return LABELS[k]
    if k.startswith("kp"):
        return k[2:]
    return k.upper()


def _rect(k):
    x, y = layout.GEOMETRY[k]
    w, h = WIDTH.get(k, 1), HEIGHT.get(k, 1)
    return x - w / 2, y - h / 2, w, h


RECTS = {k: _rect(k) for k in KEYS}
_X0 = min(r[0] for r in RECTS.values())
_Y0 = min(r[1] for r in RECTS.values())
_X1 = max(r[0] + r[2] for r in RECTS.values())
_Y1 = max(r[1] + r[3] for r in RECTS.values())
PAD = 0.55
BOARD_W = _X1 - _X0 + PAD * 2
BOARD_H = _Y1 - _Y0 + PAD * 2


def _rgba(r, g, b, a=1.0):
    c = Gdk.RGBA()
    c.red, c.green, c.blue, c.alpha = r, g, b, a
    return c


def _rect(x, y, w, h):
    return Graphene.Rect().init(x, y, w, h)


_K = 0.7071067811865476  # conic weight for a quarter circle


def _rounded(x, y, w, h, r):
    """Rounded rectangle as a Gsk.Path (PyGObject can't safely build Gsk.RoundedRect)."""
    r = max(0.0, min(r, w / 2, h / 2))
    b = Gsk.PathBuilder.new()
    b.move_to(x + r, y)
    b.line_to(x + w - r, y)
    b.conic_to(x + w, y, x + w, y + r, _K)
    b.line_to(x + w, y + h - r)
    b.conic_to(x + w, y + h, x + w - r, y + h, _K)
    b.line_to(x + r, y + h)
    b.conic_to(x, y + h, x, y + h - r, _K)
    b.line_to(x, y + r)
    b.conic_to(x, y, x + r, y, _K)
    b.close()
    return b.to_path()


def _stop(offset, color):
    st = Gsk.ColorStop()
    st.offset = offset
    st.color = color
    return st


class Stage(Gtk.Widget):
    """Signals: key-pressed(name, button, shift), key-dragged(name)."""

    __gsignals__ = {
        "key-pressed": (GObject.SignalFlags.RUN_FIRST, None, (str, int, bool)),
        "key-dragged": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self):
        super().__init__(accessible_role=Gtk.AccessibleRole.IMG)
        self.colors = {}          # key -> (r, g, b) 0..255
        self.selected = set()
        self.hover = None
        self.accent = (0.21, 0.52, 0.89)
        self._scale, self._ox, self._oy = 1.0, 0.0, 0.0
        self.set_hexpand(True)
        self.set_vexpand(False)
        self._layouts = {}
        self.set_cursor(Gdk.Cursor.new_from_name("pointer"))
        self.add_css_class("lumikey-stage")

        click = Gtk.GestureClick(button=0)
        click.connect("pressed", self._on_press)
        self.add_controller(click)
        drag = Gtk.GestureDrag()
        drag.connect("drag-update", self._on_drag)
        self.add_controller(drag)
        self._drag_start = None
        drag.connect("drag-begin", self._on_drag_begin)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", lambda *_: self._set_hover(None))
        self.add_controller(motion)
        self.set_tooltip_text("")
        self.connect("query-tooltip", self._on_tooltip)
        self.set_has_tooltip(True)

        # keyboard access: arrows move between keys, Space/Enter selects
        self.set_focusable(True)
        self.update_property([Gtk.AccessibleProperty.LABEL],
                             ["Keyboard preview. Use the arrow keys to move between keys and Space to select."])
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_keynav)
        self.add_controller(keys)
        focus = Gtk.EventControllerFocus()
        focus.connect("enter", lambda *_: self._set_hover(self.hover or "esc"))
        focus.connect("leave", lambda *_: self._set_hover(None))
        self.add_controller(focus)

    # -- data -----------------------------------------------------------------
    def set_colors(self, colors):
        if colors != self.colors:
            self.colors = colors
            self.queue_draw()

    def set_selected(self, keys):
        self.selected = set(keys)
        self.queue_draw()

    def set_accent(self, rgb):
        self.accent = rgb
        self.queue_draw()

    # -- geometry ---------------------------------------------------------------
    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            return 360, 1100, -1, -1
        w = for_size if for_size > 0 else 1100
        h = int(max(150, min(w / BOARD_W * BOARD_H, 400)))
        return 150, h, -1, -1

    def _fit(self, w, h):
        s = min(w / BOARD_W, h / BOARD_H)
        self._scale = s
        self._ox = (w - BOARD_W * s) / 2 - (_X0 - PAD) * s
        self._oy = (h - BOARD_H * s) / 2 - (_Y0 - PAD) * s

    def key_at(self, px, py):
        s = self._scale
        if s <= 0:
            return None
        x = (px - self._ox) / s
        y = (py - self._oy) / s
        for k, (kx, ky, kw, kh) in RECTS.items():
            if kx <= x <= kx + kw and ky <= y <= ky + kh:
                return k
        return None

    # -- input ----------------------------------------------------------------
    def _on_press(self, gesture, n, x, y):
        k = self.key_at(x, y)
        if k:
            state = gesture.get_current_event_state()
            shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
            self.emit("key-pressed", k, gesture.get_current_button(), shift)

    def _on_drag_begin(self, gesture, x, y):
        self._drag_start = (x, y)
        self._drag_last = self.key_at(x, y)   # the click itself handles this key

    def _on_drag(self, gesture, dx, dy):
        if not self._drag_start:
            return
        k = self.key_at(self._drag_start[0] + dx, self._drag_start[1] + dy)
        if k and k != self._drag_last:
            self._drag_last = k
            self.emit("key-dragged", k)

    def _on_motion(self, ctl, x, y):
        self._set_hover(self.key_at(x, y))

    def _set_hover(self, k):
        if k != self.hover:
            self.hover = k
            self.queue_draw()

    def _on_keynav(self, ctl, keyval, keycode, state):
        name = Gdk.keyval_name(keyval) or ""
        if name in ("space", "Return", "KP_Enter") and self.hover:
            self.emit("key-pressed", self.hover, 1, bool(state & Gdk.ModifierType.SHIFT_MASK))
            return True
        moves = {"Left": (-1, 0), "Right": (1, 0), "Up": (0, -1), "Down": (0, 1)}
        if name not in moves:
            return False
        cur = self.hover or "esc"
        cx, cy = layout.GEOMETRY[cur]
        dx, dy = moves[name]
        best, bd = None, None
        for k in RECTS:
            x, y = layout.GEOMETRY[k]
            ax, ay = x - cx, y - cy
            if ax * dx + ay * dy <= 0.2:
                continue
            d = (ax * dx + ay * dy) + 2.5 * abs(ax * dy - ay * dx)
            if bd is None or d < bd:
                best, bd = k, d
        if best:
            self._set_hover(best)
            self.update_property([Gtk.AccessibleProperty.DESCRIPTION], [f"Key {best}"])
        return True

    def _on_tooltip(self, widget, x, y, keyboard, tooltip):
        k = self.key_at(x, y)
        if not k:
            return False
        c = self.colors.get(k)
        tooltip.set_text(f"{k}  #{c[0]:02x}{c[1]:02x}{c[2]:02x}" if c else k)
        return True

    # -- drawing --------------------------------------------------------------
    def _layout(self, text, size):
        key = (text, round(size, 1))
        lay = self._layouts.get(key)
        if lay is None:
            lay = self.create_pango_layout(text)
            fd = Pango.FontDescription.from_string("Sans")
            fd.set_absolute_size(size * Pango.SCALE)
            lay.set_font_description(fd)
            if len(self._layouts) > 600:
                self._layouts.clear()
            self._layouts[key] = lay
        return lay

    def do_snapshot(self, snap):
        w, h = self.get_width(), self.get_height()
        self._fit(w, h)
        s = self._scale
        bx, by = self._ox + (_X0 - PAD) * s, self._oy + (_Y0 - PAD) * s
        bw, bh = BOARD_W * s, BOARD_H * s
        board = _rounded(bx, by, bw, bh, 0.45 * s)

        snap.push_fill(board, Gsk.FillRule.WINDING)
        snap.append_color(_rgba(0.055, 0.058, 0.07), _rect(bx, by, bw, bh))
        # light pooling on the plate around each lit cap
        for k, (kx, ky, kw, kh) in RECTS.items():
            c = self.colors.get(k)
            if not c or c == (0, 0, 0):
                continue
            r, g, b = (v / 255 for v in c)
            cx, cy = self._ox + (kx + kw / 2) * s, self._oy + (ky + kh / 2) * s
            rx, ry = (kw / 2 + 0.75) * s, (kh / 2 + 0.75) * s
            snap.append_radial_gradient(
                _rect(cx - rx, cy - ry, rx * 2, ry * 2), Graphene.Point().init(cx, cy), rx, ry, 0.0, 1.0,
                [_stop(0, _rgba(r, g, b, 0.45)), _stop(0.55, _rgba(r, g, b, 0.13)), _stop(1, _rgba(r, g, b, 0))])
        snap.pop()
        snap.append_stroke(board, Gsk.Stroke.new(max(1.0, 0.03 * s)), _rgba(1, 1, 1, 0.06))

        fs = 0.24 * s
        ar, ag, ab = self.accent
        for k, (kx, ky, kw, kh) in RECTS.items():
            x, y = self._ox + (kx + GAP / 2) * s, self._oy + (ky + GAP / 2) * s
            cw, ch = (kw - GAP) * s, (kh - GAP) * s
            c = self.colors.get(k) or (0, 0, 0)
            r, g, b = (v / 255 for v in c)
            lit = max(r, g, b)
            # skirt, lit by the LED underneath
            snap.append_fill(_rounded(x, y, cw, ch, 0.14 * s), Gsk.FillRule.WINDING,
                             _rgba(0.10 + r * 0.55, 0.105 + g * 0.55, 0.12 + b * 0.55))
            # cap top
            inset = 0.08 * s
            tx, ty, tw, th = x + inset, y + inset * 0.6, cw - inset * 2, ch - inset * 2.1
            snap.push_fill(_rounded(tx, ty, tw, th, 0.1 * s), Gsk.FillRule.WINDING)
            snap.append_linear_gradient(
                _rect(tx, ty, tw, th), Graphene.Point().init(tx, ty), Graphene.Point().init(tx, ty + th),
                [_stop(0, _rgba(0.16 + r * 0.10, 0.165 + g * 0.10, 0.18 + b * 0.10)),
                 _stop(1, _rgba(0.115 + r * 0.06, 0.12 + g * 0.06, 0.135 + b * 0.06))])
            snap.pop()
            # legend, shining through in the LED colour
            text = label(k)
            if text:
                size = max(9.0, fs if len(text) <= 2 else fs * 0.78)
                lay = self._layout(text, size)
                _ink, logical = lay.get_pixel_extents()
                if len(text) <= 2 and kw <= 1.25:
                    lx = x + (cw - logical.width) / 2
                    ly = y + (ch - logical.height) / 2 - 0.03 * s
                else:
                    lx = x + inset + 0.07 * s
                    ly = y + inset + 0.02 * s
                mix = 0.35 + 0.65 * lit
                col = _rgba(min(1, 0.74 + (r - 0.74) * 0.55 * mix + 0.26 * lit),
                            min(1, 0.76 + (g - 0.76) * 0.55 * mix + 0.24 * lit),
                            min(1, 0.80 + (b - 0.80) * 0.55 * mix + 0.20 * lit))
                snap.save()
                snap.translate(Graphene.Point().init(lx, ly))
                snap.append_layout(lay, col)
                snap.restore()
            # selection / hover ring
            if k in self.selected or k == self.hover:
                sel = k in self.selected
                wdt = max(1.5, 0.055 * s) if sel else max(1.0, 0.035 * s)
                o = 0.03 * s + wdt / 2
                ring = _rounded(x - o, y - o, cw + 2 * o, ch + 2 * o, 0.16 * s)
                snap.append_stroke(ring, Gsk.Stroke.new(wdt), _rgba(ar, ag, ab, 1 if sel else 0.55))
