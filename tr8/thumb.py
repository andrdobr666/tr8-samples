"""Tiny helpers for Thumb-2 patches: assemble with clang, encode BL and MOVW."""
import os
import shutil
import struct
import subprocess
import tempfile


def assemble(src):
    """Assemble Thumb-2 source with clang and return the raw .text bytes (no relocations allowed)."""
    clang = shutil.which('clang')
    if not clang:
        raise SystemExit('clang is needed to assemble the small ARM routines (macOS: xcode-select --install; '
                         'Linux: apt install clang)')
    with tempfile.TemporaryDirectory() as t:
        s, o = os.path.join(t, 'a.s'), os.path.join(t, 'a.o')
        with open(s, 'w') as f:
            f.write(src)
        subprocess.check_call([clang, '--target=thumbv7m-none-eabi', '-mcpu=cortex-m3', '-c', s, '-o', o])
        with open(o, 'rb') as f:
            e = f.read()
    assert e[:4] == b'\x7fELF' and e[4] == 1
    shoff, = struct.unpack_from('<I', e, 0x20)
    shentsize, shnum, shstrndx = struct.unpack_from('<HHH', e, 0x2E)
    secs = [struct.unpack_from('<IIIIII', e, shoff + i * shentsize) for i in range(shnum)]
    stro = secs[shstrndx][4]
    for nm, ty, fl, ad, of, sz in secs:
        name = e[stro + nm:e.index(b'\0', stro + nm)].decode()
        if name == '.text':
            return e[of:of + sz]
        if name.startswith('.rel') and sz:
            raise SystemExit('unexpected relocations in ' + name)
    raise SystemExit('no .text section')


def enc_bl(src, dst):
    off = dst - (src + 4)
    assert -(1 << 24) <= off < (1 << 24) and off % 2 == 0
    s = 1 if off < 0 else 0
    off &= (1 << 25) - 1
    i1, i2 = (off >> 23) & 1, (off >> 22) & 1
    j1, j2 = (~(i1 ^ s)) & 1, (~(i2 ^ s)) & 1
    return struct.pack('<HH', 0xF000 | (s << 10) | ((off >> 12) & 0x3FF),
                       0xD000 | (j1 << 13) | (j2 << 11) | ((off >> 1) & 0x7FF))


def enc_movw(rd, imm):
    return struct.pack('<HH', 0xF240 | (((imm >> 11) & 1) << 10) | (imm >> 12),
                       (((imm >> 8) & 7) << 12) | (rd << 8) | (imm & 0xFF))
