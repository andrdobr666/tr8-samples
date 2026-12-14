#!/usr/bin/env python3
"""tr8-samples: extra tones that play your own WAV files on a Roland TR-8 (system program v1.61).

    python3 tr8samples.py build  TR8_UPD.BIN [-s SAMPLES] [-o TR8_UPD_samples.BIN]
    python3 tr8samples.py list   [-s SAMPLES]
    python3 tr8samples.py rescue TR8_UPD.BIN [-o TR8_UPD_rescue.BIN]
    python3 tr8samples.py userarea wipe    TR8_UPD.BIN -o OUT.BIN
    python3 tr8samples.py userarea restore TR8_UPD.BIN DUMP.BIN -o OUT.BIN

TR8_UPD.BIN is Roland's official update file for v1.61 (this tool contains no Roland code or data).
"""
import argparse
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tr8 import build, container, userarea, voices   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('build', help="patch Roland's v1.61 update file so that your samples play")
    b.add_argument('stock', help="Roland's TR8_UPD.BIN (v1.61)")
    b.add_argument('-s', '--samples', default=os.path.join(HERE, 'SAMPLES'), help='folder with BD/ SD/ ... sub folders')
    b.add_argument('-o', '--out', default='TR8_UPD_samples.BIN')
    b.add_argument('--force', action='store_true', help='accept a file that is not the official v1.61 (not recommended)')
    b.add_argument('--no-selftest', action='store_true', help='skip the emulator check of the generated code')
    ls = sub.add_parser('list', help='show what each SAMPLES folder will do')
    ls.add_argument('-s', '--samples', default=os.path.join(HERE, 'SAMPLES'))
    r = sub.add_parser('rescue', help='stock firmware that also accepts kits saved with tones above the stock count')
    r.add_argument('stock', help="Roland's TR8_UPD.BIN (v1.61)")
    r.add_argument('-o', '--out', default='TR8_UPD_rescue.BIN')
    ua = sub.add_parser('userarea', help='wipe or restore the saved-settings area (recovery)')
    ua.add_argument('mode', choices=('wipe', 'restore'))
    ua.add_argument('stock')
    ua.add_argument('dump', nargs='?', help='raw 128 KB dump (restore only)')
    ua.add_argument('-o', '--out', required=True)
    a = ap.parse_args(argv)

    if a.cmd == 'list':
        cfg = voices.scan(a.samples)
        print('\n'.join(build.describe(cfg)) or 'no usable WAV files found')
        return 0
    with open(a.stock, 'rb') as f:
        stock = f.read()
    if a.cmd == 'build':
        out = build.build_firmware(stock, a.samples, a.force, not a.no_selftest)
    elif a.cmd == 'rescue':
        out = build.build_rescue(stock)
    elif a.mode == 'wipe':
        out = userarea.wipe(stock)
    else:
        if not a.dump:
            ap.error('restore needs the dump file')
        with open(a.dump, 'rb') as f:
            out = userarea.restore(stock, f.read())
    with open(a.out, 'wb') as f:
        f.write(out)
    print('wrote %s  (%d bytes, SHA-256 %s)' % (a.out, len(out), hashlib.sha256(out).hexdigest()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
