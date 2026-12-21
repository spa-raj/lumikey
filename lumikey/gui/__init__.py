"""Native GTK 4 / libadwaita app for Lumikey."""


MIN_ADW = (1, 5)


def version_ok(major, minor, need=MIN_ADW):
    return (major, minor) >= need


def adw_version():
    """The installed libadwaita version as (major, minor), or None if it can't be loaded."""
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, Gtk
        if Gtk.get_major_version() < 4:
            return None
        return Adw.get_major_version(), Adw.get_minor_version()
    except (ImportError, ValueError, AttributeError):
        return None


def available():
    """True if the native app can run: GTK 4 and libadwaita 1.5 or newer."""
    v = adw_version()
    return v is not None and version_ok(*v)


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
