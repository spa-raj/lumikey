import threading
import time
import unittest

from lumikey.config import _migrate
from lumikey.gestures import LABELS, TRIGGERS, GestureDetector, Modifiers


class Detector(unittest.TestCase):
    def make(self, wanted=None):
        self.events = []
        self.ev = threading.Event()

        def fire(t, pressed):
            self.events.append((t, pressed))
            self.ev.set()
        return GestureDetector(fire, wanted or (lambda t: True), hold_s=0.12, double_s=0.1)

    def tap(self, d, mod=""):
        d.key(True, mod)
        time.sleep(0.02)
        d.key(False, mod)

    def test_single_press_waits_for_double_window(self):
        d = self.make()
        self.tap(d)
        time.sleep(0.05)
        self.assertEqual(self.events, [])
        time.sleep(0.15)
        self.assertEqual(self.events, [("press", True)])

    def test_double(self):
        d = self.make()
        self.tap(d)
        time.sleep(0.03)
        self.tap(d)
        time.sleep(0.2)
        self.assertEqual(self.events, [("double", True)])

    def test_hold_and_release(self):
        d = self.make()
        d.key(True)
        time.sleep(0.2)
        d.key(False)
        time.sleep(0.05)
        self.assertEqual(self.events, [("hold", True), ("hold", False)])

    def test_press_is_instant_without_double_or_hold(self):
        d = self.make(wanted=lambda t: t == "shift+press")
        d.key(True, "shift")
        time.sleep(0.03)
        self.assertEqual(self.events, [("shift+press", True)])
        d.key(False, "shift")

    def test_modifiers(self):
        m = Modifiers()
        self.assertEqual(m.prefix(), "")
        m.key(97, 1)
        m.key(56, 1)
        self.assertEqual(m.prefix(), "ctrl")
        m.key(97, 0)
        self.assertEqual(m.prefix(), "alt")

    def test_labels(self):
        self.assertEqual(len(TRIGGERS), 12)
        self.assertEqual(LABELS["double"], "Double press")
        self.assertEqual(LABELS["ctrl+hold"], "Ctrl + press and hold")


class Migration(unittest.TestCase):
    def test_old_pkey_macros_move_to_gestures(self):
        data = {"pkey_codes": {"p1": {"code": 194, "node_name": "HP OMEN Sequencer Keypad"}},
                "profiles": {"A": {"macros": {"p1": {"actions": [1]}, "omen": {"actions": [2]}}}}}
        _migrate(data)
        self.assertEqual(data["profiles"]["A"]["macros"], {"press": {"actions": [1]}, "alt+press": {"actions": [2]}})
        self.assertEqual(data["macro_key"], {"code": 194, "node_name": None})
        self.assertNotIn("pkey_codes", data)


if __name__ == "__main__":
    unittest.main()
