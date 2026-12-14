"""WAV file -> the TR-8's in-image PCM format.

Device format: mono, 44.1 kHz, one 8-bit signed sample per 16-bit little-endian word (value in the high byte,
low byte 0).  The last word is 0 because the player holds the last word after the end of a wave.
Stereo files are mixed to mono, other sample rates are resampled, long files are cut (with a short fade-out),
short files are padded with silence, and the peak is normalised to 98 %.
"""
import wave

import numpy as np

RATE = 44100


def resample(x, sr, rate=RATE, taps=32):
    """Band-limited resampling: a Kaiser-windowed sinc, with the cutoff below the lower of the two Nyquist limits."""
    m = max(1, int(round(len(x) * rate / sr)))
    fc = min(1.0, rate / sr) * 0.95                     # cutoff relative to the input Nyquist frequency
    half = int(np.ceil(taps / fc))                      # kernel half width in input samples
    pad = np.concatenate([np.zeros(half), x, np.zeros(half + 1)])
    k = np.arange(-half + 1, half + 1)
    out = np.empty(m)
    for a in range(0, m, 4096):                         # in blocks, to keep the memory use small
        pos = np.arange(a, min(a + 4096, m)) * (sr / rate)
        i = np.minimum(np.floor(pos).astype(np.int64), len(x) - 1)
        d = k[None, :] - (pos - i)[:, None]
        h = fc * np.sinc(fc * d) * np.i0(8.0 * np.sqrt(np.maximum(0.0, 1 - (d / half) ** 2))) / np.i0(8.0)
        h /= h.sum(axis=1, keepdims=True)               # unity gain at DC
        out[a:a + len(pos)] = (pad[i[:, None] + k[None, :] + half] * h).sum(axis=1)
    return out


def load_wav(path, log=print):
    try:
        with wave.open(path, 'rb') as w:
            nch, sw, sr, nfr = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            raw = w.readframes(nfr)
    except wave.Error as e:
        raise SystemExit('%s: %s (use a 8/16/24/32-bit integer PCM WAV)' % (path, e))
    if sw == 2:
        x = np.frombuffer(raw, dtype='<i2').astype(np.float64) / 32768.0
    elif sw == 1:
        x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128) / 128.0
    elif sw == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        x = np.where(v >= 0x800000, v - 0x1000000, v) / float(0x800000)
    elif sw == 4:
        x = np.frombuffer(raw, dtype='<i4').astype(np.float64) / float(0x80000000)
    else:
        raise SystemExit('%s: unsupported sample width %d' % (path, sw))
    if nch > 1:
        x = x.reshape(-1, nch).mean(axis=1)
    log('    input: %dch %d-bit %d Hz, %d frames, %.0f ms' % (nch, sw * 8, sr, len(x), len(x) / sr * 1000))
    if sr != RATE and len(x):
        x = resample(x, sr)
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
    x = fit(load_wav(path, log), nwords, 256, log)
    pk = float(np.max(np.abs(x))) if len(x) else 0.0
    if pk > 0:
        x = x / pk * 0.98
    w = encode(np.round(x * 127))
    w[-1] = 0
    assert not np.any(w & 0xFF) and len(w) == nwords
    return w.tobytes()
