"""Native GTK 4 / libadwaita app for Lumikey."""


def available():
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, Gtk
        return bool(Adw and Gtk)
    except (ImportError, ValueError):
        return False


def main(argv=None):
    import sys

    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gio

    from .window import APP_ID, Window

    class App(Adw.Application):
        def __init__(self):
            super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
            self.set_accels_for_action("window.close", ["<Ctrl>w"])
            self.set_accels_for_action("app.quit", ["<Ctrl>q"])
            quit_ = Gio.SimpleAction.new("quit", None)
            quit_.connect("activate", lambda *_: self.quit())
            self.add_action(quit_)

        def do_activate(self):
            win = self.get_active_window() or Window(self)
            win.present()

    return App().run(argv if argv is not None else sys.argv[:1])


if __name__ == "__main__":
    raise SystemExit(main())
