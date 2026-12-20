"""Run the real service against a simulated keyboard (for UI work without hardware).

    XDG_CONFIG_HOME=/tmp/lk python3 tools/dev_daemon.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from unittest import mock  # noqa: E402

from lumikey import daemon, devices  # noqa: E402


class FakeKeyboard:
    name = "HP OMEN Sequencer (simulated)"
    path = "/dev/hidraw-sim"

    def set_colors(self, c):
        pass

    stream_frame = set_colors

    def set_effect(self, effect, **kw):
        pass

    def read_macro_key(self):
        return None

    def close(self):
        pass


with mock.patch.object(devices, "open_first", return_value=FakeKeyboard()), \
        mock.patch.object(devices, "any_present", return_value=True):
    daemon.main(sys.argv[1:])
