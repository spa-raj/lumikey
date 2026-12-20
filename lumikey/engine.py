"""The lighting engine: owns the keyboard, renders layers, survives unplug/sleep."""

import threading
import time

from . import color as C
from . import devices
from . import effects as E
from .config import expand


def _boot_gap():
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()


class Engine:
    def __init__(self, cfg, audio=None, screen=None, log=print):
        self.cfg = cfg
        self.audio = audio
        self.screen = screen
        self.log = log
        self.dev = None
        self.dev_error = None
        self.layers = []          # [(spec, Effect)]
        self.mode = "layers"
        self.hardware = {}
        self.frame = {}           # last rendered colours, for the UI preview
        self.dirty = threading.Event()
        self.lock = threading.RLock()
        self._stop = threading.Event()
        self._t0 = time.monotonic()
        self.hold_until = 0.0     # pause rendering (identify / preview)
        self._thread = threading.Thread(target=self._run, name="lumikey-engine", daemon=True)
        self.load()

    # ---- profile -------------------------------------------------------------
    def load(self):
        prof = self.cfg.active_profile
        with self.lock:
            self.mode = prof.get("mode", "layers")
            self.hardware = dict(prof.get("hardware") or {})
            built = []
            for spec in prof.get("layers", []):
                if spec.get("enabled", True) is False:
                    continue
                try:
                    built.append((spec, E.create(spec["effect"], expand(spec.get("keys")), spec.get("params"))))
                except Exception as e:
                    self.log(f"layer {spec.get('name')!r} skipped: {e}")
            self.layers = built
        self._update_sources()
        self.dirty.set()

    def _update_sources(self):
        needs = set()
        if self.mode == "layers":
            for _, fx in self.layers:
                needs.update(fx.needs)
        if self.audio:
            self.audio.start() if "audio" in needs else self.audio.stop()
        if self.screen:
            self.screen.start() if "screen" in needs else self.screen.stop()

    # ---- inputs for effects -------------------------------------------------
    def audio_bands(self):
        return self.audio.bands if self.audio else []

    def screen_image(self):
        return self.screen.image if self.screen else None

    def key_event(self, name):
        t = time.monotonic() - self._t0
        with self.lock:
            for _, fx in self.layers:
                if fx.reactive and name in fx.keys:
                    fx.on_key(name, t)

    def identify(self, keys, seconds=2.0, colour=(255, 255, 255)):
        """Light only `keys` for a moment (used to find keys and test the mapping)."""
        frame = {k: colour for k in keys}
        self.hold_until = time.monotonic() + seconds
        self.frame = frame
        if self.dev:
            try:
                self.dev.set_colors(frame)
            except OSError as e:
                self._drop_device(e)
        threading.Timer(seconds + 0.05, self.dirty.set).start()

    # ---- rendering ----------------------------------------------------------
    @property
    def animated(self):
        return self.mode == "layers" and any(fx.animated for _, fx in self.layers)

    def render(self, t=None):
        if t is None:
            t = time.monotonic() - self._t0
        frame = {}
        with self.lock:
            for _, fx in self.layers:
                try:
                    frame.update(fx.render(t, self))
                except Exception as e:
                    self.log(f"effect {fx.kind} failed: {e}")
        b = max(0, min(100, int(self.cfg.data.get("brightness", 100)))) / 100
        return {k: C.finalize(c, b) for k, c in frame.items()}

    def _hardware_kwargs(self):
        hw = dict(self.hardware)
        kw = {k: hw[k] for k in ("theme", "speed", "direction", "size") if k in hw}
        if hw.get("colors"):
            b = max(0, min(100, int(self.cfg.data.get("brightness", 100)))) / 100
            kw["colors"] = [C.finalize(C.parse(c), b) for c in hw["colors"]]
        return hw.get("effect", "wave"), kw

    # ---- device -------------------------------------------------------------
    def _ensure_device(self):
        if self.dev:
            return True
        try:
            self.dev = devices.open_first()
            self.dev_error = None
            self.log(f"connected: {self.dev.name} at {self.dev.path}")
            self.dirty.set()
            return True
        except (FileNotFoundError, PermissionError, OSError) as e:
            if str(e) != self.dev_error:
                self.log(str(e))
            self.dev_error = str(e)
            return False

    def _drop_device(self, why):
        self.log(f"keyboard lost ({why}); waiting for it to come back")
        try:
            self.dev.close()
        except Exception:
            pass
        self.dev = None

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self.dirty.set()
        self._thread.join(timeout=2)
        if self.dev:
            self.dev.close()

    def _run(self):
        gap = _boot_gap()
        last_check = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            # resume from suspend: the keyboard forgets its colours
            g = _boot_gap()
            if g - gap > 1.5:
                self.log("resumed from sleep; reapplying lighting")
                if self.dev:
                    self._drop_device("system resumed")
                self.dirty.set()
            gap = g
            if now - last_check > 1.0:
                last_check = now
                if self.dev and not devices.any_present():
                    self._drop_device("unplugged")
                self._ensure_device()

            if now < self.hold_until:
                time.sleep(0.05)
                continue

            animated = self.animated
            if not animated:
                self.dirty.wait(timeout=1.0)
                if not self.dirty.is_set():
                    continue
            self.dirty.clear()

            try:
                with self.lock:
                    mode = self.mode
                if mode == "hardware":
                    effect, kw = self._hardware_kwargs()
                    self.frame = {}
                    if self.dev:
                        self.dev.set_effect(effect, **kw)
                else:
                    frame = self.render()
                    self.frame = frame
                    if self.dev:
                        if animated:
                            self.dev.stream_frame(frame)
                        else:
                            self.dev.set_colors(frame)
            except ValueError as e:
                self.log(f"bad settings: {e}")
            except OSError as e:
                if self.dev:
                    self._drop_device(e)
            if animated:
                fps = max(5, min(60, int(self.cfg.data.get("fps", 30))))
                spent = time.monotonic() - now
                time.sleep(max(0.0, 1.0 / fps - spent))
