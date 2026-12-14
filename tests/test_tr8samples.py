"""Unit tests. `TR8_STOCK=/path/to/TR8_UPD.BIN python3 -m unittest discover tests` also runs the build tests
(they need Roland's v1.61 file, clang, numpy and unicorn)."""
import os
import random
import shutil
import struct
import sys
import tempfile
import unittest
import wave

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from tr8 import audio, build, chip1, chip2, container, lzss, thumb, voices   # noqa: E402

STOCK = os.environ.get('TR8_STOCK')


def write_wav(path, n=2000, sr=22050, ch=1):
    with wave.open(path, 'wb') as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(sr)
        x = (np.sin(np.arange(n * ch) * 0.05) * 20000).astype('<i2')
        w.writeframes(x.tobytes())


class Lzss(unittest.TestCase):
    def test_roundtrip(self):
        rnd = random.Random(1)
        data = bytes(rnd.choice(b'abcd\0\0\0') for _ in range(20000)) + os.urandom(500)
        comp = lzss.compress(data)
        self.assertEqual(lzss.decompress(comp, len(data))[0], data)


class Thumb(unittest.TestCase):
    def test_bl_roundtrip(self):
        for src, dst in ((0x60006E7A, 0x60110000), (0x60110000, 0x60006E7A), (0x6001ECB2, 0x60022918)):
            h1, h2 = struct.unpack('<HH', thumb.enc_bl(src, dst))
            s = (h1 >> 10) & 1
            i1 = (~((h2 >> 13) & 1 ^ s)) & 1
            i2 = (~((h2 >> 11) & 1 ^ s)) & 1
            off = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
            if s:
                off -= 1 << 25
            self.assertEqual(src + 4 + off, dst)

    def test_movw(self):
        self.assertEqual(thumb.enc_movw(7, 0x1036).hex(), '41f23607')


class Audio(unittest.TestCase):
    def test_clip_format(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, 'a.wav')
            write_wav(p, 3000, 22050, 2)
            c = audio.clip(p, 0x4000, log=lambda *_: None)
        w = np.frombuffer(c, '<u2')
        self.assertEqual(len(w), 0x4000)
        self.assertFalse((w & 0xFF).any())
        self.assertEqual(w[-1], 0)
        self.assertGreater(np.abs(w.astype('<i2') >> 8).max(), 100)


class Scan(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d)

    def put(self, voice, *names):
        os.makedirs(os.path.join(self.d, voice), exist_ok=True)
        for n in names:
            write_wav(os.path.join(self.d, voice, n))

    def test_add_and_replace(self):
        self.put('LT', '2_a.wav', '10_b.wav', '11 c.wav')
        vs = voices.scan(self.d)['LT']
        self.assertEqual([p for p, _ in vs.reps], [2])
        self.assertEqual([p for p, _ in vs.adds], [10, 11])
        self.assertEqual((vs.first, vs.n, vs.rep_idx), (9, 2, [1]))
        self.assertEqual(len(vs.clips), 3)

    def test_gap_in_new_pads_is_an_error(self):
        self.put('RS', '10_a.wav', '12_b.wav')
        with self.assertRaises(SystemExit):
            voices.scan(self.d)

    def test_duplicate_pad(self):
        self.put('BD', '10_a.wav', '10_b.wav')
        with self.assertRaises(SystemExit):
            voices.scan(self.d)

    def test_too_many(self):
        self.put('SD', '10_a.wav', '11_b.wav', '12_c.wav')
        with self.assertRaises(SystemExit):
            voices.scan(self.d)

    def test_ch_oh_share(self):
        self.put('CH', '10_a.wav', '11_b.wav')
        cfg = voices.scan(self.d)
        self.assertEqual(cfg['OH'].clips, cfg['CH'].clips)
        shutil.rmtree(os.path.join(self.d, 'CH'))
        self.put('OH', '10_x.wav')
        cfg = voices.scan(self.d)
        self.assertEqual(cfg['CH'].n, 1)
        self.assertEqual(cfg['OH'].n, 1)


class Model(unittest.TestCase):
    """The pure-Python model of the selectors (the emulator test in the build checks the real code against it)."""

    def test_chip1_model(self):
        vs = voices.VoiceSamples('BD')
        vs.adds = [(10, 'a'), (11, 'b')]
        vs.reps = [(2, 'c')]
        v = dict(chip1.BD, clips=[1, 2, 3])
        self.assertEqual(chip1.model(v, vs, 0), (0, v['stock']))
        self.assertEqual(chip1.model(v, vs, 1), (3, 3))          # replaced pad 2
        self.assertEqual(chip1.model(v, vs, 7), (7, v['stock']))
        self.assertEqual(chip1.model(v, vs, 8), (0, v['stock']))  # gap: pad 9 -> stock tone 1
        self.assertEqual(chip1.model(v, vs, 9), (3, 1))
        self.assertEqual(chip1.model(v, vs, 10), (3, 2))
        self.assertEqual(chip1.model(v, vs, 11), (11, None))


@unittest.skipUnless(STOCK and os.path.exists(STOCK), 'set TR8_STOCK to the official v1.61 TR8_UPD.BIN')
class Build(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock = open(STOCK, 'rb').read()

    def test_stock_is_recognised(self):
        container.check_stock(self.stock)
        self.assertEqual(container.unpack_apps(self.stock)[0].__len__(), container.STOCK_APP_SIZES[0])

    def test_wrong_file_refused(self):
        with self.assertRaises(SystemExit):
            container.check_stock(self.stock[:-1] + bytes([self.stock[-1] ^ 0xFF]))

    def test_build_sample_set(self):
        out = build.build_firmware(self.stock, os.path.join(HERE, 'SAMPLES'), log=lambda *_: None)
        self.assertTrue(container.verify(out))
        self.assertEqual(len(out), len(self.stock))
        self.assertEqual(out[:0x30000], self.stock[:0x30000])              # boot loader and updater untouched
        self.assertEqual(container.trailer(out), container.trailer(self.stock))

    def test_saved_tone_checks(self):
        """Voices without samples are range checked too; the self-test runs the hook on every tone number 0..15."""
        with tempfile.TemporaryDirectory() as t:
            os.makedirs(os.path.join(t, 'LT'))
            write_wav(os.path.join(t, 'LT', '10_a.wav'))
            some = build.build_firmware(self.stock, t, log=lambda *_: None)
        a0, b0 = container.unpack_apps(self.stock)
        for out in (some, build.build_rescue(self.stock, log=lambda *_: None)):
            self.assertTrue(container.verify(out))
            a, b = container.unpack_apps(out)
            for va, old, new in chip1.HC_CHECKS:
                self.assertEqual(a[va - chip1.B:va - chip1.B + 2].hex(), new)
            o = chip2.RC_CHECK - chip2.B
            self.assertEqual(b[o:o + 2].hex(), '082c')
            o = chip2.SITE - chip2.B
            self.assertEqual(b[o:o + 4], thumb.enc_bl(chip2.SITE, chip2.HOOK))
        self.assertEqual(len(a), len(a0))                # rescue: chip 1 changes only in the two HC checks
        self.assertEqual(sum(x != y for x, y in zip(a, a0)), 2)

    def test_stock_tables_end_where_the_checks_say(self):
        """Why the checks exist: the first word after the stock HC and RC entries is null."""
        a, b = container.unpack_apps(self.stock)
        word = lambda img, va: struct.unpack_from('<I', img, va - 0x60000000)[0]
        for img, table, n in ((a, 0x6008FD2C, 7), (b, 0x60039EE0, 8), (b, 0x60039F04, 8)):
            self.assertTrue(all(word(img, table + 4 * k) for k in range(n)))
            self.assertEqual(word(img, table + 4 * n), 0)

    def test_hc_kit_load_is_wrapped(self):
        with tempfile.TemporaryDirectory() as t:
            os.makedirs(os.path.join(t, 'HC'))
            write_wav(os.path.join(t, 'HC', '10_a.wav'))
            a, _ = container.unpack_apps(build.build_firmware(self.stock, t, log=lambda *_: None))
        o = 0x6002297C - chip1.B
        self.assertEqual(a[o:o + 4], thumb.enc_bl(0x6002297C, chip1.CODE_GET))

    def test_replace_everywhere(self):
        with tempfile.TemporaryDirectory() as t:
            for v in voices.VOICES:
                if v == 'OH':
                    continue
                os.makedirs(os.path.join(t, v))
                write_wav(os.path.join(t, v, '2_r.wav'))
                write_wav(os.path.join(t, v, '12_n.wav'))
            out = build.build_firmware(self.stock, t, log=lambda *_: None)      # runs the emulator self-tests
        self.assertTrue(container.verify(out))


if __name__ == '__main__':
    unittest.main()
