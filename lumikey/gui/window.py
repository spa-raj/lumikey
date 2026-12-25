"""Main window."""

import copy
import json
import random
import subprocess
import time

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from .. import __version__
from .. import color as C
from .. import effects as E
from ..config import GROUPS, MACRO_KEYS, expand, format_trigger
from ..devices import sequencer as SEQ
from .client import Client, ServiceDown
from .stage import Stage

APP_ID = "io.github.spa_raj.Lumikey"

EFFECT_NAMES = {
    "static": "Solid colour", "perkey": "Paint keys", "gradient": "Gradient", "breathing": "Breathing",
    "color_cycle": "Colour cycle", "wave": "Wave", "starlight": "Starlight", "raindrop": "Raindrop",
    "reactive": "Light on keypress", "ripple": "Ripple", "line_streak": "Line streak",
    "audio": "Music visualizer", "ambient": "Screen sync", "ghosting": "Ghosting",
}
GROUP_NAMES = {"all": "Whole keyboard", "letters": "Letters", "numbers": "Number row", "fkeys": "F1–F12",
               "pkeys": "P1–P5", "wasd": "WASD", "arrows": "Arrows", "numpad": "Numpad",
               "nav": "Navigation", "media": "Media", "modifiers": "Modifiers", "typing": "Typing area"}
PARAM_NAMES = {"color": "Colour", "colors": "Colours", "theme": "Palette", "speed": "Speed",
               "direction": "Direction", "width": "Width", "background": "Background",
               "density": "Density", "fade": "Fade time", "spread": "Spread", "size": "Size",
               "angle": "Angle", "sensitivity": "Sensitivity", "style": "Style",
               "saturation": "Saturation", "smoothing": "Smoothing", "mode": "Area"}
EFFECT_HELP = {
    "static": "One colour on every chosen key.", "perkey": "Paint keys one by one.",
    "gradient": "A still blend from one colour to the next.", "breathing": "Fades in and out.",
    "color_cycle": "All keys change colour together.", "wave": "Colours roll across the keys.",
    "starlight": "Random keys twinkle.", "raindrop": "Drops fall down the columns.",
    "reactive": "Keys light up when you press them, then fade.", "ripple": "Rings spread from each key you press.",
    "line_streak": "A streak shoots along the row you type on.",
    "audio": "Columns bounce to what's playing.", "ambient": "Keys match the colours on your screen.",
}
TRIGGERS = ["p1", "p2", "p3", "p4", "p5", "omen"]
TRIGGER_LABELS = {"p1": "P1", "p2": "P2", "p3": "P3", "p4": "P4", "p5": "P5", "omen": "OMEN key"}
ACTION_NAMES = {"combo": "Key combination", "text": "Type text", "key": "Single key", "delay": "Wait",
                "app": "Open app", "command": "Run command", "profile": "Switch profile",
                "brightness": "Set brightness"}
MACRO_MODES = {"once": "Play once", "while_held": "Repeat while held", "toggle": "Toggle repeat"}

# Preview of the keyboard's onboard animations, drawn with the software effects.
HW_PREVIEW = {"color_cycle": "color_cycle", "starlight": "starlight", "breathing": "breathing",
              "ghosting": "reactive", "ripple": "ripple", "wave": "wave", "line_streak": "line_streak",
              "raindrop": "raindrop"}


def pretty(s):
    return s.replace("_", " ").capitalize()


def rgba(hexstr):
    c = Gdk.RGBA()
    c.parse(hexstr or "#000000")
    return c


def to_hex(rgba_):
    return "#%02x%02x%02x" % (round(rgba_.red * 255), round(rgba_.green * 255), round(rgba_.blue * 255))


def combo_row(title, options, current, on_change, labels=None, subtitle=None):
    labels = labels or {}
    row = Adw.ComboRow(title=title)
    if subtitle:
        row.set_subtitle(subtitle)
    row.set_model(Gtk.StringList.new([labels.get(o, pretty(o)) for o in options]))
    if current in options:
        row.set_selected(options.index(current))
    row.connect("notify::selected", lambda r, _: on_change(options[r.get_selected()])
                if r.get_selected() < len(options) else None)
    return row


def color_button(hexstr, on_change, tooltip=None):
    b = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False))
    b.set_rgba(rgba(hexstr))
    b.set_valign(Gtk.Align.CENTER)
    if tooltip:
        b.set_tooltip_text(tooltip)
    b.update_property([Gtk.AccessibleProperty.LABEL], [tooltip or "Choose colour"])
    b.connect("notify::rgba", lambda w, _: on_change(to_hex(w.get_rgba())))
    return b


def icon_button(icon, tooltip, cb, flat=True):
    b = Gtk.Button(icon_name=icon, tooltip_text=tooltip, valign=Gtk.Align.CENTER)
    if flat:
        b.add_css_class("flat")
    b.update_property([Gtk.AccessibleProperty.LABEL], [tooltip])
    b.connect("clicked", lambda *_: cb())
    return b


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Lumikey")
        self.set_default_size(1180, 860)
        self.set_size_request(380, 500)
        self.api = Client()
        self.S = None            # service state
        self.P = None            # active profile (edited copy)
        self.M = {}              # global default macros (edited copy)
        self.active_layer = -1
        self.brush = "#e60012"
        self._save_src = None
        self._save_macros_src = None
        self._macro_scope = "global"
        self._rebuilding = False
        self._frame_busy = False
        self._preview = None     # (spec json, effect) for onboard-effect preview
        self._t0 = time.monotonic()
        self._load_css()

        self.toasts = Adw.ToastOverlay()
        self.set_content(self.toasts)
        self.outer = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.toasts.set_child(self.outer)

        self._build_offline()
        self._build_main()
        self.outer.set_visible_child_name("loading")

        sm = Adw.StyleManager.get_default()
        if hasattr(sm, "get_accent_color_rgba"):
            sm.connect("notify::accent-color", lambda *_: self._apply_accent())
        self._apply_accent()

        self.refresh(full=True)
        GLib.timeout_add(66, self._tick)
        GLib.timeout_add_seconds(3, self._poll_state)
        GLib.timeout_add(700, self._poll_settings)

    # ------------------------------------------------------------------ chrome
    def _load_css(self):
        css = Gtk.CssProvider()
        text = ("""
            .stage-frame { background: #08090b; border-radius: 18px; padding: 14px; }
            .stage-caption { color: alpha(white, 0.6); font-size: 0.9em; }
            .group-chip { padding: 2px 12px; border-radius: 99px; min-height: 26px; }
            .layer-tag { font-size: 0.85em; }
        """)
        if hasattr(css, "load_from_string"):
            css.load_from_string(text)
        else:
            css.load_from_data(text, -1)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def _apply_accent(self):
        sm = Adw.StyleManager.get_default()
        if hasattr(sm, "get_accent_color_rgba"):
            c = sm.get_accent_color_rgba()
            self.stage.set_accent((c.red, c.green, c.blue))
        else:
            self.stage.set_accent((0.21, 0.52, 0.89))

    def _build_offline(self):
        loading = Adw.ToolbarView()
        loading.add_top_bar(Adw.HeaderBar())
        sp = Gtk.Spinner(spinning=True, width_request=32, height_request=32,
                         halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        loading.set_content(sp)
        self.outer.add_named(loading, "loading")

        off = Adw.ToolbarView()
        off.add_top_bar(Adw.HeaderBar())
        page = Adw.StatusPage(icon_name="input-keyboard-symbolic", title="Lumikey isn't running",
                              description="Lumikey's background service talks to the keyboard. Start it to change your lighting.")
        btn = Gtk.Button(label="Start Lumikey", halign=Gtk.Align.CENTER)
        btn.add_css_class("pill")
        btn.add_css_class("suggested-action")
        btn.connect("clicked", self._start_service)
        page.set_child(btn)
        off.set_content(page)
        self.outer.add_named(off, "offline")

    def _start_service(self, *_):
        try:
            subprocess.Popen(["systemctl", "--user", "start", "lumikey.service"])
        except OSError as e:
            self.toast(str(e))
        GLib.timeout_add(1200, lambda: (self.refresh(full=True), False)[1])

    def _build_main(self):
        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        self.stack = Adw.ViewStack()
        sw = Adw.ViewSwitcher(stack=self.stack, policy=Adw.ViewSwitcherPolicy.WIDE)
        hb.set_title_widget(sw)

        # profile switcher
        self.profile_btn = Gtk.MenuButton(tooltip_text="Profiles", always_show_arrow=True)
        self.profile_label = Gtk.Label(label="Profile", ellipsize=3, max_width_chars=18)
        self.profile_btn.set_child(self.profile_label)
        self.profile_pop = Gtk.Popover()
        self.profile_btn.set_popover(self.profile_pop)
        hb.pack_start(self.profile_btn)

        # main menu
        menu = Gio.Menu()
        menu.append("Open web panel", "win.web")
        menu.append("About Lumikey", "win.about")
        mb = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, tooltip_text="Main menu")
        hb.pack_end(mb)
        for name, cb in (("web", self._open_web), ("about", self._about)):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda *_a, f=cb: f())
            self.add_action(a)

        # brightness
        self.bright_btn = Gtk.MenuButton(icon_name="display-brightness-symbolic", tooltip_text="Brightness")
        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=6, margin_bottom=6,
                      margin_start=6, margin_end=6)
        box.append(Gtk.Label(label="Brightness", xalign=0, css_classes=["heading"]))
        self.bright = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        self.bright.set_size_request(220, -1)
        self.bright.set_draw_value(True)
        self.bright.set_value_pos(Gtk.PositionType.RIGHT)
        self.bright.connect("value-changed", self._on_brightness)
        box.append(self.bright)
        pop.set_child(box)
        self.bright_btn.set_popover(pop)
        hb.pack_end(self.bright_btn)
        tv.add_top_bar(hb)
        self.update_banner = Adw.Banner(button_label="Restart")
        self.update_banner.connect("button-clicked", self._restart)
        tv.add_top_bar(self.update_banner)

        # stage
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, css_classes=["stage-frame"],
                        margin_start=18, margin_end=18, margin_top=6, margin_bottom=6)
        self.stage = Stage()
        self.stage.connect("key-pressed", self._on_key_pressed)
        self.stage.connect("key-dragged", self._on_key_dragged)
        frame.append(self.stage)
        capbox = Gtk.Box(spacing=8)
        self.status_dot = Gtk.Label(label="●")
        self.status_label = Gtk.Label(xalign=0, css_classes=["stage-caption"], hexpand=True)
        self.hint_label = Gtk.Label(xalign=1, css_classes=["stage-caption"])
        capbox.append(self.status_dot)
        capbox.append(self.status_label)
        capbox.append(self.hint_label)
        frame.append(capbox)
        clamp = Adw.Clamp(maximum_size=1400, child=frame)
        self.stage_reveal = Gtk.Revealer(child=clamp, reveal_child=True,
                                         transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
        content.append(self.stage_reveal)

        self.light_page = Adw.PreferencesPage()
        self.macro_page = Adw.PreferencesPage()
        self.settings_page = Adw.PreferencesPage()
        self.stack.add_titled_with_icon(self.light_page, "lighting", "Lighting", "keyboard-brightness-symbolic")
        self.stack.add_titled_with_icon(self.macro_page, "macros", "Macros", "input-keyboard-symbolic")
        self.stack.add_titled_with_icon(self.settings_page, "settings", "Settings", "emblem-system-symbolic")
        self.stack.set_vexpand(True)
        self.stack.connect("notify::visible-child-name", lambda st, _: self.stage_reveal.set_reveal_child(
            st.get_visible_child_name() != "settings"))
        content.append(self.stack)
        tv.set_content(content)

        bar = Adw.ViewSwitcherBar(stack=self.stack)
        tv.add_bottom_bar(bar)
        bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 640sp"))
        bp.add_setter(sw, "visible", False)
        bp.add_setter(bar, "reveal", True)
        self.add_breakpoint(bp)
        self.outer.add_named(tv, "main")

    # ----------------------------------------------------------------- service
    def toast(self, msg):
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(str(msg)), timeout=3))

    def refresh(self, full=False):
        def done(st):
            first = self.S is None
            self.S = st
            self._check_version(st.get("version"))
            if full or first or self.P is None:
                self._take_profile()
                self.rebuild_all()
            else:
                self._update_header()
                self._fill_settings_status()
                self._update_gesture_row()
            self.outer.set_visible_child_name("main")

        def fail(e):
            if isinstance(e, ServiceDown):
                self.S = None
                self.outer.set_visible_child_name("offline")
            else:
                self.toast(e)
        self.api.call("GET", "/api/state", done=done, fail=fail)

    def _check_version(self, service_version):
        if service_version and service_version != __version__ and not self.update_banner.get_revealed():
            self.update_banner.set_title(f"Lumikey was updated to {GLib.markup_escape_text(service_version)}. "
                                         "Restart the app to use the new version.")
            self.update_banner.set_revealed(True)

    def _restart(self, *_):
        import os
        import sys
        self.save_now()
        os.execv(sys.executable, [sys.executable, "-m", "lumikey", "gui"])

    def save_now(self):
        if self._save_src:
            GLib.source_remove(self._save_src)
            self._save_src = None
            name = self.S["config"]["active"]
            try:
                self.api.call_sync("PUT", "/api/profiles/" + GLib.uri_escape_string(name, None, False), self.P)
            except Exception:
                pass
        if self._save_macros_src:
            GLib.source_remove(self._save_macros_src)
            self._save_macros_src = None
            try:
                self.api.call_sync("PUT", "/api/macros", self.M)
            except Exception:
                pass

    def _poll_settings(self):
        # refresh faster while Settings is open, so "Try it" reacts quickly
        if self.S and self.is_visible() and self.stack.get_visible_child_name() == "settings":
            self.refresh()
        return True

    def _poll_state(self):
        if self.is_visible():
            if self.S is None:
                self.refresh(full=True)
            else:
                self.refresh()
        return True

    def _take_profile(self):
        P = copy.deepcopy(self.S["config"]["profiles"][self.S["config"]["active"]])
        P.setdefault("mode", "layers")
        P.setdefault("layers", [])
        P.setdefault("macros", {})
        P.setdefault("hardware", {"effect": "wave", "theme": "galaxy", "speed": "medium", "direction": "right"})
        self.P = P
        self.M = copy.deepcopy(self.S["config"].get("macros") or {})
        if self.active_layer >= len(P["layers"]):
            self.active_layer = -1

    def save_macros(self):
        if self._rebuilding:
            return
        if self._save_macros_src:
            GLib.source_remove(self._save_macros_src)

        def go():
            self._save_macros_src = None
            body = copy.deepcopy(self.M)
            self.S["config"]["macros"] = copy.deepcopy(body)
            self.api.call("PUT", "/api/macros", body,
                          fail=lambda e: self.toast(f"Couldn’t save macros: {e}"))
            return False
        self._save_macros_src = GLib.timeout_add(200, go)

    def save(self):
        if self._rebuilding:
            return
        if self._save_src:
            GLib.source_remove(self._save_src)

        def go():
            self._save_src = None
            name = self.S["config"]["active"]
            body = copy.deepcopy(self.P)
            self.S["config"]["profiles"][name] = copy.deepcopy(body)
            self.api.call("PUT", "/api/profiles/" + GLib.uri_escape_string(name, None, False), body,
                          fail=lambda e: self.toast(f"Couldn’t save: {e}"))
            return False
        self._save_src = GLib.timeout_add(200, go)

    # ----------------------------------------------------------------- preview
    def _tick(self):
        if not self.S or not self.get_mapped():
            return True
        if self.P and self.P.get("mode") == "hardware":
            self._draw_hw_preview()
        elif not self._frame_busy:
            self._frame_busy = True

            def done(f):
                self._frame_busy = False
                frame = {k: C.parse(v) for k, v in f.get("frame", {}).items() if k in SEQ.KEY_TO_SLOT}
                self.stage.set_colors(frame)

            def fail(e):
                self._frame_busy = False
            self.api.call("GET", "/api/frame", done=done, fail=fail)
        return True

    def _draw_hw_preview(self):
        hw = self.P.get("hardware", {})
        spec = json.dumps(hw, sort_keys=True)
        if not self._preview or self._preview[0] != spec:
            kind = HW_PREVIEW.get(hw.get("effect"), "wave")
            params = {"speed": hw.get("speed", "medium")}
            if hw.get("theme") == "custom":
                params["colors"] = hw.get("colors") or ["#e60012", "#5000ff"]
            else:
                params["theme"] = hw.get("theme", "ocean")
            if kind == "wave":
                params["direction"] = hw.get("direction", "right")
            if kind == "ripple":
                params["size"] = hw.get("size", "medium")
            if kind == "reactive":
                params["spread"] = 0.6
            self._preview = (spec, E.create(kind, SEQ.KEYS, params), 0.0)
        _, fx, last_hit = self._preview
        t = time.monotonic() - self._t0
        if fx.reactive and t - last_hit > 0.45:
            fx.on_key(random.choice(SEQ.KEYS), t)
            self._preview = (self._preview[0], fx, t)
        b = self.S["config"].get("brightness", 100) / 100
        custom = hw.get("theme") == "custom"
        self.stage.set_colors({k: C.finalize(c, b if custom else 1) for k, c in fx.render(t, None).items()})

    # ----------------------------------------------------------------- header
    def _update_header(self):
        cfg = self.S["config"]
        self.profile_label.set_label(cfg["active"])
        if abs(self.bright.get_value() - cfg["brightness"]) > 0.5 and not self.bright.has_focus():
            self._rebuilding = True
            self.bright.set_value(cfg["brightness"])
            self._rebuilding = False
        d = self.S["device"]
        if d["connected"]:
            self.status_dot.set_markup("<span foreground='#33d17a'>●</span>")
            mode = "Onboard effect (preview)" if self.P.get("mode") == "hardware" else "Live"
            self.status_label.set_label(f"{d['name']} · {mode}")
        else:
            self.status_dot.set_markup("<span foreground='#f6d32d'>●</span>")
            self.status_label.set_label("Keyboard not connected")
        self._build_profile_popover()

    def _build_profile_popover(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=6, margin_bottom=6,
                      margin_start=6, margin_end=6)
        lb = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        active = self.S["config"]["active"]
        for name in self.S["config"]["profiles"]:
            row = Adw.ActionRow(title=GLib.markup_escape_text(name), activatable=True)
            if name == active:
                row.add_suffix(Gtk.Image(icon_name="object-select-symbolic"))
            row.connect("activated", lambda r, n=name: self._switch_profile(n))
            lb.append(row)
        box.append(lb)
        grid = Gtk.Box(spacing=6, homogeneous=True)
        for label, cb in (("New", self._new_profile), ("Duplicate", self._dup_profile),
                          ("Rename", self._rename_profile), ("Delete", self._delete_profile)):
            b = Gtk.Button(label=label)
            b.connect("clicked", lambda _b, f=cb: (self.profile_pop.popdown(), f()))
            grid.append(b)
        box.append(grid)
        grid2 = Gtk.Box(spacing=6, homogeneous=True)
        for label, cb in (("Import…", self._import_profile), ("Export…", self._export_profile)):
            b = Gtk.Button(label=label)
            b.connect("clicked", lambda _b, f=cb: (self.profile_pop.popdown(), f()))
            grid2.append(b)
        box.append(grid2)
        box.set_size_request(300, -1)
        self.profile_pop.set_child(box)

    def _switch_profile(self, name):
        self.profile_pop.popdown()
        self.save_now()
        self.active_layer = -1
        self.api.call("POST", "/api/active", {"name": name}, done=lambda _: self.refresh(full=True),
                      fail=self.toast)

    def _ask_name(self, heading, initial, cb, action="Save"):
        dlg = Adw.AlertDialog(heading=heading)
        entry = Gtk.Entry(text=initial or "", activates_default=True)
        dlg.set_extra_child(entry)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("ok", action)
        dlg.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("ok")
        dlg.connect("response", lambda d, r: cb(entry.get_text().strip()) if r == "ok" and entry.get_text().strip() else None)
        dlg.present(self)

    def _put_and_switch(self, name, prof):
        if name in self.S["config"]["profiles"]:
            return self.toast(f"A profile called “{name}” already exists")
        q = GLib.uri_escape_string(name, None, False)
        self.api.call("PUT", f"/api/profiles/{q}", prof,
                      done=lambda _: self._switch_profile(name), fail=self.toast)

    def _new_profile(self):
        self._ask_name("New profile", "", action="Create", cb=lambda n: self._put_and_switch(n, {
            "mode": "layers", "layers": [{"name": "Base", "effect": "static", "keys": ["all"],
                                          "params": {"color": "#e60012"}}], "macros": {}}))

    def _dup_profile(self):
        self._ask_name("Duplicate profile", self.S["config"]["active"] + " copy",
                       lambda n: self._put_and_switch(n, copy.deepcopy(self.P)), action="Duplicate")

    def _rename_profile(self):
        old = self.S["config"]["active"]
        q = GLib.uri_escape_string(old, None, False)
        self._ask_name("Rename profile", old, lambda n: self.api.call(
            "POST", f"/api/profiles/{q}/rename", {"to": n}, done=lambda _: self.refresh(full=True), fail=self.toast),
            action="Rename")

    def _delete_profile(self):
        name = self.S["config"]["active"]
        dlg = Adw.AlertDialog(heading=f"Delete “{name}”?", body="Its lighting and macros will be removed. This can’t be undone.")
        dlg.add_response("cancel", "Keep profile")
        dlg.add_response("delete", "Delete profile")
        dlg.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        q = GLib.uri_escape_string(name, None, False)
        dlg.connect("response", lambda d, r: r == "delete" and self.api.call(
            "DELETE", f"/api/profiles/{q}", done=lambda _: self.refresh(full=True), fail=self.toast))
        dlg.present(self)

    def _export_profile(self):
        fd = Gtk.FileDialog(initial_name=self.S["config"]["active"] + ".json")

        def done(d, res):
            try:
                f = d.save_finish(res)
            except GLib.Error:
                return
            f.replace_contents(json.dumps(self.P, indent=2).encode(), None, False,
                               Gio.FileCreateFlags.REPLACE_DESTINATION, None)
            self.toast("Profile exported")
        fd.save(self, None, done)

    def _import_profile(self):
        flt = Gtk.FileFilter(name="Lumikey profiles")
        flt.add_pattern("*.json")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(flt)
        fd = Gtk.FileDialog(filters=store)

        def done(d, res):
            try:
                f = d.open_finish(res)
                ok, data, _ = f.load_contents(None)
                prof = json.loads(data)
            except (GLib.Error, ValueError) as e:
                return self.toast(f"Couldn't import: {e}")
            self._put_and_switch(f.get_basename().rsplit(".", 1)[0], prof)
        fd.open(self, None, done)

    def _on_brightness(self, scale):
        if self._rebuilding or not self.S:
            return
        v = int(scale.get_value())
        self.S["config"]["brightness"] = v
        if getattr(self, "_bright_src", None):
            GLib.source_remove(self._bright_src)

        def go():
            self._bright_src = None
            self.api.call("POST", "/api/brightness", {"value": v}, fail=self.toast)
            return False
        self._bright_src = GLib.timeout_add(120, go)

    def _open_web(self):
        port = 47271
        try:
            port = self.api._creds()[1]
        except ServiceDown:
            pass
        Gtk.UriLauncher(uri=f"http://127.0.0.1:{port}/").launch(self, None, None)

    def _about(self):
        about = Adw.AboutDialog(
            application_name="Lumikey", application_icon=APP_ID, version=__version__,
            developer_name="Sparsh Raj", license_type=Gtk.License.MIT_X11,
            website="https://github.com/spa-raj/lumikey",
            issue_url="https://github.com/spa-raj/lumikey/issues",
            comments="RGB lighting, effects and macros for the HP OMEN Sequencer.")
        about.add_acknowledgement_section("Protocol research", [
            "slysherz/lights-for-omen-sequencer https://github.com/slysherz/lights-for-omen-sequencer",
            "simrat39/sequencer_lighting_linux https://github.com/simrat39/sequencer_lighting_linux"])
        about.present(self)

    # ----------------------------------------------------------------- pages
    def rebuild_all(self):
        self._rebuilding = True
        try:
            self._update_header()
            self._build_lighting()
            self._build_macros()
            self._build_settings()
            self._sync_selection()
        finally:
            self._rebuilding = False

    def _clear_page(self, page):
        for g in getattr(page, "_groups", []):
            page.remove(g)
        page._groups = []

    def _add_group(self, page, group):
        page.add(group)
        page._groups.append(group)
        return group

    # ---- lighting
    def _build_lighting(self):
        page = self.light_page
        self._clear_page(page)
        P = self.P

        mode = self._add_group(page, Adw.PreferencesGroup())
        row = Adw.ActionRow(title="Lighting mode",
                            subtitle="Layers mix effects on any keys. Onboard effects run on the keyboard itself.")
        seg = Gtk.Box(css_classes=["linked"], valign=Gtk.Align.CENTER)
        b1 = Gtk.ToggleButton(label="Layers")
        b2 = Gtk.ToggleButton(label="Onboard effect", group=b1)
        (b2 if P["mode"] == "hardware" else b1).set_active(True)
        b1.connect("toggled", lambda b: b.get_active() and self._set_mode("layers"))
        b2.connect("toggled", lambda b: b.get_active() and self._set_mode("hardware"))
        seg.append(b1)
        seg.append(b2)
        row.add_suffix(seg)
        mode.add(row)

        if P["mode"] == "hardware":
            self._build_hardware(page)
        else:
            self._build_layers(page)

    def _set_mode(self, m):
        if self._rebuilding or self.P["mode"] == m:
            return
        self.P["mode"] = m
        self.active_layer = -1
        self.save()
        GLib.idle_add(lambda: (self.rebuild_all(), False)[1])

    def _build_hardware(self, page):
        H, hw = self.S["hardware"], self.P["hardware"]
        g = self._add_group(page, Adw.PreferencesGroup(
            title="Onboard effect",
            description="Uses no CPU. Ghosting, ripple and line streak react to typing on their own."))

        def setv(key, rebuild=False):
            def f(v):
                if self._rebuilding:
                    return
                hw[key] = v
                if key == "theme" and v == "custom" and not (hw.get("colors") and len(hw["colors"]) >= 2):
                    hw["colors"] = ["#e60012", "#5000ff"]
                self.save()
                if rebuild:
                    GLib.idle_add(lambda: (self.rebuild_all(), False)[1])
            return f

        eff = hw.get("effect", "wave")
        g.add(combo_row("Effect", H["effects"], eff, setv("effect", True), EFFECT_NAMES))
        themes = [t for t in H["themes"] if t != "galaxy" or eff in H["galaxy_effects"]]
        if hw.get("theme") not in themes:
            hw["theme"] = "ocean"
        g.add(combo_row("Theme", themes, hw.get("theme", "ocean"), setv("theme", True),
                        {"custom": "Custom colours"}))
        if hw.get("theme") == "custom":
            g.add(self._colors_row("Colours", hw, "colors", 2, 4))
        g.add(combo_row("Speed", H["speeds"], hw.get("speed", "medium"), setv("speed")))
        if eff == "wave":
            g.add(combo_row("Direction", H["directions"], hw.get("direction", "right"), setv("direction")))
        if eff == "ripple":
            g.add(combo_row("Ripple size", H["sizes"], hw.get("size", "medium"), setv("size")))

    def _colors_row(self, title, obj, key, lo, hi, subtitle=None):
        row = Adw.ActionRow(title=title)
        if subtitle:
            row.set_subtitle(subtitle)
        box = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        cols = obj.get(key) or []
        obj[key] = cols

        def redraw():
            child = box.get_first_child()
            while child:
                nxt = child.get_next_sibling()
                box.remove(child)
                child = nxt
            for i, c in enumerate(cols):
                def ch(v, i=i):
                    cols[i] = v
                    self.save()
                box.append(color_button(c, ch, f"Colour {i + 1}"))
            add = icon_button("list-add-symbolic", "Add colour", lambda: (cols.append("#ffffff"), self.save(), redraw()))
            rem = icon_button("list-remove-symbolic", "Remove colour", lambda: (cols.pop(), self.save(), redraw()))
            add.set_sensitive(len(cols) < hi)
            rem.set_sensitive(len(cols) > lo)
            box.append(rem)
            box.append(add)
        redraw()
        row.add_suffix(box)
        return row

    def _build_layers(self, page):
        layers = self.P["layers"]
        g = self._add_group(page, Adw.PreferencesGroup(
            title="Layers", description="The top layer is drawn over the ones below it. Open a layer, then click keys above to choose where it shows."))
        add = Gtk.MenuButton(valign=Gtk.Align.CENTER, tooltip_text="Add a layer")
        add.set_child(Adw.ButtonContent(icon_name="list-add-symbolic", label="Add layer"))
        menu = Gio.Menu()
        sections = [("Still", ["static", "perkey", "gradient"]),
                    ("Animated", ["wave", "color_cycle", "breathing", "starlight", "raindrop"]),
                    ("Reacts to typing", ["reactive", "ripple", "line_streak"]),
                    ("Sync", ["audio", "ambient"])]
        for title, kinds in sections:
            sec = Gio.Menu()
            for k in kinds:
                sec.append(EFFECT_NAMES[k], f"win.addlayer::{k}")
            menu.append_section(title, sec)
        add.set_menu_model(menu)
        if not self.lookup_action("addlayer"):
            act = Gio.SimpleAction.new("addlayer", GLib.VariantType.new("s"))
            act.connect("activate", lambda a, v: self._add_layer(v.get_string()))
            self.add_action(act)
        g.set_header_suffix(add)

        if not layers:
            g.add(Adw.ActionRow(title="No layers yet",
                                subtitle="Add a layer to light your keys: a solid colour, a wave, ripples and more."))
        for i in reversed(range(len(layers))):
            g.add(self._layer_row(i))

    def _add_layer(self, kind):
        defaults = {"static": {"color": "#e60012"}, "perkey": {"colors": {}}}
        self.P["layers"].append({"name": EFFECT_NAMES[kind], "effect": kind, "keys": [],
                                 "params": defaults.get(kind, {}), "enabled": True})
        self.active_layer = len(self.P["layers"]) - 1
        self.save()
        self.rebuild_all()
        self.stage.grab_focus()
        self.toast("Click keys on the keyboard, or pick a group, to choose where this layer shows"
                   if kind != "perkey" else "Click keys on the keyboard to paint them")

    def _layer_summary(self, L):
        keys = ["all"] if L.get("keys") is None else L["keys"]
        groups = [GROUP_NAMES.get(k, k) for k in keys if k in GROUPS]
        extra = len([k for k in keys if k not in GROUPS])
        parts = groups + ([f"{extra} key" + ("s" if extra != 1 else "")] if extra else [])
        return f"{EFFECT_NAMES.get(L['effect'], L['effect'])} · {', '.join(parts) or 'no keys yet'}"

    def _layer_row(self, i):
        L = self.P["layers"][i]
        fx = self.S["effects"][L["effect"]]
        row = Adw.ExpanderRow(title=GLib.markup_escape_text(L.get("name") or f"Layer {i + 1}"),
                              subtitle=GLib.markup_escape_text(self._layer_summary(L)))
        row._layer = i
        sw = Gtk.Switch(active=L.get("enabled", True) is not False, valign=Gtk.Align.CENTER,
                        tooltip_text="Show this layer")
        sw.connect("notify::active", lambda s, _: (L.__setitem__("enabled", s.get_active()), self.save()))
        row.add_suffix(sw)

        more = Gtk.MenuButton(icon_name="view-more-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Layer actions")
        more.add_css_class("flat")
        pop = Gtk.Popover()
        pbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        n = len(self.P["layers"])
        for label, cb, ok in (("Move up", lambda: self._move_layer(i, 1), i < n - 1),
                              ("Move down", lambda: self._move_layer(i, -1), i > 0),
                              ("Duplicate", lambda: self._dup_layer(i), True),
                              ("Flash keys on keyboard", lambda: self._flash(expand(L.get("keys"))), True),
                              ("Delete", lambda: self._del_layer(i), True)):
            b = Gtk.Button(label=label, sensitive=ok)
            b.add_css_class("flat")
            b.get_child().set_xalign(0)
            if label == "Delete":
                b.add_css_class("destructive-action")
            b.connect("clicked", lambda _b, f=cb: (pop.popdown(), f()))
            pbox.append(b)
        pop.set_child(pbox)
        more.set_popover(pop)
        row.add_suffix(more)

        kinds = list(self.S["effects"])

        def set_effect(k):
            if self._rebuilding or k == L["effect"]:
                return
            L["effect"] = k
            L["params"] = {}
            self.save()
            GLib.idle_add(lambda: (self.rebuild_all(), False)[1])
        row.add_row(combo_row("Effect", kinds, L["effect"], set_effect, EFFECT_NAMES,
                              subtitle=EFFECT_HELP.get(L["effect"])))
        row.add_row(self._zones_row(L, row))
        for pname, spec in fx["params"].items():
            r = self._param_row(L, pname, spec)
            if r:
                row.add_row(r)
        name = Adw.EntryRow(title="Layer name", text=L.get("name", ""))
        name.connect("changed", lambda e: (L.__setitem__("name", e.get_text()), row.set_title(
            GLib.markup_escape_text(e.get_text() or f"Layer {i + 1}")), self.save()))
        row.add_row(name)
        if "screen" in fx["needs"]:
            err = self.S["sources"].get("screen_error")
            row.add_row(Adw.ActionRow(title="Screen permission",
                                      subtitle="The first time, your desktop asks which screen to share." +
                                      (f" Last error: {err}" if err else "")))
        if "audio" in fx["needs"] and self.S["sources"].get("audio_error"):
            row.add_row(Adw.ActionRow(title="Audio", subtitle=self.S["sources"]["audio_error"]))

        row.set_expanded(i == self.active_layer)
        row.connect("notify::expanded", self._on_layer_expanded)
        return row

    def _on_layer_expanded(self, row, _):
        if self._rebuilding:
            return
        if row.get_expanded():
            self.active_layer = row._layer
            # collapse the others
            parent = row.get_parent()
            child = parent.get_first_child() if parent else None
            while child:
                if child is not row and isinstance(child, Adw.ExpanderRow):
                    child.set_expanded(False)
                child = child.get_next_sibling()
        elif self.active_layer == row._layer:
            self.active_layer = -1
        self._sync_selection()

    def _sync_selection(self):
        L = self._layer()
        if L:
            keys = expand(L.get("keys"))
            whole = len(keys) == len(SEQ.KEYS) and L["effect"] != "perkey"
            self.stage.set_selected([] if whole else keys)
            if L["effect"] == "perkey":
                hint = "Click or drag to paint. Shift+click or right-click to erase."
            elif not keys:
                hint = f"Click keys to add them to “{L.get('name') or 'this layer'}”"
            elif whole:
                hint = f"“{L.get('name') or 'This layer'}” covers the whole keyboard. Click a key to light only that key."
            else:
                hint = f"Click keys to add or remove them from “{L.get('name') or 'this layer'}”"
            self.hint_label.set_label(hint)
        else:
            self.stage.set_selected([])
            self.hint_label.set_label("Open a layer to edit its keys" if self.P.get("mode") != "hardware" else "")

    def _layer(self):
        if self.P and self.P.get("mode") != "hardware" and 0 <= self.active_layer < len(self.P["layers"]):
            return self.P["layers"][self.active_layer]
        return None

    def _zones_row(self, L, layer_row):
        row = Adw.PreferencesRow(activatable=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=12,
                      margin_start=12, margin_end=12)
        box.append(Gtk.Label(label="Keys", xalign=0))
        box.append(Gtk.Label(label="Pick groups, or click keys on the keyboard above.", xalign=0,
                             css_classes=["dim-label", "caption"]))
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=12,
                           min_children_per_line=2, column_spacing=6, row_spacing=6, homogeneous=False)
        box.append(flow)
        row.set_child(box)
        sel = set(L.get("keys") or [])

        def toggled(b, g):
            if self._rebuilding:
                return
            s = set(L.get("keys") or [])
            if g == "all":
                s = {"all"} if b.get_active() else set()
            else:
                s.discard("all")
                s.add(g) if b.get_active() else s.discard(g)
            L["keys"] = [k for k in GROUPS if k in s] + [k for k in (L.get("keys") or []) if k not in GROUPS and k in s]
            layer_row.set_subtitle(GLib.markup_escape_text(self._layer_summary(L)))
            self._sync_selection()
            self.save()
            if g == "all":
                GLib.idle_add(lambda: (self.rebuild_all(), False)[1])
        for g in GROUPS:
            b = Gtk.ToggleButton(label=GROUP_NAMES.get(g, g), active=g in sel, css_classes=["group-chip"])
            b.connect("toggled", toggled, g)
            flow.append(b)
        return row

    def _param_row(self, L, name, spec):
        typ, default, extra = (spec + [None])[:3]
        p = L.setdefault("params", {})
        title = PARAM_NAMES.get(name, pretty(name))
        cur = p.get(name, default)

        def setp(v):
            if self._rebuilding:
                return
            if v in ("", None):
                p.pop(name, None)
            else:
                p[name] = v
            self.save()

        if typ == "color":
            row = Adw.ActionRow(title=title)
            if default == "":
                sw = Gtk.Switch(active=bool(cur), valign=Gtk.Align.CENTER, tooltip_text="Use a background colour")
                btn = color_button(cur or "#101018", setp)
                btn.set_sensitive(bool(cur))
                sw.connect("notify::active", lambda s, _: (btn.set_sensitive(s.get_active()),
                                                           setp(to_hex(btn.get_rgba()) if s.get_active() else "")))
                row.set_subtitle("Off: keys underneath show through")
                row.add_suffix(btn)
                row.add_suffix(sw)
            else:
                row.add_suffix(color_button(cur or "#ffffff", setp))
            return row
        if typ == "colors":
            if p.get("theme"):
                return None
            if not p.get(name):
                p[name] = list(default or ["#e60012"])
            return self._colors_row(title, p, name, 1, 8)
        if typ == "theme":
            opts = ["", *self.S["themes"].keys()]

            def set_theme(v):
                if self._rebuilding:
                    return
                setp(v)
                if v:
                    p.pop("colors", None)
                GLib.idle_add(lambda: (self.rebuild_all(), False)[1])
            return combo_row(title, opts, p.get("theme", default or ""), set_theme, {"": "Your colours"})
        if typ in ("speed", "choice"):
            opts = ["slow", "medium", "fast"] if typ == "speed" else list(extra)
            return combo_row(title, opts, cur, setp)
        if typ == "number":
            lo, hi, step = extra
            row = Adw.ActionRow(title=title)
            sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
            sc.set_value(float(cur))
            sc.set_size_request(220, -1)
            sc.set_draw_value(True)
            sc.set_value_pos(Gtk.PositionType.LEFT)
            sc.set_digits(2 if step < 0.1 else 1 if step < 1 else 0)
            sc.connect("value-changed", lambda s: setp(round(s.get_value(), 3)))
            row.add_suffix(sc)
            return row
        if typ == "keymap":
            row = Adw.ActionRow(title="Brush", subtitle="Click or drag over keys to paint them")

            def set_brush(v):
                self.brush = v
            row.add_suffix(color_button(self.brush, set_brush))
            clear = Gtk.Button(label="Clear", valign=Gtk.Align.CENTER)
            clear.connect("clicked", lambda *_: (p.__setitem__("colors", {}), self.save()))
            row.add_suffix(clear)
            return row
        return None

    def _move_layer(self, i, d):
        L = self.P["layers"]
        j = i + d
        L[i], L[j] = L[j], L[i]
        self.active_layer = j
        self.save()
        self.rebuild_all()

    def _dup_layer(self, i):
        L = copy.deepcopy(self.P["layers"][i])
        L["name"] = (L.get("name") or "Layer") + " copy"
        self.P["layers"].insert(i + 1, L)
        self.active_layer = i + 1
        self.save()
        self.rebuild_all()

    def _del_layer(self, i):
        removed = self.P["layers"].pop(i)
        self.active_layer = -1
        self.save()
        self.rebuild_all()
        t = Adw.Toast(title=f"Deleted “{GLib.markup_escape_text(removed.get('name') or 'layer')}”", button_label="Undo",
                      timeout=5)
        t.connect("button-clicked", lambda *_: (self.P["layers"].insert(i, removed), self.save(), self.rebuild_all()))
        self.toasts.add_toast(t)

    def _flash(self, keys):
        self.api.call("POST", "/api/identify", {"keys": list(keys), "seconds": 1.5}, fail=self.toast)

    # ---- key clicks on the stage
    def _on_key_pressed(self, stage, key, button, shift):
        L = self._layer()
        if not L:
            if self.P.get("mode") == "hardware":
                self.toast("Switch to Layers to choose keys")
            else:
                self.toast("Open a layer first, or add one with +")
            return
        erase = shift or button == 3
        if L["effect"] == "perkey":
            self._paint(L, key, erase)
        else:
            s = expand(L.get("keys"))
            if len(s) == len(SEQ.KEYS):
                # a whole-keyboard layer: a click means "just this key", not "everything but it"
                s = [key]
                self.toast(f"“{L.get('name') or 'This layer'}” now lights only the keys you pick. "
                           "Choose Whole keyboard to light everything again.")
                GLib.idle_add(lambda: (self.rebuild_all(), False)[1])
            elif key in s:
                s.remove(key)
            else:
                s.append(key)
            L["keys"] = s
            self._drag_mode = key in s
            self.save()
            self._sync_selection()
            self._refresh_layer_subtitle()
        self._erase = erase

    def _on_key_dragged(self, stage, key):
        L = self._layer()
        if not L:
            return
        if L["effect"] == "perkey":
            self._paint(L, key, getattr(self, "_erase", False))
        else:
            s = expand(L.get("keys"))
            want = getattr(self, "_drag_mode", True)
            if (key in s) != want:
                s.append(key) if want else s.remove(key)
                L["keys"] = s
                self.save()
                self._sync_selection()
                self._refresh_layer_subtitle()

    def _paint(self, L, key, erase):
        m = L.setdefault("params", {}).setdefault("colors", {})
        if erase:
            m.pop(key, None)
        else:
            m[key] = self.brush
        if key not in expand(L.get("keys")):
            L["keys"] = expand(L.get("keys")) + [key]
        # show it right away, before the service's next frame
        cols = dict(self.stage.colors)
        if not erase:
            cols[key] = C.parse(self.brush)
        else:
            cols.pop(key, None)
        self.stage.set_colors(cols)
        self.save()

    def _refresh_layer_subtitle(self):
        page_child = self.light_page
        L = self._layer()
        for g in getattr(page_child, "_groups", []):
            lb = g
            # walk rows in the group to find the active expander
            stack = [lb]
            while stack:
                w = stack.pop()
                if isinstance(w, Adw.ExpanderRow) and getattr(w, "_layer", None) == self.active_layer and L:
                    w.set_subtitle(GLib.markup_escape_text(self._layer_summary(L)))
                    return
                c = w.get_first_child()
                while c:
                    stack.append(c)
                    c = c.get_next_sibling()

    # ---- macros
    def _set_macro_scope(self, scope):
        if self._rebuilding or self._macro_scope == scope:
            return
        self._macro_scope = scope
        self._open_macro = None
        GLib.idle_add(lambda: (self.rebuild_all(), False)[1])

    def _build_macros(self):
        page = self.macro_page
        self._clear_page(page)
        active = self.S["config"]["active"]
        scope_g = self._add_group(page, Adw.PreferencesGroup())
        scope_row = Adw.ActionRow(
            title="Applies to",
            subtitle="Default macros work in every profile. Override a key in one profile when you need something different.")
        seg = Gtk.Box(css_classes=["linked"], valign=Gtk.Align.CENTER)
        b1 = Gtk.ToggleButton(label="All profiles")
        b2 = Gtk.ToggleButton(label="This profile only", group=b1)
        (b2 if self._macro_scope == "profile" else b1).set_active(True)
        b1.connect("toggled", lambda b: b.get_active() and self._set_macro_scope("global"))
        b2.connect("toggled", lambda b: b.get_active() and self._set_macro_scope("profile"))
        seg.append(b1)
        seg.append(b2)
        scope_row.add_suffix(seg)
        scope_g.add(scope_row)

        if self._macro_scope == "profile":
            g = self._add_group(page, Adw.PreferencesGroup(
                title=f"Overrides for {GLib.markup_escape_text(active)}",
                description="Keys left off here use the default from All profiles. Switch a key on to customise it for this profile."))
        else:
            g = self._add_group(page, Adw.PreferencesGroup(
                title="Default macros",
                description="Choose what P1–P5 and the OMEN key do in every profile. Switch a key on to edit its steps."))
        self._macro_list = g
        for trig in TRIGGERS:
            self._macro_group(page, trig)

        custom_keys = sorted((set(self.M) | set(self.P["macros"])) - set(TRIGGERS))
        cg = self._add_group(page, Adw.PreferencesGroup(
            title="Custom combos",
            description="Combine macro keys (like P1 + P2) or modifiers (like Ctrl + P1 or Shift + 0 + 1)."))
        add_btn = Gtk.Button(label="Add combo", valign=Gtk.Align.CENTER)
        add_btn.add_css_class("suggested-action")
        add_btn.connect("clicked", lambda *_: self._open_add_combo_dialog())
        cg.set_header_suffix(add_btn)
        if custom_keys:
            for trig in custom_keys:
                self._macro_group(page, trig, target_group=cg)
        else:
            cg.add(Adw.ActionRow(
                title="No custom combos yet",
                subtitle="Click Add combo to record a combination on your keyboard."))

    def _open_add_combo_dialog(self):
        dlg = Adw.AlertDialog(
            heading="Record macro combo",
            body="Press your key combination on the HP OMEN Sequencer (for example P1 + P2, Ctrl + P1, or Shift + 0 + 1).")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=6, margin_bottom=6)
        preview = Gtk.Label(label="Waiting for keys…", css_classes=["title-3"])
        hint = Gtk.Label(label="Hold modifiers with a key, or press macro keys together.",
                         css_classes=["dim-label"], wrap=True, justify=Gtk.Justification.CENTER)
        retry = Gtk.Button(label="Record again", halign=Gtk.Align.CENTER, visible=False)
        box.append(preview)
        box.append(hint)
        box.append(retry)
        dlg.set_extra_child(box)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("add", "Add combo")
        dlg.set_response_appearance("add", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_response_enabled("add", False)

        state = {"trigger": None, "src": None, "closed": False}

        def start_capture():
            state["trigger"] = None
            preview.set_label("Waiting for keys…")
            hint.set_label("Hold modifiers with a key, or press macro keys together.")
            retry.set_visible(False)
            dlg.set_response_enabled("add", False)
            self.api.call("POST", "/api/capture/start", {"mode": "trigger"}, fail=self.toast)

        def poll():
            if state["closed"]:
                state["src"] = None
                return False

            def done(r):
                if state["closed"]:
                    return
                if r.get("trigger"):
                    if state["trigger"] != r["trigger"]:
                        state["trigger"] = r["trigger"]
                        preview.set_label(r.get("label") or format_trigger(r["trigger"]))
                        parts = r["trigger"].split("+")
                        has_macro = any(p in MACRO_KEYS for p in parts)
                        hint.set_label(
                            "Ready to add." if has_macro else
                            "Ready to add. Note: regular key combos also pass through to the active app."
                        )
                        retry.set_visible(True)
                        dlg.set_response_enabled("add", True)
                elif r.get("error"):
                    hint.set_label(r["error"])

            self.api.call("GET", "/api/capture", done=done, fail=lambda *_: None)
            return True

        retry.connect("clicked", lambda *_: start_capture())

        def on_response(_d, resp):
            state["closed"] = True
            if state["src"]:
                GLib.source_remove(state["src"])
                state["src"] = None
            self.api.call("POST", "/api/capture/stop", fail=lambda *_: None)
            trig = state["trigger"]
            if resp != "add" or not trig:
                return
            is_profile = self._macro_scope == "profile"
            macros = self.P["macros"] if is_profile else self.M
            save_fn = self.save if is_profile else self.save_macros
            if trig not in macros:
                macros[trig] = {"mode": "once", "actions": []}
                save_fn()
            elif macros[trig].get("disabled"):
                macros[trig].pop("disabled", None)
                save_fn()
            self._open_macro = trig
            if trig in TRIGGERS:
                self.toast(f"{format_trigger(trig)} is already in the list above")
            self.rebuild_all()

        dlg.connect("response", on_response)
        start_capture()
        state["src"] = GLib.timeout_add(150, poll)
        dlg.present(self)

    def _macro_summary(self, m):
        if not m:
            return "Off"
        if m.get("disabled"):
            return "Off · " + self._steps_text(m)
        return f"{MACRO_MODES.get(m.get('mode', 'once'))} · {self._steps_text(m)}"

    def _steps_text(self, m):
        acts = m.get("actions", [])
        if not acts:
            return "no steps yet"
        first = acts[0]
        desc = {"combo": first.get("keys"), "text": f"types “{first.get('text', '')[:24]}”",
                "key": first.get("key"), "delay": f"waits {first.get('ms')} ms",
                "command": ("runs in terminal: " if first.get("terminal") else "runs ") + (first.get("cmd") or "…"),
                "app": f"opens {self._app_name(first.get('app'))}" + (" (maximized)" if first.get("maximize") else ""),
                "profile": f"switches to {first.get('name')}",
                "brightness": f"brightness {first.get('value')}"}.get(first.get("type"), "")
        more = f" + {len(acts) - 1} more" if len(acts) > 1 else ""
        return f"{desc}{more}"

    def _macro_group(self, page, trig, target_group=None):
        g = target_group or self._macro_list
        is_profile = self._macro_scope == "profile"
        macros = self.P["macros"] if is_profile else self.M
        save_fn = self.save if is_profile else self.save_macros
        active_name = self.S["config"]["active"]
        omen_default = self.S["config"].get("omen_key_opens_app", True)
        gm = self.M.get(trig)
        gm_active = bool(gm and not gm.get("disabled") and gm.get("actions"))
        pm = self.P["macros"].get(trig)
        pm_overrides = bool(pm and (pm.get("disabled") or pm.get("actions")))
        title = TRIGGER_LABELS.get(trig, format_trigger(trig))
        m = macros.get(trig)
        on = bool(m) and not m.get("disabled")

        if is_profile:
            if m is None:
                if gm_active:
                    subtitle = f"Using default · {self._steps_text(gm)}"
                elif trig == "omen" and omen_default:
                    subtitle = "Opens Lumikey"
                else:
                    subtitle = "Off"
            elif m.get("disabled"):
                if gm_active:
                    subtitle = "Disabled in this profile"
                elif trig == "omen" and omen_default:
                    subtitle = "Opens Lumikey"
                else:
                    subtitle = self._macro_summary(m)
            else:
                subtitle = f"Custom · {self._macro_summary(m)}" if gm_active else self._macro_summary(m)
        else:
            if on:
                subtitle = self._macro_summary(m)
                if pm_overrides:
                    subtitle += f" · overridden in {active_name}"
            elif trig == "omen" and omen_default:
                subtitle = "Opens Lumikey"
            else:
                subtitle = self._macro_summary(m)

        row = Adw.ExpanderRow(title=title, subtitle=GLib.markup_escape_text(subtitle),
                              show_enable_switch=True, enable_expansion=on)
        row.set_expanded(on and getattr(self, "_open_macro", None) == trig)

        if is_profile and gm_active and m is None:
            dis = Gtk.Button(label="Disable", valign=Gtk.Align.CENTER,
                             tooltip_text="Disable the default macro in this profile")
            dis.add_css_class("flat")
            dis.connect("clicked", lambda *_: (
                macros.__setitem__(trig, {"mode": "once", "actions": [], "disabled": True}),
                save_fn(), self.rebuild_all()))
            row.add_suffix(dis)
        elif is_profile and gm_active and m is not None and m.get("disabled"):
            rst = Gtk.Button(label="Use default", valign=Gtk.Align.CENTER,
                             tooltip_text="Use the default macro from All profiles")
            rst.add_css_class("flat")
            rst.connect("clicked", lambda *_: (macros.pop(trig, None), save_fn(), self.rebuild_all()))
            row.add_suffix(rst)

        def toggle(r, _):
            if self._rebuilding:
                return
            cur = macros.get(trig)
            if r.get_enable_expansion():
                if cur:
                    cur.pop("disabled", None)
                    if is_profile and not cur.get("actions") and gm_active:
                        cur["mode"] = gm.get("mode", "once")
                        cur["actions"] = copy.deepcopy(gm.get("actions", []))
                elif is_profile and gm_active:
                    macros[trig] = copy.deepcopy(gm)
                    macros[trig].pop("disabled", None)
                else:
                    macros[trig] = {"mode": "once", "actions": []}
                self._open_macro = trig
            elif cur:
                cur["disabled"] = True
            save_fn()
            GLib.idle_add(lambda: (self.rebuild_all(), False)[1])
        row.connect("notify::enable-expansion", toggle)
        row.connect("notify::expanded", lambda r, _: r.get_expanded() and setattr(self, "_open_macro", trig))
        g.add(row)
        if not m:
            return
        row.add_row(combo_row("When pressed", list(MACRO_MODES), m.get("mode", "once"),
                              lambda v: (m.__setitem__("mode", v), save_fn()), MACRO_MODES))
        acts = m.setdefault("actions", [])
        for i, a in enumerate(acts):
            row.add_row(self._action_row(acts, i, save_fn))

        bar = Adw.ActionRow(title="Add a step", subtitle="Or record what you type")
        remove = Gtk.Button(label="Use default" if (is_profile and gm_active) else "Remove macro",
                            valign=Gtk.Align.CENTER)
        if not (is_profile and gm_active):
            remove.add_css_class("destructive-action")
        remove.connect("clicked", lambda *_: (macros.pop(trig, None), save_fn(), self.rebuild_all()))
        add = Gtk.MenuButton(icon_name="list-add-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Add step")
        safe_trig = "".join(c if c.isalnum() or c in ".-" else "-" for c in trig)
        aname = f"addaction-{safe_trig}"
        menu = Gio.Menu()
        for k, v in ACTION_NAMES.items():
            menu.append(v, f"win.{aname}::{k}")
        add.set_menu_model(menu)
        if self.lookup_action(aname):
            self.remove_action(aname)
        act = Gio.SimpleAction.new(aname, GLib.VariantType.new("s"))
        act.connect("activate", lambda a, v: (acts.append(self._new_action(v.get_string())), save_fn(),
                                              setattr(self, "_open_macro", trig), self.rebuild_all()))
        self.add_action(act)
        rec = Gtk.ToggleButton(label="Record", valign=Gtk.Align.CENTER, tooltip_text="Record what you type")
        rec.connect("toggled", self._record, acts, save_fn)
        test = Gtk.Button(label="Test", valign=Gtk.Align.CENTER, tooltip_text="Play this macro now")
        test.connect("clicked", lambda *_: self.api.call("POST", "/api/macro/test", m,
                                                         done=lambda _: self.toast("Macro played"), fail=self.toast))
        bar.add_suffix(rec)
        bar.add_suffix(test)
        bar.add_suffix(add)
        row.add_row(bar)
        rm_row = Adw.ActionRow(title="Revert to default macro" if (is_profile and gm_active) else "Remove this macro")
        rm_row.add_suffix(remove)
        row.add_row(rm_row)

    def _new_action(self, kind):
        return {"combo": {"type": "combo", "keys": "ctrl+c"}, "text": {"type": "text", "text": ""},
                "key": {"type": "key", "key": "enter", "state": "tap"}, "delay": {"type": "delay", "ms": 100},
                "command": {"type": "command", "cmd": "", "terminal": False},
                "app": {"type": "app", "app": "", "maximize": False},
                "profile": {"type": "profile", "name": self.S["config"]["active"]},
                "brightness": {"type": "brightness", "value": "+10"}}[kind]

    def _installed_apps(self):
        if getattr(self, "_apps", None) is None:
            apps = [(i.get_id(), i.get_display_name() or i.get_id()) for i in Gio.AppInfo.get_all()
                    if i.should_show() and i.get_id()]
            self._apps = sorted(apps, key=lambda x: x[1].lower())
        return self._apps

    def _app_name(self, app_id):
        return dict(self._installed_apps()).get(app_id, app_id or "an app")

    def _action_row(self, acts, i, save_fn=None):
        save_fn = save_fn or self.save
        a = acts[i]
        t = a.get("type")
        row = Adw.ActionRow(title=ACTION_NAMES.get(t, t))

        def entry(key, placeholder, width=260, numeric=False):
            e = Gtk.Entry(text=str(a.get(key, "")), placeholder_text=placeholder, valign=Gtk.Align.CENTER,
                          width_chars=8 if numeric else 24)
            e.set_size_request(width, -1)

            def ch(w):
                v = w.get_text()
                if numeric:
                    try:
                        v = int(v or 0)
                    except ValueError:
                        return
                a[key] = v
                save_fn()
            e.connect("changed", ch)
            return e
        if t == "combo":
            row.add_suffix(entry("keys", "ctrl+shift+t"))
        elif t == "text":
            row.add_suffix(entry("text", "Text to type"))
        elif t == "key":
            row.add_suffix(entry("key", "enter", 120))
            dd = Gtk.DropDown.new_from_strings(["tap", "press", "release"])
            dd.set_selected(["tap", "press", "release"].index(a.get("state", "tap")))
            dd.set_valign(Gtk.Align.CENTER)
            dd.connect("notify::selected", lambda d, _: (a.__setitem__("state", ["tap", "press", "release"][d.get_selected()]), save_fn()))
            row.add_suffix(dd)
        elif t == "delay":
            row.set_subtitle("milliseconds")
            row.add_suffix(entry("ms", "100", 90, numeric=True))
        elif t == "command":
            row.set_subtitle(GLib.markup_escape_text("Runs in your shell, so pipes, && and your PATH work"))
            row.add_suffix(entry("cmd", "e.g. ~/scripts/deploy.sh && notify-send done"))
            term = Gtk.CheckButton(label="In terminal", active=bool(a.get("terminal")), valign=Gtk.Align.CENTER,
                                   tooltip_text="Open a terminal window to show the output")
            term.connect("toggled", lambda c: (a.__setitem__("terminal", c.get_active()), save_fn()))
            row.add_suffix(term)
        elif t == "app":
            apps = [("", "Choose an app…")] + self._installed_apps()
            ids = [i for i, _ in apps]
            dd = Gtk.DropDown.new_from_strings([n for _, n in apps])
            dd.set_enable_search(True)
            dd.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
            dd.set_valign(Gtk.Align.CENTER)
            dd.set_size_request(240, -1)
            if a.get("app") in ids:
                dd.set_selected(ids.index(a["app"]))

            def pick(d, _):
                if d.get_selected() < len(ids):
                    a["app"] = ids[d.get_selected()]
                    save_fn()
            dd.connect("notify::selected", pick)
            row.add_suffix(dd)
            mx = Gtk.CheckButton(label="Maximize", active=bool(a.get("maximize")), valign=Gtk.Align.CENTER,
                                 tooltip_text="Bring the app window up maximized")
            mx.connect("toggled", lambda c: (a.__setitem__("maximize", c.get_active()), save_fn()))
            row.add_suffix(mx)
        elif t == "profile":
            names = list(self.S["config"]["profiles"])
            dd = Gtk.DropDown.new_from_strings(names)
            if a.get("name") in names:
                dd.set_selected(names.index(a["name"]))
            dd.set_valign(Gtk.Align.CENTER)
            dd.connect("notify::selected", lambda d, _: (a.__setitem__("name", names[d.get_selected()]), save_fn()))
            row.add_suffix(dd)
        elif t == "brightness":
            row.set_subtitle("A number, or +10 / -10")
            row.add_suffix(entry("value", "+10", 90))
        rm = icon_button("user-trash-symbolic", "Remove step",
                         lambda: (acts.pop(i), save_fn(), self.rebuild_all()))
        row.add_suffix(rm)
        return row

    def _record(self, btn, acts, save_fn=None):
        save_fn = save_fn or self.save
        if btn.get_active():
            btn.set_label("Stop")
            btn.add_css_class("destructive-action")
            self.api.call("POST", "/api/capture/start", {"mode": "record"},
                          done=lambda _: self.toast("Recording. Type on the keyboard, then press Stop."),
                          fail=self.toast)
        else:
            def done(r):
                ev = r.get("events", [])
                acts.extend(ev)
                save_fn()
                self.toast(f"Recorded {len([e for e in ev if e.get('type') == 'key']) // 2} keys")
                self.rebuild_all()
            self.api.call("POST", "/api/capture/stop", done=done, fail=self.toast)

    # ---- settings
    def _build_settings(self):
        page = self.settings_page
        self._clear_page(page)
        cfg = self.S["config"]
        g = self._add_group(page, Adw.PreferencesGroup(title="Macro keys"))
        self.gesture_row = Adw.ActionRow(title="Try it",
                                         subtitle="Press P1–P5 or the OMEN key to see which one Lumikey recognises")
        g.add(self.gesture_row)
        self._update_gesture_row()

        g2 = self._add_group(page, Adw.PreferencesGroup(title="Behaviour"))
        omen = Adw.SwitchRow(title="OMEN key opens Lumikey", subtitle="Unless the OMEN key has a macro",
                             active=bool(cfg.get("omen_key_opens_app", True)))
        omen.connect("notify::active", lambda r, _: self._rebuilding or self.api.call(
            "POST", "/api/settings", {"omen_key_opens_app": r.get_active()}, fail=self.toast))
        g2.add(omen)
        fps = Adw.SpinRow.new_with_range(5, 60, 5)
        fps.set_title("Animation frame rate")
        fps.set_subtitle("Frames per second for animated layers. Lower uses less CPU.")
        fps.set_value(cfg.get("fps", 30))
        fps.connect("notify::value", lambda r, _: self._rebuilding or self.api.call(
            "POST", "/api/settings", {"fps": int(r.get_value())}, fail=self.toast))
        g2.add(fps)

        self._gnome_focus_row = Adw.ActionRow(
            title="Raise & maximize apps on GNOME",
            subtitle="Checking…",
            visible=False,
        )
        self._gnome_focus_btn = Gtk.Button(label="Install", valign=Gtk.Align.CENTER)
        self._gnome_focus_btn.connect("clicked", self._toggle_gnome_focus)
        self._gnome_focus_row.add_suffix(self._gnome_focus_btn)
        g2.add(self._gnome_focus_row)
        self._refresh_gnome_focus()

        self.status_group = self._add_group(page, Adw.PreferencesGroup(title="Status"))
        self._status_rows = []
        self._fill_settings_status()

    def _refresh_gnome_focus(self):
        def done(st):
            row = getattr(self, "_gnome_focus_row", None)
            btn = getattr(self, "_gnome_focus_btn", None)
            if not row or not btn:
                return
            self._gnome_focus_state = st
            row.set_visible(bool(st.get("gnome")))
            if not st.get("gnome"):
                return
            if st.get("active"):
                row.set_subtitle("Active — app macros raise, focus and maximize windows directly.")
                btn.set_label("Remove")
                btn.remove_css_class("suggested-action")
            elif st.get("installed"):
                row.set_subtitle("Installed — log out and back in so GNOME Shell activates it.")
                btn.set_label("Remove")
                btn.remove_css_class("suggested-action")
            else:
                row.set_subtitle("Install the small GNOME Shell helper so app macros raise and maximize windows on Wayland.")
                btn.set_label("Install")
                btn.add_css_class("suggested-action")
        self.api.call("GET", "/api/gnome-focus", done=done, fail=lambda *_: None)

    def _toggle_gnome_focus(self, *_):
        st = getattr(self, "_gnome_focus_state", None) or {}
        action = "uninstall" if st.get("installed") else "install"

        def done(new_st):
            self._refresh_gnome_focus()
            if action == "install":
                if new_st.get("active"):
                    self.toast("GNOME window focus helper installed and active")
                elif new_st.get("needs_relogin"):
                    self.toast("Installed. Log out and back in to activate on GNOME Wayland.")
                else:
                    self.toast("GNOME window focus helper installed")
            else:
                self.toast("GNOME window focus helper removed")
        self.api.call("POST", "/api/gnome-focus", {"action": action}, done=done, fail=self.toast)

    def _fill_settings_status(self):
        g = getattr(self, "status_group", None)
        if not g or not self.S:
            return
        for r in self._status_rows:
            g.remove(r)
        self._status_rows = []
        d = self.S["device"]
        rows = [("Keyboard", d["path"] if d["connected"] else (d["error"] or "Not connected")),
                ("Key input", ", ".join(n["name"] for n in self.S["input"]["nodes"]) or "None found"),
                ("Service", f"Lumikey {self.S['version']}")]
        rows += [(f"Input {n}", e) for n, e in self.S["input"]["errors"].items()]
        rows += [(k.replace("_error", "").capitalize(), v) for k, v in self.S["sources"].items() if v]
        for t, s in rows:
            r = Adw.ActionRow(title=t, subtitle=GLib.markup_escape_text(str(s)), subtitle_selectable=True)
            g.add(r)
            self._status_rows.append(r)

    def _update_gesture_row(self):
        row = getattr(self, "gesture_row", None)
        last = self.S.get("last_macro_key") if self.S else None
        if row and last and last["ago"] < 30:
            row.set_subtitle(f"Last pressed: {last['label']}" if last["key"] else
                             "A macro key was pressed, but the keyboard didn't say which one")
