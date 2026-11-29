"""Voices, stock tone counts and the SAMPLES folder convention.

    SAMPLES/<VOICE>/<pad>_<name>.wav        <pad> = the tone (pad) number shown on the TR-8, 1-based

  * <pad> above the stock count of that voice  -> a NEW tone, played by your sample
  * <pad> up to the stock count                -> REPLACES that stock tone with your sample
  * new pads must be consecutive (10, 11, 12 ...); pads between the stock count and the first new pad
    (for example 6..9 on RS when you start at 10) play stock tone 1.
  * CH and OH share one sample list (they read the same wave): put the files in SAMPLES/CH (SAMPLES/OH is used
    only if SAMPLES/CH has no WAV files); every file applies to both hats.
"""
import os
import re

VOICES = ('BD', 'SD', 'LT', 'MT', 'HT', 'RS', 'CH', 'OH', 'CC', 'RC', 'HC')
CHIP1 = ('BD', 'SD', 'HC')
STOCK_TOP = {'BD': 8, 'SD': 8, 'LT': 9, 'MT': 9, 'HT': 9, 'RS': 5, 'CH': 5, 'OH': 5, 'CC': 6, 'RC': 8, 'HC': 7}
# most clips (new + replacing) per voice that fit in the memory layout
MAX_CLIPS = {'BD': 3, 'SD': 2, 'HC': 4}
MAX_PAD = 12                  # tested up to pad 12 on the unit
PAD_RE = re.compile(r'^\s*(\d+)\s*[_\-. ]\s*(.*)\.wav$', re.I)


class VoiceSamples:
    """What the user put into one voice folder."""

    def __init__(self, voice):
        self.voice = voice
        self.top = STOCK_TOP[voice]
        self.adds = []              # [(pad, path)] consecutive, pad > top
        self.reps = []              # [(pad, path)] pad <= top

    @property
    def first(self):                # zero based tone index of the first new pad
        return self.adds[0][0] - 1 if self.adds else None

    @property
    def n(self):
        return len(self.adds)

    @property
    def clips(self):                # clip order in memory: new pads first, then replacements
        return [p for _, p in self.adds] + [p for _, p in self.reps]

    @property
    def rep_idx(self):              # zero based tone index of each replacement, in clip order
        return [pad - 1 for pad, _ in self.reps]

    def __bool__(self):
        return bool(self.adds or self.reps)


def scan_folder(folder, voice):
    vs = VoiceSamples(voice)
    pads = {}
    for f in sorted(os.listdir(folder)):
        if not f.lower().endswith('.wav'):
            continue
        m = PAD_RE.match(f)
        if not m:
            print('  note: %s/%s ignored (name must start with the pad number, e.g. 10_name.wav)' % (voice, f))
            continue
        pad = int(m.group(1))
        if not 1 <= pad <= MAX_PAD:
            raise SystemExit('%s/%s: pad number must be 1..%d' % (voice, f, MAX_PAD))
        if pad in pads:
            raise SystemExit('%s: pad %d is used by two files: %s and %s' % (voice, pad, os.path.basename(pads[pad]), f))
        pads[pad] = os.path.join(folder, f)
    for pad in sorted(pads):
        (vs.adds if pad > vs.top else vs.reps).append((pad, pads[pad]))
    if vs.adds:
        run = [p for p, _ in vs.adds]
        if run != list(range(run[0], run[0] + len(run))):
            raise SystemExit('%s: new pads must be consecutive, found %s' % (voice, run))
    cap = MAX_CLIPS.get(voice)
    if cap and len(vs.clips) > cap:
        raise SystemExit('%s: at most %d samples fit (new + replacing), found %d' % (voice, cap, len(vs.clips)))
    return vs


def scan(samples_dir):
    """Return {voice: VoiceSamples} for the voices that have WAV files."""
    out = {}
    if not os.path.isdir(samples_dir):
        raise SystemExit('samples folder not found: ' + samples_dir)
    for v in VOICES:
        d = os.path.join(samples_dir, v)
        if os.path.isdir(d):
            vs = scan_folder(d, v)
            if vs:
                out[v] = vs
    if 'CH' not in out and 'OH' in out:
        out['CH'] = out['OH']
    if 'CH' in out:                         # CH and OH are one shared list
        shared = out['CH']
        oh = VoiceSamples('OH')
        oh.adds, oh.reps = shared.adds, shared.reps
        out['OH'] = oh
    return out
