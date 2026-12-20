"""Read key presses from /dev/input/event* without python-evdev."""

import fcntl
import os
import select
import struct
import threading
import time

EVENT = struct.Struct("llHHi")   # struct input_event on 64-bit Linux
EV_KEY = 0x01
EVIOCGRAB = 0x40044590


class KeyReader:
    """Calls callback(code, value, node) for every key event on the given nodes.

    value: 1 = press, 0 = release, 2 = autorepeat.
    Nodes listed in `grab` are grabbed exclusively, so their keys reach only us.
    """

    def __init__(self, nodes_fn, callback, grab_fn=None):
        self.nodes_fn = nodes_fn
        self.callback = callback
        self.grab_fn = grab_fn or (lambda: set())
        self.fds = {}
        self.errors = {}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="lumikey-input", daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()

    def grabbed(self):
        return {node for node, g in list(self.fds.values()) if g}

    def _sync(self):
        want = set(self.nodes_fn())
        grab = self.grab_fn()
        for fd, (node, grabbed) in list(self.fds.items()):
            if node not in want or grabbed != (node in grab):
                self._close(fd)
        have = {n for n, _ in self.fds.values()}
        for node in want - have:
            try:
                fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK)
            except OSError as e:
                self.errors[node] = str(e)
                continue
            g = node in grab
            if g:
                try:
                    fcntl.ioctl(fd, EVIOCGRAB, 1)
                except OSError as e:
                    self.errors[node] = f"grab failed: {e}"
                    g = False
            self.errors.pop(node, None)
            self.fds[fd] = (node, g)

    def _close(self, fd):
        node, g = self.fds.pop(fd)
        try:
            if g:
                fcntl.ioctl(fd, EVIOCGRAB, 0)
        except OSError:
            pass
        try:
            os.close(fd)
        except OSError:
            pass

    def _run(self):
        last_sync = 0
        while not self._stop.is_set():
            now = time.monotonic()
            if now - last_sync > 1.0:
                self._sync()
                last_sync = now
            if not self.fds:
                time.sleep(0.5)
                continue
            try:
                ready, _, _ = select.select(list(self.fds), [], [], 0.5)
            except (OSError, ValueError):
                self.fds = {fd: v for fd, v in self.fds.items() if _alive(fd)}
                continue
            for fd in ready:
                try:
                    data = os.read(fd, EVENT.size * 64)
                except BlockingIOError:
                    continue
                except OSError:  # unplugged
                    self._close(fd)
                    continue
                node = self.fds.get(fd, ("?", False))[0]
                for off in range(0, len(data) - EVENT.size + 1, EVENT.size):
                    _, _, typ, code, value = EVENT.unpack_from(data, off)
                    if typ == EV_KEY:
                        try:
                            self.callback(code, value, node)
                        except Exception:
                            pass
        for fd in list(self.fds):
            self._close(fd)


def _alive(fd):
    try:
        os.fstat(fd)
        return True
    except OSError:
        return False
