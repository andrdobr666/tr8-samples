#!/usr/bin/env python3
"""Greedy LZSS compressor matching the TR-8 ESC-boot decompressor.

Decompressor semantics (0x01000c76):
  ring[0x1000] zero-initialised; write index w = 0xFEE
  flag byte read LSB-first, 8 tokens per flag, sentinel 0xFF00
    flag bit 1 -> literal byte
    flag bit 0 -> 2 bytes b0,b1:
        off = b0 | ((b1 & 0xF0) << 4)      (12-bit absolute ring offset)
        len = (b1 & 0x0F) + 3              (3..18)
        for k in range(len): out.append(ring[(off+k)&0xFFF])
This compressor only emits matches whose source lies in already-produced
output (or earlier in the same match), so the uninitialised tail of the ring
(0xFEE..0xFFF before first wrap) is never referenced.
"""
import sys

RING = 0x1000
RSTART = 0xFEE
MINLEN = 3
MAXLEN = 18


def compress(data: bytes, chain_limit=96) -> bytes:
    n = len(data)
    out = bytearray()
    ring = bytearray(RING)          # matches decoder's zero init for 0xFEE..0xFFF
    w = RSTART
    # hash of 3-byte prefix -> list of recent positions (absolute output idx)
    head = {}
    prev = [-1] * RING            # prev[pos & 0xFFF] = earlier position
    flag_pos = None
    flag_bit = 0
    flag_val = 0

    def emit_flag():
        nonlocal flag_pos, flag_bit, flag_val
        flag_pos = len(out)
        out.append(0)
        flag_bit = 0
        flag_val = 0

    def set_flag(bit):
        nonlocal flag_bit, flag_val
        if bit:
            flag_val |= (1 << flag_bit)

    def flush_flag():
        if flag_pos is not None:
            out[flag_pos] = flag_val

    def insert(p):
        if p + 2 < n:
            key = data[p] | (data[p+1] << 8) | (data[p+2] << 16)
            prev[p & 0xFFF] = head.get(key, -1)
            head[key] = p

    emit_flag()
    p = 0
    while p < n:
        if flag_bit == 8:
            flush_flag()
            emit_flag()
        # find longest match at distance 1..min(RING, p)
        best_len = 0
        best_d = 0
        maxd = RING if p > RING else p
        if maxd > 0:
            key = data[p] | ((data[p+1] << 8) if p+1 < n else 0) | ((data[p+2] << 16) if p+2 < n else 0)
            cand = head.get(key, -1) if p + 2 < n else -1
            tries = 0
            while cand >= 0 and tries < chain_limit:
                d = p - cand
                if d > RING:
                    break
                # compare from 0 (hash only narrows candidates)
                ln = 0
                limit = MAXLEN if p + MAXLEN <= n else n - p
                while ln < limit and data[cand + ln] == data[p + ln]:
                    ln += 1
                if ln > best_len:
                    best_len = ln
                    best_d = d
                    if ln >= MAXLEN or ln >= limit:
                        break
                cand = prev[cand & 0xFFF]
                tries += 1
        if best_len >= MINLEN:
            off = (w - best_d) & 0xFFF
            b0 = off & 0xFF
            b1 = (((off >> 8) & 0xF) << 4) | ((best_len - MINLEN) & 0xF)
            out.append(b0)
            out.append(b1)
            set_flag(0)
            # update ring/hash for all consumed positions
            for k in range(best_len):
                c = data[p + k]
                ring[w] = c
                w = (w + 1) & 0xFFF
                insert(p + k)
            p += best_len
        else:
            c = data[p]
            out.append(c)
            set_flag(1)
            ring[w] = c
            w = (w + 1) & 0xFFF
            insert(p)
            p += 1
        flag_bit += 1
    if flag_pos is not None:
        flush_flag()
    return bytes(out)


def decompress(src, outsize):
    ring = bytearray(RING)
    out = bytearray()
    w = RSTART
    fp = 0
    i = 0
    n = len(src)
    while len(out) < outsize:
        fp = (fp >> 1) & 0xFFFFFFFF
        if (fp & 0x100) == 0:
            if i >= n:
                break
            fp = src[i] | 0xFF00
            i += 1
        if fp & 1:
            if i >= n:
                break
            c = src[i]; i += 1
            out.append(c); ring[w] = c
            w = (w + 1) & 0xFFF
        else:
            if i + 1 >= n:
                break
            b0 = src[i]; b1 = src[i+1]; i += 2
            off = b0 | ((b1 & 0xF0) << 4)
            ln = (b1 & 0x0F) + 3
            for k in range(ln):
                if len(out) >= outsize:
                    break
                c = ring[(off + k) & 0xFFF]
                out.append(c); ring[w] = c
                w = (w + 1) & 0xFFF
    return bytes(out), i
