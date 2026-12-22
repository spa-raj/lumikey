"""Screen colours for the ambient (screen sync) effect.

Works on Wayland and X11 through the desktop's ScreenCast portal, the same
permission flow screen-sharing apps use. The first start shows a "share your
screen" prompt; the portal's restore token is saved so later starts are silent.
Frames come from PipeWire through GStreamer and are shrunk to a tiny grid.
"""

import os
import threading
import time

GRID_W, GRID_H = 24, 8
_SCALE = 4  # capture at GRID * SCALE, then average blocks for smooth colours


class ScreenSource:
    def __init__(self, token_path):
        self.token_path = token_path
        self.image = None      # (w, h, bytes RGB)
        self.error = None
        self._thread = None
        self._stop = threading.Event()
        self._pipeline = None

    def start(self):
        if self._thread and self._thread.is_alive():
            if not self._stop.is_set():
                return
            self._thread.join(timeout=2)
            if self._thread.is_alive():
                return
        self._stop.clear()
        self.error = None
        self._thread = threading.Thread(target=self._run, name="lumikey-screen", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    # -- portal -------------------------------------------------------------
    def _run(self):
        try:
            import gi
            gi.require_version("Gst", "1.0")
            from gi.repository import Gio, GLib, Gst
        except Exception as e:  # pragma: no cover - depends on system packages
            self.error = f"GStreamer/PyGObject missing: {e}"
            return
        Gst.init(None)
        ctx = GLib.MainContext.new()
        ctx.push_thread_default()
        # Keep the D-Bus connection and portal session alive for the whole capture:
        # if `bus` is garbage-collected after _open_portal(), GIO disconnects and
        # xdg-desktop-portal tears down the ScreenCast node while pipewiresrc connects.
        bus = session = fd = None
        try:
            bus, session, fd, node = self._open_portal(Gio, GLib, ctx)
            self._capture(Gst, GLib, ctx, fd, node)
        except Exception as e:
            self.error = str(e)
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            if bus is not None and session:
                self._close_session(bus, session, Gio)
            ctx.pop_thread_default()

    def _close_session(self, bus, session, Gio):
        try:
            bus.call_sync("org.freedesktop.portal.Desktop", session,
                          "org.freedesktop.portal.Session", "Close",
                          None, None, Gio.DBusCallFlags.NONE, -1, None)
        except Exception:
            pass

    def _open_portal(self, Gio, GLib, ctx):
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        sender = bus.get_unique_name()[1:].replace(".", "_")
        dest, path, iface = ("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                             "org.freedesktop.portal.ScreenCast")
        counter = [0]

        def request(method, args_fn):
            counter[0] += 1
            token = f"lumikey{os.getpid()}_{counter[0]}"
            handle = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
            box = {}

            def on_response(conn, snd, obj, ifc, sig, params, *_):
                box["code"], box["results"] = params.unpack()

            sub = bus.signal_subscribe(dest, "org.freedesktop.portal.Request", "Response", handle,
                                       None, Gio.DBusSignalFlags.NO_MATCH_RULE, on_response)
            bus.call_sync(dest, path, iface, method, args_fn(token), None,
                          Gio.DBusCallFlags.NONE, -1, None)
            deadline = time.time() + 120
            while "code" not in box and time.time() < deadline and not self._stop.is_set():
                ctx.iteration(False)
                time.sleep(0.02)
            bus.signal_unsubscribe(sub)
            if box.get("code") != 0:
                raise RuntimeError(f"screen capture permission was not granted ({method})")
            return box["results"]

        V = GLib.Variant
        res = request("CreateSession", lambda t: V("(a{sv})", ({
            "handle_token": V("s", t), "session_handle_token": V("s", t + "s")},)))
        session = res["session_handle"]

        opts = {"types": V("u", 1), "multiple": V("b", False), "cursor_mode": V("u", 1),
                "persist_mode": V("u", 2)}
        tok = self._load_token()
        if tok:
            opts["restore_token"] = V("s", tok)
        try:
            request("SelectSources", lambda t: V("(oa{sv})", (session, {**opts, "handle_token": V("s", t)})))
            res = request("Start", lambda t: V("(osa{sv})", (session, "", {"handle_token": V("s", t)})))
            if res.get("restore_token"):
                self._save_token(res["restore_token"])
            streams = res.get("streams") or []
            if not streams:
                raise RuntimeError("no screen was shared")
            node = streams[0][0]
            out = bus.call_with_unix_fd_list_sync(dest, path, iface, "OpenPipeWireRemote",
                                                  V("(oa{sv})", (session, {})), GLib.VariantType("(h)"),
                                                  Gio.DBusCallFlags.NONE, -1, None, None)
            result, fds = out
            fd = fds.get(result.unpack()[0])
        except Exception:
            self._close_session(bus, session, Gio)
            raise
        return bus, session, fd, node

    def _capture(self, Gst, GLib, ctx, fd, node):
        cw, ch = GRID_W * _SCALE, GRID_H * _SCALE
        # Let PipeWire pick its own format and rate (GNOME rejects forced ones with
        # "set output format: -22"); convert and shrink afterwards, throttle in Python.
        desc = (f"pipewiresrc fd={fd} path={node} do-timestamp=true keepalive-time=1000 ! "
                f"video/x-raw ! videoconvert ! videoscale method=bilinear ! "
                f"video/x-raw,format=RGB,width={cw},height={ch},pixel-aspect-ratio=1/1 ! "
                f"appsink name=sink emit-signals=true max-buffers=1 drop=true sync=false")
        pipe = Gst.parse_launch(desc)
        sink = pipe.get_by_name("sink")

        last = [0.0]

        def on_sample(s):
            sample = s.emit("pull-sample")
            if sample is None:
                return Gst.FlowReturn.OK
            now = time.monotonic()
            if now - last[0] < 1 / 15:
                return Gst.FlowReturn.OK
            last[0] = now
            buf = sample.get_buffer()
            if buf is None:
                return Gst.FlowReturn.OK
            data = buf.extract_dup(0, buf.get_size())
            if len(data) < cw * ch * 3:
                return Gst.FlowReturn.OK
            stride = len(data) // ch
            self.image = (GRID_W, GRID_H, _downsample(data, stride, cw, ch))
            return Gst.FlowReturn.OK

        sink.connect("new-sample", on_sample)
        self._pipeline = pipe
        try:
            ret = pipe.set_state(Gst.State.PLAYING)
            bus = pipe.get_bus()
            if ret == Gst.StateChangeReturn.FAILURE:
                msg = bus.timed_pop_filtered(0, Gst.MessageType.ERROR)
                self.error = msg.parse_error()[0].message if msg else "could not start screen capture pipeline"
                return
            while not self._stop.is_set():
                msg = bus.timed_pop_filtered(200 * Gst.MSECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS)
                if msg:
                    if msg.type == Gst.MessageType.ERROR:
                        self.error = msg.parse_error()[0].message
                    break
        finally:
            pipe.set_state(Gst.State.NULL)
            self._pipeline = None
            self.image = None

    def _load_token(self):
        try:
            with open(self.token_path) as f:
                return f.read().strip() or None
        except OSError:
            return None

    def _save_token(self, tok):
        os.makedirs(os.path.dirname(self.token_path), exist_ok=True)
        with open(self.token_path, "w") as f:
            f.write(tok)


def _downsample(data, stride, cw, ch):
    out = bytearray(GRID_W * GRID_H * 3)
    n = _SCALE * _SCALE
    for gy in range(GRID_H):
        for gx in range(GRID_W):
            r = g = b = 0
            for yy in range(gy * _SCALE, gy * _SCALE + _SCALE):
                row = yy * stride
                for xx in range(gx * _SCALE, gx * _SCALE + _SCALE):
                    i = row + xx * 3
                    r += data[i]
                    g += data[i + 1]
                    b += data[i + 2]
            o = (gy * GRID_W + gx) * 3
            out[o], out[o + 1], out[o + 2] = r // n, g // n, b // n
    return bytes(out)
