"""Open the app, optionally switch page / expand a layer, save a PNG of the window.

    python3 tools/shot.py out.png [page] [layer-index] [width] [height] [dark|light]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Graphene, Gtk  # noqa: E402

from lumikey.gui.window import Window  # noqa: E402

out = sys.argv[1]
page = sys.argv[2] if len(sys.argv) > 2 else "lighting"
layer = int(sys.argv[3]) if len(sys.argv) > 3 else -1
W = int(sys.argv[4]) if len(sys.argv) > 4 else 1180
H = int(sys.argv[5]) if len(sys.argv) > 5 else 860
scheme = sys.argv[6] if len(sys.argv) > 6 else "dark"


class App(Adw.Application):
    def do_activate(self):
        Adw.StyleManager.get_default().set_color_scheme(
            Adw.ColorScheme.FORCE_DARK if scheme == "dark" else Adw.ColorScheme.FORCE_LIGHT)
        self.win = Window(self)
        self.win.set_default_size(W, H)
        self.win.present()
        GLib.timeout_add(1500, self.setup)

    def setup(self):
        self.win.stack.set_visible_child_name(page)
        if os.environ.get("OPEN_MACRO"):
            self.win._open_macro = os.environ["OPEN_MACRO"]
            self.win.rebuild_all()
        if layer >= 0:
            self.win.active_layer = layer
            self.win.rebuild_all()
        GLib.timeout_add(1800, self.shoot)
        return False

    tries = 0

    def shoot(self):
        w, h = self.win.get_width(), self.win.get_height()
        node = None
        for widget in (self.win, self.win.get_content()):
            snap = Gtk.Snapshot()
            if widget is not self.win:  # content alone has no window background
                dark = Adw.StyleManager.get_default().get_dark()
                c = Gdk.RGBA()
                c.parse("#222226" if dark else "#fafafb")
                snap.append_color(c, Graphene.Rect().init(0, 0, w, h))
            Gtk.WidgetPaintable(widget=widget).snapshot(snap, w, h)
            node = snap.to_node()
            if node is not None:
                break
        if node is None:
            self.tries += 1
            if self.tries > 20:
                print("nothing rendered")
                self.quit()
                return False
            return True
        tex = self.win.get_native().get_renderer().render_texture(node, Graphene.Rect().init(0, 0, w, h))
        tex.save_to_png(out)
        print("saved", out, w, h)
        self.quit()
        return False


App(application_id="io.github.spa_raj.LumikeyShot").run([])
