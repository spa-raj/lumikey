"""Packet tests, checked against the byte layouts of the two reference projects."""
import unittest

from lumikey.devices import sequencer as S

# LED mask from slysherz/lights-for-omen-sequencer (non-zero bytes = slot has an LED)
REF_BODY = (
    "ffffffffffffffffffffffffffff00ffffffffff00ffff00ffffffffff00ffffffffffffffffffffffffffffff0000ffffffffffff00ffff00ffff00"
    "ffff0000ffffffffffffffff00ffff00ffff0000ffffffffff00ffffffffff00ffff0000ffffffffff00ffffff00ff00ffff0000ffffffffffffffff"
    "ffffff00ffff0000ffffffffffffffffffff0000ffff0000000000000000000000000000000000000000000000000000000000000000000000000000"
)
REF_SLOTS = {i // 2 for i in range(0, len(REF_BODY), 2) if REF_BODY[i:i + 2] != "00"}


def reference_colour_packets(color_of_slot):
    """The colour packets as slysherz's build_table() makes them."""
    out = []
    for ofs, report in ((16, 5), (8, 6), (0, 7)):
        for n, (start, length) in enumerate(S.CHUNKS):
            p = bytes([report, n, length, 0])
            for i in range(60):
                s = start + i
                if i < length and s in REF_SLOTS:
                    p += bytes([(color_of_slot(s) >> ofs) & 0xFF])
                else:
                    p += b"\0"
            out.append(p)
    return out


class Frames(unittest.TestCase):
    def test_slot_map_matches_led_mask(self):
        self.assertEqual(set(S.SLOT_TO_KEY), REF_SLOTS)
        self.assertEqual(len(set(S.SLOT_TO_KEY.values())), len(S.SLOT_TO_KEY))

    def test_colour_packets_match_reference(self):
        col = lambda s: (s * 0x010203 + 0x405060) & 0xFFFFFF
        colors = {s: ((col(s) >> 16) & 255, (col(s) >> 8) & 255, col(s) & 255) for s in REF_SLOTS}
        ours = S.frame_packets(colors, header=False)
        self.assertEqual([bytes(p) for p in ours], reference_colour_packets(col))

    def test_full_upload_sequence(self):
        pk = S.frame_packets({"esc": (1, 2, 3)})
        self.assertEqual(len(pk), 13)
        self.assertTrue(all(len(p) == 64 for p in pk))
        self.assertEqual(bytes(pk[0][:5]), bytes([0x09, 0, 1, 0, 0xFF]))
        self.assertEqual(bytes(pk[1][:6]), bytes([0x04, 0, 2, 0, 0xFC, 0xEA]))
        self.assertEqual(bytes(pk[2][:22]), bytes([4, 1, 0x12, 0] + [0xFF] * 18))
        self.assertEqual(pk[3][4], 1)   # red, slot 0 = esc
        self.assertEqual(pk[6][4], 2)   # green
        self.assertEqual(pk[9][4], 3)   # blue
        self.assertEqual(pk[-1], pk[2])

    def test_every_packet_starts_nonzero(self):
        # hidraw strips a leading 0x00 report id, so this must never happen
        for p in S.frame_packets({}) + S.effect_packets("wave"):
            self.assertNotEqual(p[0], 0)


class MacroKeys(unittest.TestCase):
    def test_packets(self):
        self.assertEqual(bytes(S.query_packet(4)[:5]), bytes([0x80, 4, 0, 0, 0]))
        self.assertEqual(bytes(S.clear_key_event_packet()[:5]), bytes([0x01, 4, 1, 0, 0xFF]))
        self.assertEqual(S.MACRO_KEY_CODES, {16: "p1", 17: "p2", 18: "p3", 19: "p4", 20: "p5", 32: "omen"})

    def test_reply_skips_other_answers(self):
        import os
        r, w = os.pipe()
        os.set_blocking(r, False)
        ack = bytes([0x05, 0x01, 0x02, 0, 0xEC, 0xAC]) + bytes(58)     # answer to a colour packet
        key = bytes([0x80, 0x04, 0x01, 0, 17]) + bytes(59)
        os.write(w, ack + key)
        self.assertEqual(S._reply(r, 0x80, 0x04, 0.2)[4], 17)
        self.assertIsNone(S._reply(r, 0x80, 0x04, 0.05))


class Effects(unittest.TestCase):
    def test_wave_matches_reference(self):
        # simrat39 Wave: theme galaxy, speed fast, direction up
        mode, p = S.effect_packets("wave", theme="galaxy", speed="fast", direction="up")
        self.assertEqual(bytes(mode[:5]), bytes([9, 0, 1, 0, 0xFF]))
        expect = bytearray(64)
        expect[0], expect[1], expect[2], expect[5], expect[6] = 3, 6, 0x16, 5, 4
        expect[22], expect[24] = 2, 4
        self.assertEqual(p, expect)

    def test_custom_colours(self):
        _, p = S.effect_packets("breathing", theme="custom", colors=["#ff0000", "00ff00", "blue"])
        self.assertEqual(p[1], 3)
        self.assertEqual(p[5], 1)
        self.assertEqual(p[6], 2)
        self.assertEqual(bytes(p[10:19]), bytes([255, 0, 0, 0, 255, 0, 0, 0, 255]))

    def test_ripple_size(self):
        _, p = S.effect_packets("ripple", size="big", speed="slow")
        self.assertEqual((p[1], p[22], p[23]), (5, 0, 2))

    def test_ids(self):
        self.assertEqual(S.EFFECTS, {"color_cycle": 1, "starlight": 2, "breathing": 3, "ghosting": 4,
                                     "ripple": 5, "wave": 6, "line_streak": 7, "raindrop": 8})

    def test_validation(self):
        with self.assertRaises(ValueError):
            S.effect_packets("breathing", theme="galaxy")
        with self.assertRaises(ValueError):
            S.effect_packets("wave", theme="custom", colors=["red"])
        with self.assertRaises(ValueError):
            S.effect_packets("disco")


if __name__ == "__main__":
    unittest.main()
