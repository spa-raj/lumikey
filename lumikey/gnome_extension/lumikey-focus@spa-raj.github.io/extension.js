import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const BUS_NAME = 'io.github.spa_raj.Lumikey.WindowHelper';
const OBJECT_PATH = '/io/github/spa_raj/Lumikey/WindowHelper';

const IFACE_XML = `
<node>
  <interface name="${BUS_NAME}">
    <method name="OpenOrFocus">
      <arg name="app_id" type="s" direction="in"/>
      <arg name="wm_class" type="s" direction="in"/>
      <arg name="maximize" type="b" direction="in"/>
      <arg name="handled" type="b" direction="out"/>
    </method>
  </interface>
</node>
`;

function isWindowMaximized(win) {
    if (!win)
        return false;
    if (typeof win.is_maximized === 'function')
        return win.is_maximized();
    if (typeof win.get_maximized === 'function')
        return win.get_maximized() === Meta.MaximizeFlags.BOTH;
    return Boolean(win.maximized_horizontally && win.maximized_vertically);
}

function maximizeWindow(win) {
    if (!win)
        return;
    try {
        // GNOME 49+ removed the Meta.MaximizeFlags parameter from maximize().
        if (win.maximize.length === 0)
            win.maximize();
        else
            win.maximize(Meta.MaximizeFlags.BOTH);
    } catch (_e) {
        // Ignore fixed-size or already-closed windows.
    }
}

function windowMatches(win, stem, wmClassLower) {
    if (!win || win.skip_taskbar)
        return false;
    const candidates = [
        win.get_wm_class?.(),
        win.get_wm_class_instance?.(),
        win.get_gtk_application_id?.(),
    ].filter(Boolean).map(s => s.toLowerCase());
    if (wmClassLower && candidates.includes(wmClassLower))
        return true;
    return Boolean(stem) && candidates.includes(stem);
}

function pickBestWindow(windows) {
    if (!windows || windows.length === 0)
        return null;
    const normal = windows.filter(w => w && !w.skip_taskbar);
    const pool = normal.length > 0 ? normal : windows;
    const focused = global.display.focus_window;
    if (focused && pool.includes(focused))
        return focused;
    return pool.reduce((best, w) =>
        (w.get_user_time?.() ?? 0) > (best.get_user_time?.() ?? 0) ? w : best, pool[0]);
}

export default class LumikeyFocusExtension extends Extension {
    enable() {
        this._pending = new Set();
        this._dbus = Gio.DBusExportedObject.wrapJSObject(IFACE_XML, this);
        this._dbus.export(Gio.DBus.session, OBJECT_PATH);
        this._ownerId = Gio.DBus.session.own_name(
            BUS_NAME,
            Gio.BusNameOwnerFlags.NONE,
            null,
            null
        );
    }

    disable() {
        for (const cleanup of [...this._pending])
            cleanup();
        this._pending.clear();

        if (this._ownerId) {
            Gio.DBus.session.unown_name(this._ownerId);
            this._ownerId = 0;
        }
        if (this._dbus) {
            this._dbus.unexport();
            this._dbus = null;
        }
    }

    _focusWindow(win, maximize) {
        if (win.minimized)
            win.unminimize();
        Main.activateWindow(win);
        if (maximize) {
            maximizeWindow(win);
            // Some Wayland apps ignore maximize before their first frame commits.
            let idleId = 0;
            const cancelIdle = () => {
                if (idleId) {
                    GLib.source_remove(idleId);
                    idleId = 0;
                }
            };
            idleId = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
                idleId = 0;
                this._pending.delete(cancelIdle);
                if (win.get_compositor_private?.())
                    maximizeWindow(win);
                return GLib.SOURCE_REMOVE;
            });
            this._pending.add(cancelIdle);
        }
    }

    _watchAndMaximize(app, stem, wmClassLower) {
        let done = false;
        let appSig = 0;
        let dispSig = 0;
        let timeoutId = 0;

        const cleanup = () => {
            if (done)
                return;
            done = true;
            if (appSig) {
                app.disconnect(appSig);
                appSig = 0;
            }
            if (dispSig) {
                global.display.disconnect(dispSig);
                dispSig = 0;
            }
            if (timeoutId) {
                GLib.source_remove(timeoutId);
                timeoutId = 0;
            }
            this._pending.delete(cleanup);
        };

        const apply = win => {
            if (!win || done)
                return;
            cleanup();
            this._focusWindow(win, true);
        };

        appSig = app.connect('windows-changed', () => {
            const win = pickBestWindow(app.get_windows());
            if (win)
                apply(win);
        });
        dispSig = global.display.connect('window-created', (_display, win) => {
            if (windowMatches(win, stem, wmClassLower))
                apply(win);
        });
        timeoutId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 15, () => {
            timeoutId = 0;
            cleanup();
            return GLib.SOURCE_REMOVE;
        });
        this._pending.add(cleanup);
    }

    OpenOrFocus(appId, wmClass, maximize) {
        if (!appId)
            return false;
        const desktopId = appId.endsWith('.desktop') ? appId : `${appId}.desktop`;
        const stem = desktopId.slice(0, -8).toLowerCase();
        const wmClassLower = (wmClass || '').toLowerCase();
        const appSys = Shell.AppSystem.get_default();
        const app = appSys.lookup_app(desktopId);

        let win = app ? pickBestWindow(app.get_windows()) : null;
        if (!win) {
            const matches = global.get_window_actors()
                .map(a => a.meta_window)
                .filter(w => windowMatches(w, stem, wmClassLower));
            win = pickBestWindow(matches);
        }

        if (win) {
            const isFocused = Boolean(win.has_focus?.() || global.display.focus_window === win);
            if (!win.minimized && isFocused && isWindowMaximized(win)) {
                win.minimize();
                return true;
            }
            this._focusWindow(win, Boolean(maximize));
            return true;
        }

        if (app) {
            if (maximize)
                this._watchAndMaximize(app, stem, wmClassLower);
            app.activate();
            return true;
        }

        return false;
    }
}
