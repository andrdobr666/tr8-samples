"""Mistakes that users make with their files: the tool must use the sound correctly or say what is wrong."""
import contextlib
import io
import os
import struct
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tr8 import audio, voices   # noqa: E402

SINE = np.sin(np.arange(4000) * 0.05) * 0.6


def wav(x, tag=1, sw=2, sr=44100, extensible=False, before=b''):
    if tag == 3:
        data = x.astype('<f%d' % sw).tobytes()
    else:
        v = np.round(x * (2 ** (8 * sw - 1) - 1)).astype('<i8')
        data = (v + 128).astype('u1').tobytes() if sw == 1 else v.view('u1').reshape(-1, 8)[:, :sw].tobytes()
    fmt = struct.pack('<HHIIHH', 0xFFFE if extensible else tag, 1, sr, sr * sw, sw, sw * 8)
    if extensible:
        fmt += struct.pack('<HHIH', 22, sw * 8, 4, tag) + bytes.fromhex('000000001000800000aa00389b71')
    body = b'WAVE' + before + b'fmt ' + struct.pack('<I', len(fmt)) + fmt + b'data' + struct.pack('<I', len(data)) + data
    return b'RIFF' + struct.pack('<I', len(body)) + body


class Files(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = t.name

    def put(self, name, data=b''):
        path = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(data)
        return path

    def clip(self, data, n=8000):
        lines = []
        raw = audio.clip(self.put('x.wav', data), n, lines.append)
        return np.frombuffer(raw, '<i2') / 32768, '\n'.join(lines)

    def error(self, text, call, *args):
        with self.assertRaises(SystemExit) as e:
            call(*args)
        self.assertIn(text, str(e.exception))

    def scan(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cfg = voices.scan(self.dir)
        return cfg, out.getvalue()

    def test_every_format_gives_the_same_sound(self):
        for tag, sw in ((1, 1), (1, 2), (1, 3), (1, 4), (3, 4), (3, 8)):
            for ext in (False, True):
                with self.subTest(tag=tag, sw=sw, extensible=ext):
                    got, _ = self.clip(wav(SINE, tag, sw, extensible=ext, before=b'LIST\x03\0\0\0abc\0'))
                    self.assertLess(np.abs(got[:4000] - SINE / 0.6 * 0.98).max(), 0.02)

    def test_bad_files(self):
        good = wav(SINE)
        self.error('not a WAV file', self.clip, b'FORM....AIFF')
        self.error('not a WAV file', self.clip, b'')
        self.error('damaged', self.clip, good[:30])
        self.error('compressed', self.clip, good[:20] + b'\x55\0' + good[22:])
        self.error('not numbers', self.clip, wav(np.full(100, np.nan), 3, 4))
        self.error('no sound', self.clip, wav(np.zeros(0)))
        self.error('no sound', self.clip, wav(np.zeros(500)))

    def test_silence_at_the_start(self):
        late = np.concatenate([np.zeros(6000), SINE])
        self.error('Remove the silence', self.clip, wav(late), 5000)
        self.assertIn('136 ms of silence', self.clip(wav(late), 12000)[1])
        self.assertNotIn('silence', self.clip(wav(SINE))[1])

    def test_folder_names(self):
        self.put('bd/10_a.wav')
        self.put('KICK/10_a.wav')
        self.put('11_loose.wav')
        self.put('BD.txt')
        cfg, out = self.scan()
        self.assertEqual(list(cfg), ['BD'])
        self.assertIn('folder KICK ignored', out)
        self.assertIn('11_loose.wav ignored', out)
        self.assertNotIn('BD.txt', out)

    def test_other_audio_and_hidden_files(self):
        self.put('BD/10_a.wav')
        self.put('BD/11_b.aif')
        self.put('BD/._10_a.wav')
        cfg, out = self.scan()
        self.assertEqual(cfg['BD'].n, 1)
        self.assertIn('BD/11_b.aif ignored', out)
        self.assertNotIn('._10', out)

    def test_both_hats(self):
        self.put('CH/10_c.wav')
        self.put('OH/10_o.wav')
        cfg, out = self.scan()
        self.assertTrue(cfg['OH'].clips[0].endswith('10_c.wav'))
        self.assertIn('OH folder is ignored', out)

    def test_gap_names_the_missing_pad(self):
        self.put('RS/6_a.wav')
        self.put('RS/8_b.wav')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.error('must be consecutive', voices.scan, self.dir)
        self.assertIn('pad 7 is missing', out.getvalue())


if __name__ == '__main__':
    unittest.main()
