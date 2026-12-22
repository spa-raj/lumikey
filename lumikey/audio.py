"""Audio levels for the visualizer effect.

Records what is playing (the default output's monitor) with PipeWire's
pw-record and splits it into frequency bands with the Goertzel algorithm,
so no numpy is needed.
"""

import array
import math
import shutil
import subprocess
import threading

RATE = 8000
BLOCK = 256
BANDS = 12


def _band_freqs(n=BANDS, lo=45.0, hi=3600.0):
    return [lo * (hi / lo) ** (i / (n - 1)) for i in range(n)]


class AudioSource:
    def __init__(self):
        self.bands = [0.0] * BANDS
        self.error = None
        self._proc = None
        self._thread = None
        self._stop = threading.Event()
        self._coefs = [2 * math.cos(2 * math.pi * f / RATE) for f in _band_freqs()]
        self._window = [0.5 - 0.5 * math.cos(2 * math.pi * i / (BLOCK - 1)) for i in range(BLOCK)]
        self._peak = 1e-3

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        if not shutil.which("pw-record"):
            self.error = "pw-record not found (install PipeWire tools: pipewire-bin / pipewire-utils / pipewire-tools / pipewire)"
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="lumikey-audio", daemon=True)
        self._thread.start()

    def _reap(self, proc):
        if proc is None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)
        except OSError:
            pass

    def stop(self):
        self._stop.set()
        proc = self._proc
        if proc:
            try:
                proc.terminate()
            except OSError:
                pass
        self.bands = [0.0] * BANDS

    def _run(self):
        cmd = ["pw-record", "-P", "{ stream.capture.sink=true node.name=lumikey-visualizer }",
               "--rate", str(RATE), "--channels", "1", "--format", "s16", "--latency", "32ms", "-"]
        try:
            self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError as e:
            self.error = str(e)
            return
        need = BLOCK * 2
        try:
            while not self._stop.is_set():
                data = self._proc.stdout.read(need)
                if not data or len(data) < need:
                    break
                self._analyse(array.array("h", data))
        finally:
            self._reap(self._proc)
            self._proc = None

    def _analyse(self, samples):
        x = [s * w for s, w in zip(samples, self._window)]
        mags = []
        for coef in self._coefs:
            s1 = s2 = 0.0
            for v in x:
                s0 = v + coef * s1 - s2
                s2, s1 = s1, s0
            p = s1 * s1 + s2 * s2 - coef * s1 * s2
            mags.append(math.sqrt(max(p, 0.0)))
        # tilt so treble is as visible as bass, then auto-gain
        mags = [m * (1 + i * 0.35) for i, m in enumerate(mags)]
        top = max(mags)
        self._peak = max(top, self._peak * 0.995, 200.0)
        new = [min(1.0, m / self._peak) for m in mags]
        # fast attack, slow release
        self.bands = [n if n > o else o * 0.82 for n, o in zip(new, self.bands)]
