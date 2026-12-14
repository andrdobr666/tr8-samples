"""WAV file -> the TR-8's in-image PCM format.

Device format: mono, 44.1 kHz, one 8-bit signed sample per 16-bit little-endian word (value in the high byte,
low byte 0).  The last word is 0 because the player holds the last word after the end of a wave.
Stereo files are mixed to mono, other sample rates are resampled, long files are cut (with a short fade-out),
short files are padded with silence, and the peak is normalised to 98 %.
"""
import struct

import numpy as np

RATE = 44100


def read_wav(path):
    """Return (format tag, channels, bytes per sample, sample rate, data) of a WAV file: 1 = integer, 3 = float.

    Python's own `wave` module is not used: depending on its version it refuses float files, or reads them without
    saying that they are float."""
    with open(path, 'rb') as f:
        d = f.read()
    if d[:4] != b'RIFF' or d[8:12] != b'WAVE':
        raise SystemExit('%s: not a WAV file (a renamed file of another type?). Export it as WAV.' % path)
    fmt = None
    at = 12
    while at + 8 <= len(d):
        name, size = struct.unpack_from('<4sI', d, at)
        body = d[at + 8:at + 8 + size]              # a file that was cut short gives what is there
        if name == b'fmt ' and len(body) >= 16:
            tag, nch, sr, _, align, _ = struct.unpack_from('<HHIIHH', body)
            if tag == 0xFFFE and len(body) >= 26:   # "extensible": the real format comes later
                tag = struct.unpack_from('<H', body, 24)[0]
            fmt = tag, nch, align // nch if nch else 0, sr
        elif name == b'data' and fmt:
            tag, nch, sw, sr = fmt
            if not sr or (tag, sw) not in ((1, 1), (1, 2), (1, 3), (1, 4), (3, 4), (3, 8)):
                raise SystemExit('%s: compressed or unusual WAV format. Export it as 16-bit or 24-bit PCM WAV.' % path)
            return tag, nch, sw, sr, body[:len(body) // (nch * sw) * (nch * sw)]
        at += 8 + size + (size & 1)
    raise SystemExit('%s: damaged WAV file, no sound data found. Export it again.' % path)


def load_wav(path, log=print):
    tag, nch, sw, sr, raw = read_wav(path)
    if tag == 3:
        x = np.frombuffer(raw, dtype='<f%d' % sw).astype(np.float64)
        if not np.all(np.isfinite(x)):
            raise SystemExit('%s: damaged WAV file, some samples are not numbers. Export it again.' % path)
    elif sw == 2:
        x = np.frombuffer(raw, dtype='<i2').astype(np.float64) / 32768.0
    elif sw == 1:
        x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128) / 128.0
    elif sw == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        x = np.where(v >= 0x800000, v - 0x1000000, v) / float(0x800000)
    else:
        x = np.frombuffer(raw, dtype='<i4').astype(np.float64) / float(0x80000000)
    if nch > 1:
        x = x.reshape(-1, nch).mean(axis=1)
    log('    input: %dch %d-bit %d Hz, %d frames, %.0f ms' % (nch, sw * 8, sr, len(x), len(x) / sr * 1000))
    if sr != RATE and len(x):
        m = max(1, int(round(len(x) * RATE / sr)))
        x = np.interp(np.linspace(0, len(x) - 1, m), np.arange(len(x)), x)
        log('    resampled to %d Hz (%d frames)' % (RATE, len(x)))
    return x


def fit(x, n, fade=256, log=print):
    if len(x) > n:
        log('    cut to %d frames (%.0f ms), fade-out %d' % (n, n / RATE * 1000, fade))
        x = x[:n].copy()
        x[-fade:] *= np.linspace(1.0, 0.0, fade)
    elif len(x) < n:
        x = np.concatenate([x, np.zeros(n - len(x))])
    return x


def encode(s8):
    s8 = np.clip(np.asarray(s8, dtype=np.int32), -128, 127)
    return (((s8 & 0xFF) << 8) & 0xFFFF).astype('<u2')


def clip(path, nwords, log=print):
    """Return exactly nwords 16-bit words of device PCM for the WAV at `path`."""
    x = load_wav(path, log)
    loud = np.flatnonzero(np.abs(x) > 0.01 * np.max(np.abs(x))) if len(x) else []
    if not len(loud):
        raise SystemExit('%s: there is no sound in this file' % path)
    if loud[0] >= nwords:
        raise SystemExit('%s: the sound starts after %.0f ms, but only the first %.0f ms are used. Remove the silence at the start.'
                         % (path, loud[0] / RATE * 1000, nwords / RATE * 1000))
    if loud[0] > RATE // 100:
        log('    note: %.0f ms of silence at the start, the tone will sound late' % (loud[0] / RATE * 1000))
    x = fit(x, nwords, 256, log)
    x = x / float(np.max(np.abs(x))) * 0.98
    w = encode(np.round(x * 127))
    w[-1] = 0
    assert not np.any(w & 0xFF) and len(w) == nwords
    return w.tobytes()
