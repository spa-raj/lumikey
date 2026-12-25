"""lumikey command line.

Talks to the running service when there is one; for one-shot lighting commands
it falls back to writing to the keyboard directly.
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

from . import __version__
from . import color as C
from .config import CONFIG_DIR, GROUPS, MACRO_KEYS, expand, format_trigger, resolve_macro
from .devices import sequencer as SEQ

QUICK = "Quick"
# Never route local 127.0.0.1 daemon calls through system HTTP proxies.
_HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Api:
    def __init__(self):
        try:
            with open(os.path.join(CONFIG_DIR, "token")) as f:
                self.token = f.read().strip()
            with open(os.path.join(CONFIG_DIR, "port")) as f:
                self.port = int(f.read().strip())
        except (OSError, ValueError):
            self.token, self.port = None, None

    def call(self, method, path, body=None):
        if not self.token:
            raise ConnectionError("service not running")
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={"X-Lumikey-Token": self.token, "Content-Type": "application/json"})
        try:
            with _HTTP.open(req, timeout=5) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read()).get("error")
            except Exception:
                msg = str(e)
            raise SystemExit(f"error: {msg}")
        except (urllib.error.URLError, OSError) as e:
            raise ConnectionError(str(e))

    def alive(self):
        try:
            self.call("GET", "/api/state")
            return True
        except ConnectionError:
            return False


def _apply(api, profile, direct):
    """Save `profile` as the Quick profile and switch to it (or write directly)."""
    if api.alive():
        api.call("PUT", f"/api/profiles/{QUICK}", profile)
        api.call("POST", "/api/active", {"name": QUICK})
        return
    from .devices import open_first
    dev = open_first()
    direct(dev)
    dev.close()
    print("(service not running: applied directly; it will reset after sleep or unplug)")


def cmd_static(a, api):
    col = C.parse(a.color)
    prof = {"mode": "layers", "layers": [{"name": "Static", "effect": "static", "keys": ["all"],
                                          "params": {"color": C.to_hex(col)}}], "macros": {}}
    _apply(api, prof, lambda d: d.set_colors({k: col for k in SEQ.KEYS}))


def cmd_keys(a, api):
    if len(a.pairs) % 2:
        raise SystemExit("give key/group and colour pairs, e.g.: lumikey keys all red pkeys white wasd 00ff00")
    m = {}
    for i in range(0, len(a.pairs), 2):
        col = C.to_hex(C.parse(a.pairs[i + 1]))
        for k in expand([a.pairs[i]]):
            m[k] = col
        if not expand([a.pairs[i]]):
            raise SystemExit(f"unknown key or group {a.pairs[i]!r} (see `lumikey list-keys`)")
    prof = {"mode": "layers", "layers": [{"name": "Keys", "effect": "perkey", "keys": ["all"],
                                          "params": {"colors": m}}], "macros": {}}
    _apply(api, prof, lambda d: d.set_colors({k: C.parse(v) for k, v in m.items()}))


def cmd_effect(a, api):
    hw = {"effect": a.name, "theme": a.theme, "speed": a.speed, "direction": a.direction, "size": a.size}
    if a.colors:
        hw["theme"] = "custom"
        hw["colors"] = [C.to_hex(C.parse(c)) for c in a.colors]
    SEQ.effect_packets(**hw)  # validate before touching anything
    prof = {"mode": "hardware", "hardware": hw, "layers": [], "macros": {}}
    _apply(api, prof, lambda d: d.set_effect(**hw))


def cmd_off(a, api):
    a.color = "000000"
    cmd_static(a, api)


def cmd_profile(a, api):
    st = api.call("GET", "/api/state")
    if a.use:
        api.call("POST", "/api/active", {"name": a.use})
        print(f"active profile: {a.use}")
        return
    if a.export:
        print(json.dumps(api.call("GET", f"/api/profiles/{a.export}")["profile"], indent=2))
        return
    if a.import_file:
        with open(a.import_file) as f:
            prof = json.load(f)
        name = a.name or os.path.splitext(os.path.basename(a.import_file))[0]
        api.call("PUT", f"/api/profiles/{name}", prof)
        print(f"imported profile: {name}")
        return
    for name in st["config"]["profiles"]:
        print(("* " if name == st["config"]["active"] else "  ") + name)


def cmd_brightness(a, api):
    api.call("POST", "/api/brightness", {"value": a.value})


def cmd_status(a, api):
    if not api.alive():
        print("service: not running  (start it with: systemctl --user start lumikey)")
        print("keyboard:", "found" if SEQ.Sequencer.present() else "not found")
        return
    st = api.call("GET", "/api/state")
    d = st["device"]
    print(f"service: running (v{st['version']}) on http://127.0.0.1:{api.port}/")
    print(f"keyboard: {'connected ' + d['path'] if d['connected'] else 'not connected: ' + str(d['error'])}")
    print(f"profile: {st['config']['active']}   brightness: {st['config']['brightness']}%")
    cfg = st["config"]
    active_prof = cfg["profiles"][cfg["active"]]
    extra = sorted((set(cfg.get("macros") or {}) | set(active_prof.get("macros") or {})) - set(MACRO_KEYS))
    on = [format_trigger(k) for k in list(MACRO_KEYS) + extra if resolve_macro(cfg, k)]
    print(f"macros: {', '.join(on) or 'none'}")
    if st.get("last_macro_key"):
        print(f"last macro key: {st['last_macro_key']['label']} ({st['last_macro_key']['ago']} s ago)")
    for k, v in st["sources"].items():
        if v:
            print(f"{k}: {v}")
    for n, e in st["input"]["errors"].items():
        print(f"input {n}: {e}")


def cmd_gnome_focus(a, api):
    from .macros import gnome_helper_status, install_gnome_helper, uninstall_gnome_helper
    if a.install:
        st = install_gnome_helper()
        if st["active"]:
            print("GNOME window focus helper installed and active.")
        elif st["needs_relogin"]:
            print("GNOME window focus helper installed and enabled. Log out and back in so GNOME Shell activates it.")
        else:
            print("GNOME window focus helper installed.")
        return
    if a.uninstall:
        uninstall_gnome_helper()
        print("GNOME window focus helper removed.")
        return
    st = gnome_helper_status()
    print(f"gnome session: {'yes' if st['gnome'] else 'no'}")
    print(f"installed: {'yes' if st['installed'] else 'no'}")
    print(f"active: {'yes' if st['active'] else 'no'}")


def cmd_learn(a, api):
    print("Nothing to learn any more: Lumikey asks the keyboard which macro key was pressed.")


def cmd_identify(a, api):
    keys = [k for k in a.keys if not k.isdigit()]
    slots = [int(k) for k in a.keys if k.isdigit()]
    if api.alive():
        api.call("POST", "/api/identify", {"keys": expand(keys) if keys else [], "slots": slots,
                                           "seconds": a.seconds})
    else:
        from .devices import open_first
        dev = open_first()
        dev.set_colors({**{k: (255, 255, 255) for k in expand(keys)}, **{s: (255, 255, 255) for s in slots}})
        dev.close()


def cmd_list_keys(a, api):
    print("Groups:")
    for g, ks in GROUPS.items():
        print(f"  {g}: {' '.join(ks) if g != 'all' else '(every key)'}")
    print("Keys:\n  " + " ".join(SEQ.KEYS))


def cmd_ui(a, api):
    from . import gui
    if not a.web:
        if gui.available():
            return gui.main([sys.argv[0]])
        v = gui.adw_version()
        why = (f"libadwaita {v[0]}.{v[1]} is older than {gui.MIN_ADW[0]}.{gui.MIN_ADW[1]}" if v
               else "GTK 4 / libadwaita isn't installed")
        print(f"{why}, so opening the browser panel instead.", file=sys.stderr)
    if not api.alive():
        raise SystemExit("service not running (systemctl --user start lumikey)")
    import webbrowser
    webbrowser.open(f"http://127.0.0.1:{api.port}/")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lumikey", description="RGB lighting and macros for the HP OMEN Sequencer")
    ap.add_argument("--version", action="version", version=f"lumikey {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("ui", help="open the Lumikey app")
    p.add_argument("--web", action="store_true", help="open the browser panel instead")
    sub.add_parser("gui", help=argparse.SUPPRESS)
    sub.add_parser("status", help="show service and keyboard status")
    p = sub.add_parser("static", help="whole keyboard one colour")
    p.add_argument("color")
    sub.add_parser("off", help="lights off")
    p = sub.add_parser("keys", help="per-key colours: KEY|GROUP COLOR ...")
    p.add_argument("pairs", nargs="+")
    p = sub.add_parser("effect", help="built-in animation")
    p.add_argument("name", choices=list(SEQ.EFFECTS))
    p.add_argument("--theme", default="ocean", choices=list(SEQ.THEMES))
    p.add_argument("--colors", nargs="+", help="2-4 colours (sets theme to custom)")
    p.add_argument("--speed", default="medium", choices=list(SEQ.SPEEDS))
    p.add_argument("--direction", default="right", choices=list(SEQ.WAVE_DIRECTIONS))
    p.add_argument("--size", default="medium", choices=list(SEQ.RIPPLE_SIZES))
    p = sub.add_parser("profile", help="list, switch, import or export profiles")
    p.add_argument("--use", metavar="NAME")
    p.add_argument("--export", metavar="NAME")
    p.add_argument("--import", dest="import_file", metavar="FILE")
    p.add_argument("--name", help="name for an imported profile")
    p = sub.add_parser("brightness", help="0-100")
    p.add_argument("value", type=int)
    sub.add_parser("learn", help=argparse.SUPPRESS)
    p = sub.add_parser("identify", help="light only these keys/groups (or LED slot numbers)")
    p.add_argument("keys", nargs="+")
    p.add_argument("--seconds", type=float, default=3)
    sub.add_parser("list-keys", help="key and group names")
    p = sub.add_parser("gnome-focus", help="install or check the GNOME Wayland window focus/maximize helper")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--install", action="store_true", help="install and enable the GNOME Shell helper extension")
    g.add_argument("--uninstall", action="store_true", help="remove the GNOME Shell helper extension")
    p = sub.add_parser("daemon", help="run the service in the foreground")
    p.add_argument("--port", type=int)

    a = ap.parse_args(argv)
    if a.cmd == "gui":
        from . import gui
        return gui.main([sys.argv[0]])
    if a.cmd == "daemon":
        from . import daemon
        return daemon.main(["--port", str(a.port)] if a.port else [])
    api = Api()
    fn = globals()["cmd_" + a.cmd.replace("-", "_")]
    try:
        fn(a, api)
    except ConnectionError:
        raise SystemExit("the Lumikey service isn't running. Start it with: systemctl --user start lumikey")
    except (FileNotFoundError, PermissionError, ValueError) as e:
        raise SystemExit(f"error: {e}")


if __name__ == "__main__":
    sys.exit(main())
