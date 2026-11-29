"""The TR-8 update container (TR8_UPD.BIN): parse, check, rebuild.

Layout (file offsets):
  0x000000  ESC boot     0x30-byte header + payload, padded to 0x4000   (never touched)
  0x004000  ESC update   padded to 0x8000                               (never touched)
  0x008000  TR-8:Updater 0x40-byte header + LZSS payload, to 0x30000    (never touched)
  0x030000  TR-8:Appli   chip 1 program ("app_a"), to 0x280000
  0x280000  TR-8:Appli   chip 2 program ("app_b"), to 0x400000
  0x400000  16-byte trailer {first block, last block, block size, image size}

Module header (0x40): name[16] date[16] version[8] load(+0x28) payload offset(+0x2c) compressed size(+0x30)
byte sum of the compressed payload(+0x34) destination(+0x38) decompressed size(+0x3c).
The trailer tells the updater which 4 KB blocks to write: 0x30..0x3DF (flash 0x30000-0x3DFFFF). The saved
settings (kits, patterns, 7X7 flag) live at 0x3E0000-0x3FFFFF and are not written by an ordinary update.
"""
import hashlib
import struct

from .lzss import compress, decompress

TRAILER_OFF = 0x400000
BLOCK_LIMITS = {0x000000: 0x004000, 0x004000: 0x008000, 0x008000: 0x030000, 0x030000: 0x280000, 0x280000: 0x400000}
APP_B_FLASH_END = 0x3E0000          # the saved-settings area starts here; app_b must end below it

# Roland's official TR-8 system program v1.61 (tr8_sys_v161/TR8_UPD.BIN)
STOCK_SHA256 = '0245d365edea047306c86fd3aaafc5a660e6bdaf56c06e687508aaa647231401'
STOCK_APP_SIZES = (0x1309E0, 0x10662C)       # decompressed sizes of the two application images
UA, UA_LEN = 0x3E0000, 0x20000


def parse(d):
    blocks = []
    for base in sorted(BLOCK_LIMITS):
        if base < 0x8000:
            assert d[base:base + 9] == b'ESC91.000', hex(base)
            hdrsize, psize = struct.unpack_from('<II', d, base + 8)
            blocks.append(dict(base=base, esc=True, hdrsize=hdrsize, psize=psize, name='ESC', payload_off=base + hdrsize))
        else:
            name = d[base:base + 16].split(b'\0')[0].decode('latin1').rstrip()
            date = d[base + 0x10:base + 0x20].split(b'\0')[0].decode('latin1').rstrip()
            load, poff, csize, cks, dest, dsize = struct.unpack_from('<6I', d, base + 0x28)
            blocks.append(dict(base=base, esc=False, hdrsize=0x40, name=name, date=date, load=load,
                               payload_off=base + poff, psize=csize, cks=cks, dest=dest, dsize=dsize))
    return blocks


def applications(d):
    return [b for b in parse(d) if not b['esc'] and b['name'] == 'TR-8:Appli']


def check_stock(d, force=False):
    """Refuse anything but Roland's v1.61 file (the patches are made for exactly its code)."""
    if len(d) != TRAILER_OFF + 16:
        raise SystemExit('not a TR-8 update file (size %d, expected %d)' % (len(d), TRAILER_OFF + 16))
    sha = hashlib.sha256(d).hexdigest()
    if sha == STOCK_SHA256:
        return
    msg = 'this is not Roland\'s TR-8 system program v1.61 (SHA-256 %s)' % sha
    if force:
        print('WARNING:', msg)
        return
    raise SystemExit(msg + '\nDownload v1.61 from Roland. (--force skips this check, at your own risk.)')


def unpack_apps(d):
    """Return the two decompressed application images (app_a, app_b)."""
    apps = applications(d)
    assert len(apps) == 2
    out = []
    for b in apps:
        raw = d[b['payload_off']:b['payload_off'] + b['psize']]
        img, _ = decompress(raw, b['dsize'])
        assert len(img) == b['dsize'] and sum(raw) & 0xFFFFFFFF == b['cks'], 'damaged update file'
        out.append(img)
    return out


def rebuild(d, app_a=None, app_b=None):
    """Return a new container with the given decompressed images substituted (headers and sums recomputed)."""
    d = bytearray(d)
    apps = applications(bytes(d))
    for b, data, label in zip(apps, (app_a, app_b), ('app_a', 'app_b')):
        if data is None:
            continue
        comp = compress(bytes(data))
        cap = BLOCK_LIMITS[b['base']] - b['base'] - b['hdrsize']
        if b['base'] == 0x280000:
            cap = APP_B_FLASH_END - b['base'] - b['hdrsize']
        if len(comp) > cap:
            raise SystemExit('%s does not fit: %d bytes compressed, %d available. Use fewer or shorter samples.'
                             % (label, len(comp), cap))
        start = b['base'] + b['hdrsize']
        end = b['base'] + (BLOCK_LIMITS[b['base']] - b['base'])
        d[start:start + len(comp)] = comp
        d[start + len(comp):end] = b'\xff' * (end - start - len(comp))
        struct.pack_into('<I', d, b['base'] + 0x30, len(comp))
        struct.pack_into('<I', d, b['base'] + 0x34, sum(comp) & 0xFFFFFFFF)
        struct.pack_into('<I', d, b['base'] + 0x3C, len(data))
        print('  %s: %d bytes -> %d compressed (%d free)' % (label, len(data), len(comp), cap - len(comp)))
    return bytes(d)


def verify(d):
    """Re-read every module the way the updater does: byte sum and decompressed size."""
    assert len(d) == TRAILER_OFF + 16
    for b in parse(d):
        if b['esc']:
            continue
        raw = d[b['payload_off']:b['payload_off'] + b['psize']]
        img, _ = decompress(raw, b['dsize'])
        if sum(raw) & 0xFFFFFFFF != b['cks'] or len(img) != b['dsize']:
            return False
    return True


def trailer(d):
    return struct.unpack('<4I', d[-16:])
