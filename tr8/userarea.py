"""Rewrite the saved-settings area (kits, patterns, setup, 7X7 flag): flash 0x3E0000-0x3FFFFF (128 KB).

Roland's update never writes it.  The updater writes the blocks listed in the 16-byte trailer
{first, last, block size, image size}; with `last` raised the file's bytes in that range are written.

    wipe     blank 0x3E0000-0x3FDFFF (the last 8 KB, a token, stay).  Removes ALL kits and patterns and the 7X7.
    restore  write back a raw dump of the area (the same file must come from your own unit).

Why: if a test build leaves a tone number that the stock firmware cannot handle in the saved kits, the unit may stop
starting normally (buttons dead).  Flashing firmware alone does not fix that; restoring (or wiping) this area does.
"""
import struct

from . import container

BLOCK = 0x1000


def _stock_checked(stock):
    d = bytearray(stock)
    container.check_stock(bytes(d))
    first, last, bsz, total = container.trailer(bytes(d))
    assert (first, last, bsz, total) == (0x30, 0x3DF, BLOCK, 0x400000), 'unexpected trailer'
    assert all(x == 0xFF for x in d[container.UA:container.UA + container.UA_LEN]), 'user area of the stock file is not blank'
    return d, first, bsz, total


def wipe(stock):
    d, first, bsz, total = _stock_checked(stock)
    struct.pack_into('<4I', d, len(d) - 16, first, 0x3FD, bsz, total)      # blocks 0x3FE-0x3FF stay
    return bytes(d)


def restore(stock, dump):
    d, first, bsz, total = _stock_checked(stock)
    if len(dump) != container.UA_LEN:
        raise SystemExit('a user-area dump is exactly %d bytes' % container.UA_LEN)
    if dump.count(b'WDT13   ') == 0:
        raise SystemExit('this does not look like a TR-8 user-area dump')
    d[container.UA:container.UA + container.UA_LEN] = dump
    struct.pack_into('<4I', d, len(d) - 16, first, 0x3FF, bsz, total)
    return bytes(d)
