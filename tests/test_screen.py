import gc
import os
import sys
import tempfile
import threading
import types
import unittest
import weakref
from unittest import mock

from lumikey.screen import GRID_H, GRID_W, ScreenSource, _SCALE, _downsample


class _FakeBus:
    def __init__(self):
        self.closed = []

    def call_sync(self, dest, obj, iface, method, *args):
        self.closed.append((dest, obj, iface, method))


class ScreenTests(unittest.TestCase):
    def test_downsample_averages_blocks(self):
        cw, ch = GRID_W * _SCALE, GRID_H * _SCALE
        # Solid (100, 150, 200) image with 4-byte row padding
        stride = cw * 3 + 4
        row = bytes([100, 150, 200]) * cw + b"\x00" * 4
        data = row * ch
        grid = _downsample(data, stride, cw, ch)
        self.assertEqual(len(grid), GRID_W * GRID_H * 3)
        self.assertEqual(grid[:3], bytes([100, 150, 200]))
        self.assertEqual(grid[-3:], bytes([100, 150, 200]))

    def test_run_keeps_dbus_bus_alive_during_capture_and_cleans_up(self):
        rfd, wfd = os.pipe()
        os.close(wfd)
        bus_ref = []
        alive_in_capture = []
        fake_gio = types.SimpleNamespace(DBusCallFlags=types.SimpleNamespace(NONE=0))
        fake_ctx = mock.MagicMock()
        fake_glib = types.SimpleNamespace(MainContext=types.SimpleNamespace(new=lambda: fake_ctx))
        fake_gst = types.SimpleNamespace(init=lambda _: None)
        fake_gi = types.SimpleNamespace(require_version=lambda *a: None)
        fake_repo = types.SimpleNamespace(Gio=fake_gio, GLib=fake_glib, Gst=fake_gst)

        src = ScreenSource(os.path.join(tempfile.mkdtemp(), "token"))

        def fake_open(Gio, GLib, ctx):
            b = _FakeBus()
            bus_ref.append(weakref.ref(b))
            return b, "/org/freedesktop/portal/desktop/session/test", rfd, 42

        def fake_capture(Gst, GLib, ctx, fd, node):
            gc.collect()
            alive_in_capture.append(bus_ref[0]() is not None)
            self.assertEqual(fd, rfd)
            self.assertEqual(node, 42)
            # fd must still be open while capture runs
            os.fstat(fd)

        with mock.patch.dict(sys.modules, {"gi": fake_gi, "gi.repository": fake_repo}), \
                mock.patch.object(src, "_open_portal", side_effect=fake_open), \
                mock.patch.object(src, "_capture", side_effect=fake_capture):
            src._run()

        self.assertEqual(alive_in_capture, [True])
        self.assertIsNone(src.error)
        # Portal session was closed before dropping bus
        self.assertTrue(fake_ctx.push_thread_default.called)
        self.assertTrue(fake_ctx.pop_thread_default.called)
        # PipeWire fd was closed after capture returned
        with self.assertRaises(OSError):
            os.fstat(rfd)

    def test_run_closes_portal_session_and_fd_even_on_capture_error(self):
        rfd, wfd = os.pipe()
        os.close(wfd)
        bus = _FakeBus()
        fake_gio = types.SimpleNamespace(DBusCallFlags=types.SimpleNamespace(NONE=0))
        fake_ctx = mock.MagicMock()
        fake_glib = types.SimpleNamespace(MainContext=types.SimpleNamespace(new=lambda: fake_ctx))
        fake_gst = types.SimpleNamespace(init=lambda _: None)
        fake_gi = types.SimpleNamespace(require_version=lambda *a: None)
        fake_repo = types.SimpleNamespace(Gio=fake_gio, GLib=fake_glib, Gst=fake_gst)

        src = ScreenSource(os.path.join(tempfile.mkdtemp(), "token"))

        def fake_capture(*a):
            raise RuntimeError("boom")

        with mock.patch.dict(sys.modules, {"gi": fake_gi, "gi.repository": fake_repo}), \
                mock.patch.object(src, "_open_portal", return_value=(bus, "/sess/1", rfd, 7)), \
                mock.patch.object(src, "_capture", side_effect=fake_capture):
            src._run()

        self.assertEqual(src.error, "boom")
        self.assertEqual(bus.closed, [
            ("org.freedesktop.portal.Desktop", "/sess/1", "org.freedesktop.portal.Session", "Close")
        ])
        with self.assertRaises(OSError):
            os.fstat(rfd)

    def test_start_restarts_after_stop(self):
        src = ScreenSource(os.path.join(tempfile.mkdtemp(), "token"))
        runs = []
        entered = threading.Event()

        def fake_run():
            runs.append(1)
            entered.set()
            src._stop.wait(timeout=2)

        with mock.patch.object(src, "_run", side_effect=fake_run):
            src.start()
            self.assertTrue(entered.wait(timeout=1))
            src.stop()
            entered.clear()
            src.start()
            self.assertTrue(entered.wait(timeout=1))
            src.stop()
            src._thread.join(timeout=1)
        self.assertEqual(len(runs), 2)


if __name__ == "__main__":
    unittest.main()
