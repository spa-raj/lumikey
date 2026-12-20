"""Macros for the P1-P5 keys.

A macro is a list of actions:
    {"type": "combo",   "keys": "ctrl+shift+t"}
    {"type": "text",    "text": "gg wp\n"}
    {"type": "key",     "key": "a", "state": "press" | "release" | "tap"}
    {"type": "delay",   "ms": 150}
    {"type": "command", "cmd": "firefox"}
    {"type": "profile", "name": "Gaming"}            switch lighting profile
    {"type": "brightness", "value": 50 | "+10" | "-10"}
and a play mode:
    "once"        play once per press (default)
    "while_held"  repeat until the key is released
    "toggle"      press to start repeating, press again to stop
"""

import shlex
import subprocess
import threading
import time

from . import uinput


class MacroPlayer:
    def __init__(self, app):
        self.app = app
        self.vk = None
        self.error = None
        self._running = {}   # trigger -> threading.Event (stop flag)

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
                self._running.pop(name).set()
                return
            if name in self._running:
                return
            stop = threading.Event()
            self._running[name] = stop
            threading.Thread(target=self._play, args=(name, macro, stop), daemon=True).start()
        elif mode == "while_held" and name in self._running:
            self._running.pop(name).set()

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
            if self._running.get(name) is stop:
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
            subprocess.Popen(shlex.split(a["cmd"]), start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
        for ev in self._running.values():
            ev.set()
        if self.vk:
            self.vk.close()
