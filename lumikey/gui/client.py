"""Talks to the lumikey service without ever blocking the GTK main loop."""

import json
import os
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from gi.repository import GLib

from ..config import CONFIG_DIR

# Never route local 127.0.0.1 daemon calls through system HTTP proxies.
_HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class ServiceDown(Exception):
    pass


class Client:
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="lumikey-api")

    def _creds(self):
        try:
            with open(os.path.join(CONFIG_DIR, "token")) as f:
                token = f.read().strip()
            with open(os.path.join(CONFIG_DIR, "port")) as f:
                port = int(f.read().strip())
            return token, port
        except (OSError, ValueError):
            raise ServiceDown("service not running")

    def call_sync(self, method, path, body=None, timeout=4):
        token, port = self._creds()
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}", method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={"X-Lumikey-Token": token, "Content-Type": "application/json"})
        try:
            with _HTTP.open(req, timeout=timeout) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read()).get("error") or str(e)
            except Exception:
                msg = str(e)
            raise ValueError(msg)
        except (urllib.error.URLError, OSError) as e:
            raise ServiceDown(str(e))

    def call(self, method, path, body=None, done=None, fail=None):
        """Run a request in the background; callbacks run on the GTK main loop."""
        def work():
            try:
                res = self.call_sync(method, path, body)
            except Exception as e:  # noqa: BLE001 - reported to the UI
                if fail:
                    GLib.idle_add(_once(fail), e)
                return
            if done:
                GLib.idle_add(_once(done), res)
        self.pool.submit(work)


def _once(fn):
    def run(arg):
        fn(arg)
        return False
    return run
