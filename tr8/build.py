"""Build the firmware: scan SAMPLES, patch both chips, rebuild the container."""
from . import chip1, chip2, container, voices


def describe(cfg):
    lines = []
    for v in voices.VOICES:
        vs = cfg.get(v)
        if not vs:
            continue
        top = vs.top
        parts = []
        for pad, p in vs.reps:
            parts.append('pad %d replaces a stock tone: %s' % (pad, p.split('/')[-1]))
        for pad, p in vs.adds:
            parts.append('pad %d new: %s' % (pad, p.split('/')[-1]))
        gap = vs.first is not None and vs.first > top
        note = ''
        if gap:
            note = '; pad %s plays stock tone 1' % (('%d' % (top + 1)) if vs.first == top + 1 else '%d..%d' % (top + 1, vs.first))
        lines.append('%-3s stock 1..%d%s' % (v, top, note))
        lines.extend('      ' + x for x in parts)
    return lines


def build_firmware(stock, samples_dir, force=False, run_selftest=True, log=print):
    container.check_stock(stock, force)
    cfg = voices.scan(samples_dir)
    if not cfg:
        raise SystemExit('no usable WAV files in ' + samples_dir + ' (expected SAMPLES/BD/10_name.wav ...)')
    log('Samples:')
    for ln in describe(cfg):
        log('  ' + ln)
    return _patch(stock, cfg, run_selftest, log)


def build_rescue(stock, force=False, run_selftest=True, log=print):
    """The stock firmware plus the range checks on saved tone numbers; no samples."""
    container.check_stock(stock, force)
    return _patch(stock, {}, run_selftest, log)


def _patch(stock, cfg, run_selftest, log):
    app_a0, app_b0 = container.unpack_apps(stock)
    log('Chip 1 (BD, SD, HC):')
    app_a = chip1.build(app_a0, cfg, log, run_selftest)
    log('Chip 2 (LT MT HT RS CH OH CC RC):')
    app_a, app_b = chip2.build(app_a, app_b0, cfg, log, run_selftest)
    log('Rebuilding the update file:')
    out = container.rebuild(stock, app_a if app_a != app_a0 else None, app_b if app_b != app_b0 else None)
    if not container.verify(out):
        raise SystemExit('internal error: the new update file does not verify')
    return out
