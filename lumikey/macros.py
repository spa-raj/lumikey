"""Macros for the P1-P5 keys.

A macro is a list of actions:
    {"type": "combo",   "keys": "ctrl+shift+t"}
    {"type": "text",    "text": "gg wp\n"}
    {"type": "key",     "key": "a", "state": "press" | "release" | "tap"}
    {"type": "delay",   "ms": 150}
    {"type": "command", "cmd": "make deploy", "terminal": true}   run in your shell
    {"type": "app",     "app": "org.gnome.Nautilus.desktop"}       open an installed app
    {"type": "profile", "name": "Gaming"}            switch lighting profile
    {"type": "brightness", "value": 50 | "+10" | "-10"}
and a play mode:
    "once"        play once per press (default)
    "while_held"  repeat until the key is released
    "toggle"      press to start repeating, press again to stop
"""

import glob
import os
import shutil
import subprocess
import threading
import time
import uuid

from . import uinput


class MacroPlayer:
    def __init__(self, app):
        self.app = app
        self.vk = None
        self.error = None
        self._running = {}   # trigger -> (threading.Event stop flag, start mode)

    def _kb(self):
        if self.vk is None:
            try:
                self.vk = uinput.VirtualKeyboard()
                self.error = None
            except OSError as e:
                self.error = f"/dev/uinput not writable ({e}); run the installer"
                raise
        return self.vk

    def trigger(self, name, macro, pressed):
        mode = macro.get("mode", "once")
        if pressed:
            if mode == "toggle" and name in self._running:
                self._running.pop(name)[0].set()
                return
            if name in self._running:
                return
            stop = threading.Event()
            self._running[name] = (stop, mode)
            threading.Thread(target=self._play, args=(name, macro, stop), daemon=True).start()
        else:
            self.stop_held(name)

    def stop_held(self, name):
        entry = self._running.get(name)
        if entry and entry[1] == "while_held":
            self._running.pop(name)[0].set()

    def _play(self, name, macro, stop):
        mode = macro.get("mode", "once")
        try:
            while True:
                for action in macro.get("actions", []):
                    if stop.is_set():
                        return
                    self.run_action(action)
                if mode == "once" or stop.is_set():
                    return
                time.sleep(max(0.01, macro.get("repeat_delay_ms", 50) / 1000))
        except Exception as e:
            self.app.log(f"macro {name} failed: {e}")
        finally:
            entry = self._running.get(name)
            if entry and entry[0] is stop:
                self._running.pop(name, None)

    def run_action(self, a):
        t = a.get("type")
        if t == "delay":
            time.sleep(max(0, float(a.get("ms", 0))) / 1000)
        elif t == "combo":
            self._kb().combo(a["keys"])
        elif t == "text":
            self._kb().type(a.get("text", ""))
        elif t == "key":
            code = uinput.key_code(a["key"])
            state = a.get("state", "tap")
            if state == "tap":
                self._kb().tap([code])
            else:
                self._kb().key(code, 1 if state == "press" else 0)
        elif t == "command":
            run_command(a.get("cmd", ""), terminal=bool(a.get("terminal")), log=self.app.log)
        elif t == "app":
            open_app(a.get("app", ""), log=self.app.log)
        elif t == "profile":
            self.app.set_active(a["name"])
        elif t == "brightness":
            v = str(a.get("value", "100"))
            cur = self.app.cfg.data.get("brightness", 100)
            new = cur + int(v) if v[0] in "+-" else int(v)
            self.app.set_brightness(new)
        else:
            raise ValueError(f"unknown macro action {t!r}")

    def close(self):
        for ev, _ in self._running.values():
            ev.set()
        if self.vk:
            self.vk.close()


# ---- launching things ---------------------------------------------------------
# Children are started in their own systemd scope, like apps started from the
# desktop, so they keep running if the Lumikey service restarts.

TERMINALS = [  # (program, arguments that come before the command)
    ("xdg-terminal-exec", []),
    ("ptyxis", ["--"]),
    ("gnome-terminal", ["--"]),
    ("kgx", ["--"]),
    ("konsole", ["-e"]),
    ("cosmic-term", ["-e"]),
    ("io.elementary.terminal", ["-e"]),
    ("xfce4-terminal", ["-x"]),
    ("mate-terminal", ["-x"]),
    ("tilix", ["-e"]),
    ("ghostty", ["-e"]),
    ("kitty", []),
    ("alacritty", ["-e"]),
    ("wezterm", ["start", "--"]),
    ("foot", []),
    ("x-terminal-emulator", ["-e"]),
    ("xterm", ["-e"]),
]

_SESSION_ENV_KEYS = (
    "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_CURRENT_DESKTOP",
    "XDG_SESSION_TYPE", "DBUS_SESSION_BUS_ADDRESS", "SWAYSOCK",
    "HYPRLAND_INSTANCE_SIGNATURE",
)


def _session_env(base=None):
    """Return an environment with graphical session vars, querying systemd --user
    when the service started before graphical-session.target imported them."""
    env = dict(os.environ if base is None else base)
    if env.get("WAYLAND_DISPLAY") or env.get("DISPLAY"):
        return env
    if not shutil.which("systemctl"):
        return env
    try:
        out = subprocess.check_output(
            ["systemctl", "--user", "show-environment"],
            stderr=subprocess.DEVNULL, text=True, timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return env
    for line in out.splitlines():
        k, sep, v = line.partition("=")
        if sep and k in _SESSION_ENV_KEYS and not env.get(k):
            env[k] = v
    return env


def _spawn(argv, name, log=print, env=None):
    if shutil.which("systemd-run"):
        unit = f"app-lumikey-{name}-{uuid.uuid4().hex[:8]}"
        argv = ["systemd-run", "--user", "--scope", "--quiet", "--collect", f"--unit={unit}", "--"] + argv
    try:
        proc = subprocess.Popen(argv, env=_session_env(env), start_new_session=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    except OSError as e:
        raise RuntimeError(f"couldn't start {argv[-1]!r}: {e}")

    def watch():
        _, err = proc.communicate()
        if proc.returncode not in (0, None):
            msg = (err or b"").decode(errors="replace").strip().splitlines()
            log(f"macro {name} exited with {proc.returncode}" + (f": {msg[-1]}" if msg else ""))
    threading.Thread(target=watch, daemon=True).start()
    return proc


def _bash():
    return shutil.which("bash") or "/bin/sh"


def user_shell():
    sh = os.environ.get("SHELL") or _bash()
    return sh if os.path.basename(sh) in ("bash", "zsh", "sh", "dash", "ksh") else _bash()


def find_terminal():
    pref = os.environ.get("TERMINAL")
    if pref and shutil.which(pref):
        for prog, args in TERMINALS:
            if os.path.basename(pref) == prog:
                return [pref] + args
        return [pref, "-e"]
    for prog, args in TERMINALS:
        if shutil.which(prog):
            return [prog] + args
    return None


def run_command(cmd, terminal=False, log=print):
    """Run `cmd` through your login shell (so PATH, pipes and && work), optionally in a
    terminal window that stays open until you press Enter."""
    cmd = cmd.strip()
    if not cmd:
        raise ValueError("the command is empty")
    if not terminal:
        return _spawn([user_shell(), "-lc", cmd], "cmd", log)
    term = find_terminal()
    if not term:
        raise RuntimeError("no terminal app found (set $TERMINAL or install a terminal emulator)")
    script = (f"{cmd}\nstatus=$?\necho\n"
              'echo "[Lumikey] finished with exit code $status. Press Enter to close."\nread -r _')
    return _spawn(term + [_bash(), "-lc", script], "term", log)


def _desktop_dirs():
    dirs = [os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")]
    dirs += [d for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if d]
    dirs += ["/var/lib/flatpak/exports/share", os.path.expanduser("~/.local/share/flatpak/exports/share"),
             "/var/lib/snapd/desktop", "/run/current-system/sw/share",
             os.path.expanduser("~/.nix-profile/share")]
    seen, out = set(), []
    for d in dirs:
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out


def _desktop_file(app_id):
    if app_id.startswith("/") and os.path.exists(app_id):
        return app_id
    if not app_id.endswith(".desktop"):
        app_id += ".desktop"
    escaped = glob.escape(app_id)
    for d in _desktop_dirs():
        app_dir = os.path.join(d, "applications")
        if not os.path.isdir(app_dir):
            continue
        direct = os.path.join(app_dir, app_id)
        if os.path.exists(direct):
            return direct
        for path in glob.glob(os.path.join(app_dir, "**", escaped), recursive=True):
            return path
        for path in glob.glob(os.path.join(app_dir, "**", "*.desktop"), recursive=True):
            if os.path.relpath(path, app_dir).replace(os.sep, "-") == app_id:
                return path
    return None


def _desktop_id(path):
    """Return the canonical XDG desktop ID for `path` (e.g. 'vendor-sub.desktop')."""
    abspath = os.path.abspath(path)
    for d in _desktop_dirs():
        app_dir = os.path.abspath(os.path.join(d, "applications"))
        try:
            if os.path.commonpath([abspath, app_dir]) == app_dir:
                return os.path.relpath(abspath, app_dir).replace(os.sep, "-")
        except ValueError:
            continue
    return os.path.basename(path)


def open_app(app_id, log=print):
    """Open an installed app by its desktop id, e.g. 'firefox_firefox.desktop'."""
    if not app_id:
        raise ValueError("choose an app for this step")
    path = _desktop_file(app_id)
    if not path:
        raise RuntimeError(f"app {app_id!r} isn't installed")
    if shutil.which("gio"):
        return _spawn(["gio", "launch", path], "app", log)
    if shutil.which("gtk-launch"):
        return _spawn(["gtk-launch", _desktop_id(path)], "app", log)
    raise RuntimeError("can't open apps: install 'gio' (glib2 / libglib2.0-bin) or 'gtk-launch'")


def _scan_desktop_apps():
    """Pure-Python fallback for listing apps when PyGObject isn't installed (e.g. SteamOS)."""
    seen = {}
    for d in _desktop_dirs():
        app_dir = os.path.join(d, "applications")
        if not os.path.isdir(app_dir):
            continue
        for path in glob.glob(os.path.join(app_dir, "**", "*.desktop"), recursive=True):
            app_id = os.path.relpath(path, app_dir).replace(os.sep, "-")
            if app_id in seen:
                continue
            try:
                in_entry, name, hidden, typ = False, None, False, None
                with open(path, encoding="utf-8", errors="replace") as f:
                    for line in f:
                        s = line.strip()
                        if s.startswith("["):
                            in_entry = (s == "[Desktop Entry]")
                        elif in_entry and "=" in s:
                            k, v = s.split("=", 1)
                            k, v = k.strip(), v.strip()
                            if k == "Name" and name is None:
                                name = v
                            elif k == "Type":
                                typ = v
                            elif k in ("NoDisplay", "Hidden") and v.lower() == "true":
                                hidden = True
                if typ == "Application" and not hidden and name:
                    seen[app_id] = name
            except OSError:
                continue
    return sorted(seen.items(), key=lambda a: a[1].lower())


def installed_apps():
    """[(desktop id, name)] of apps shown in the app menu."""
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio
    except (ImportError, ValueError):
        return _scan_desktop_apps()
    apps = []
    for info in Gio.AppInfo.get_all():
        if info.should_show() and info.get_id():
            apps.append((info.get_id(), info.get_display_name() or info.get_id()))
    return sorted(apps, key=lambda a: a[1].lower())
