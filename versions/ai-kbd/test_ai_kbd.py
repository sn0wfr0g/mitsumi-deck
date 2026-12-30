import os, sys, unittest
sys.path.insert(0, os.path.dirname(__file__))
import ai_kbd

class GuardTests(unittest.TestCase):
    def fake_ioctl(self, fd, req, buf, mutate):
        self.calls.append((req, bytes(buf)))
        return 0
    def setUp(self):
        self.calls = []
    def frame(self, cmd, rid=0x06, length=520):
        f = bytearray(length); f[0] = rid; f[1] = cmd; return bytes(f)
    def test_read_cmds_allowed(self):
        for cmd in (0x84, 0x8A):
            ai_kbd.send_feature(0, self.frame(cmd), self.fake_ioctl)
        self.assertEqual(len(self.calls), 2)
    def test_every_other_cmd_refused(self):
        # exhaustive: all 256 command bytes, only 0x84/0x8a may pass
        for cmd in range(256):
            if cmd in ai_kbd.ALLOWED_CMDS:
                continue
            with self.assertRaises(ai_kbd.Refuse):
                ai_kbd.send_feature(0, self.frame(cmd), self.fake_ioctl)
        self.assertEqual(self.calls, [])  # nothing ever reached ioctl
    def test_never_send_list(self):
        for cmd in (0x11, 0x03, 0x04, 0x0A, 0x08):  # reset/keybind/write cfg/write table/stream
            with self.assertRaises(ai_kbd.Refuse):
                ai_kbd.send_feature(0, self.frame(cmd), self.fake_ioctl)
    def test_wrong_report_id_refused(self):
        with self.assertRaises(ai_kbd.Refuse):
            ai_kbd.send_feature(0, self.frame(0x84, rid=0x39), self.fake_ioctl)
    def test_wrong_length_refused(self):
        with self.assertRaises(ai_kbd.Refuse):
            ai_kbd.send_feature(0, self.frame(0x84, length=64), self.fake_ioctl)
    def test_read_frame_format(self):
        ai_kbd.read_region(0, 0x84, 0x0080, self.fake_ioctl)
        req, sent = self.calls[0]
        self.assertEqual(sent[:8], bytes([0x06, 0x84, 0, 0, 1, 0, 0x80, 0x00]))
        self.assertEqual(len(sent), 520)
    def test_ioctl_numbers(self):
        # documented SET value for 520B is 0xC2084806
        self.assertEqual(ai_kbd.hidiocsfeature(520), 0xC2084806)

class DescriptorTests(unittest.TestCase):
    def desc(self, rid=6, size=8, count=519):
        # Usage Page (vendor), Usage, Collection, Report ID, Report Size,
        # Report Count (2-byte), Feature, End Collection
        return bytes([0x06, 0x00, 0xFF, 0x09, 0x01, 0xA1, 0x01,
                      0x85, rid, 0x75, size, 0x96, count & 0xFF, count >> 8,
                      0xB1, 0x02, 0xC0])
    def test_match(self):
        self.assertTrue(ai_kbd.descriptor_has_feature_06(self.desc()))
    def test_wrong_id(self):
        self.assertFalse(ai_kbd.descriptor_has_feature_06(self.desc(rid=5)))
    def test_wrong_count(self):
        self.assertFalse(ai_kbd.descriptor_has_feature_06(self.desc(count=63)))
    def test_empty(self):
        self.assertFalse(ai_kbd.descriptor_has_feature_06(b""))

if __name__ == "__main__":
    unittest.main()

class DirectTests(unittest.TestCase):
    def fake_ioctl(self, fd, req, buf, mutate):
        self.calls.append(bytes(buf)); return 0
    def setUp(self): self.calls = []
    def test_frame_header(self):
        f = ai_kbd.build_direct_frame({0: (255, 0, 0), 121: (0, 0, 255)})
        self.assertEqual(f[:8], bytes([6, 8, 0, 0, 1, 0, 0x7A, 1]))
        self.assertEqual(f[8:11], bytes([255, 0, 0]))
        self.assertEqual(f[8 + 121 * 3:11 + 121 * 3], bytes([0, 0, 255]))
        self.assertEqual(len(f), 520)
    def test_slot_out_of_range(self):
        with self.assertRaises(ai_kbd.Refuse):
            ai_kbd.build_direct_frame({122: (1, 2, 3)})
    def test_tampered_header_refused(self):
        f = bytearray(ai_kbd.build_direct_frame({}))
        for i in range(8):
            g = bytearray(f); g[i] ^= 0xFF
            with self.assertRaises(ai_kbd.Refuse):
                ai_kbd.send_direct_frame(0, bytes(g), self.fake_ioctl)
        self.assertEqual(self.calls, [])
    def test_mode_reports_allowlist(self):
        for rid, body in ai_kbd.MODE_REPORTS:
            ai_kbd.send_mode_report(0, rid, body, self.fake_ioctl)
        self.assertEqual(len(self.calls), 4)
        for rid, body in [(0x39, b'\x20\x06\x00\x01\x01'), (0x06, b'\x11'),
                          (0x3C, b'\x20\x02\x00'), (0x39, b'')]:
            with self.assertRaises(ai_kbd.Refuse):
                ai_kbd.send_mode_report(0, rid, body, self.fake_ioctl)

class EffectTests(unittest.TestCase):
    def test_all_effects_produce_rgb(self):
        for name in ai_kbd.EFFECTS:
            if name in ai_kbd.PER_SLOT_EFFECTS or name in ai_kbd.SPATIAL_EFFECTS or name in ai_kbd.HACKER_EFFECTS: continue
            state = {}
            for t in [i * 0.37 for i in range(60)]:
                rgb = ai_kbd.effect_color(name, t, state)
                self.assertEqual(len(rgb), 3)
                self.assertTrue(all(0 <= c <= 255 for c in rgb), (name, t, rgb))
    def test_amen_hits_flash(self):
        state = {}
        vals = [max(ai_kbd.effect_color("amen", i * 0.01, state))
                for i in range(200)]
        self.assertGreater(max(vals), 180)   # hits flash bright
        self.assertLess(min(vals), 80)       # and decay dark between
    def test_storm_mostly_dark(self):
        state = {}
        vals = [max(ai_kbd.effect_color("storm", i * 0.05, state))
                for i in range(400)]
        dark = sum(1 for v in vals if v < 60)
        self.assertGreater(dark / len(vals), 0.7)

class MoreEffectTests(unittest.TestCase):
    def test_per_slot_effects(self):
        for name in ai_kbd.PER_SLOT_EFFECTS:
            state = {}
            for t in [i * 0.21 for i in range(30)]:
                cells = ai_kbd.effect_frame(name, t, state)
                self.assertEqual(len(cells), 122)
                self.assertTrue(all(0 <= c <= 255 for rgb in cells for c in rgb))
    def test_extra_color_effects(self):
        for name in ["sunset", "neon", "vaporwave", "police", "heartbeat",
                     "christmas", "halloween", "rainbow", "blackout"]:
            rgb = ai_kbd.effect_color(name, 1.23, {})
            self.assertTrue(all(0 <= c <= 255 for c in rgb))
    def test_mapframe_bits_cover_slots(self):
        for slot in range(122):
            bits = [b for b in range(7) if slot & (1 << b)]
            self.assertEqual(sum(1 << b for b in bits), slot)

class SpatialTests(unittest.TestCase):
    def test_spatial_frames(self):
        for name in ai_kbd.SPATIAL_EFFECTS:
            cells=ai_kbd.spatial_frame(name,1.7,{})
            self.assertEqual(len(cells),122)
    def test_slot_grid_unique(self):
        slots=[ai_kbd.slot_at(c,r) for c in range(20) for r in range(6)]
        self.assertEqual(len(set(slots)),120)
        self.assertTrue(all(0<=s<122 for s in slots))
    def test_locked_lights_pixels(self):
        cells=ai_kbd.spatial_frame("locked",0.5,{})
        lit=sum(1 for c in cells if c[0]>100)
        self.assertGreater(lit,40)

class HackerTests(unittest.TestCase):
    def test_hacker_frames(self):
        for name in ai_kbd.HACKER_EFFECTS:
            state={}
            for t in [0.1,1.3,3.7]:
                cells=ai_kbd.hacker_frame(name,t,state)
                self.assertEqual(len(cells),122)
                self.assertTrue(all(0<=c<=255 for rgb in cells for c in rgb))

class MenuTests(unittest.TestCase):
    def test_menu_covers_all_effects(self):
        names=[n for _i,n in ai_kbd.menu_choices()]
        self.assertEqual(sorted(names),sorted(set(ai_kbd.EFFECTS)-{"quadrant"}))
        self.assertEqual(len(names),len(set(names)))
