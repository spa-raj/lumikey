import unittest

from lumikey import effects as E
from lumikey import layout
from lumikey.config import GROUPS, default_profiles, expand
from lumikey.devices.sequencer import KEYS


class Ctx:
    def audio_bands(self):
        return [0.1 * i for i in range(12)]

    def screen_image(self):
        return (24, 8, bytes(range(256)) * 2 + bytes(24 * 8 * 3 - 512))


class AllEffects(unittest.TestCase):
    def test_every_key_has_a_position(self):
        self.assertFalse([k for k in KEYS if k not in layout.GEOMETRY])

    def test_groups_are_real_keys(self):
        for g, ks in GROUPS.items():
            self.assertFalse([k for k in ks if k not in KEYS], g)

    def test_every_effect_renders(self):
        keys = expand(["all"])
        for name, cls in E.REGISTRY.items():
            fx = E.create(name, keys, {})
            for t in (0.0, 0.3, 1.7, 5.0):
                if fx.reactive and t == 0.3:
                    fx.on_key("f", t)
                    fx.on_key("space", t)
                out = fx.render(t, Ctx())
                for k, c in out.items():
                    self.assertIn(k, keys, name)
                    self.assertEqual(len(c), 3, name)
                    self.assertTrue(all(-1 <= v <= 256 for v in c), (name, c))

    def test_reactive_lights_pressed_key(self):
        fx = E.create("reactive", expand(["all"]), {"color": "#00ff00"})
        fx.on_key("g", 1.0)
        out = fx.render(1.01, None)
        self.assertGreater(out["g"][1], 200)
        self.assertNotIn("h", out)

    def test_wave_moves(self):
        fx = E.create("wave", expand(["letters"]), {"theme": "rainbow"})
        self.assertNotEqual(fx.render(0, None)["a"], fx.render(0.5, None)["a"])

    def test_default_profiles_valid(self):
        from lumikey.daemon import validate_profile
        for p in default_profiles().values():
            validate_profile(p)


if __name__ == "__main__":
    unittest.main()
