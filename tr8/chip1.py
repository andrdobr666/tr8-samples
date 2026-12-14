"""Chip 1 (application image "app_a"): BD, SD and HC sample tones.

The three voices are served by one wave server (the function at 0x6012F774).  Its voices read the wave base
from a literal pool word; here that word points at a one word "cell" that a small tone selector fills in, and the
length limit is raised to the clip length.  Everything the unit needs sits in the image above the stock end:

    0x60283000  getter wrapper  (0x100)        0x60283100  BD callback wrapper   0x60283180  SD callback wrapper
    0x60283200  BD selector     (0x100)        0x60283300  SD selector
    0x60283400  nine 64 KB slots: BD stock copy, 3 BD clips, SD stock copy, 2 SD clips, SD wave B copy, voice-2 wave B copy
    0x60313400  HC selector + callback wrapper 0x60314000  HC stock copy (32 KB)   0x6031C000  up to four 32 KB HC clips
    0x60340000  new start of the RTOS memory pool

Tone selection: the unit asks for a voice's tone number in two ways (the parameter getter and the tone
callback); both go through a wrapper that calls the voice's selector.  The selector maps the tone number:
a new pad or a replaced stock pad -> point the cell at the clip and play the voice's sample tone; a stock pad ->
point the cell at a zero padded copy of the stock wave (sounds exactly as before); a pad in the gap before the first
new pad -> stock tone 1.  The tone count word (read by the front panel) is raised to the last new pad.
"""
import struct

from . import audio, thumb

B = 0x60000000
STOCK_SIZE = 0x1309E0
CODE_GET, CODE_CBBD, CODE_CBSD = 0x60283000, 0x60283100, 0x60283180
CODE_SELBD, CODE_SELSD = 0x60283200, 0x60283300
CODE_SELHC, CODE_CBHC = 0x60313400, 0x60313480
DATA = 0x60283400
CS, NW = 0x10000, 0x8000                     # BD / SD slot size (bytes), clip length (words)
HCS, HNW = 0x8000, 0x4000                    # HC slot size, clip length: 0x4000 words = 0.37 s
GET_FN = 0x6000F844
SITES = (0x60022952, 0x60022968, 0x6002297C, 0x600227CE)   # kit load: BD, SD, HC; then the generic reader
# The stock HC range checks let tone indices 7 and 8 through, but the HC tables have 7 entries followed by null words.
# (address, old, new): `cmp r0,#9` in the kit load, `cmp r4,#9` in the live tone change.
HC_CHECKS = ((0x60022984, '0928', '0728'), (0x60024460, '092c', '072c'))
POOL_WORD, POOL_OLD, POOL_NEW = 0x600104A8, 0x60280988, 0x60340000
IMAGE_LIMIT = 0x60340000                     # image must end below this

SLOT_NAMES = ['BD_STOCK', 'BD0', 'BD1', 'BD2', 'SD_STOCK', 'SD0', 'SD1', 'SDB_PAD', 'V2B_PAD']
SLOTS = {n: DATA + i * CS for i, n in enumerate(SLOT_NAMES)}
DATA_END = DATA + len(SLOT_NAMES) * CS       # 0x60313400
HC_STOCK, HC_CLIPS = 0x60314000, 0x6031C000

# BD: wave base cell = the stock wave's first word, tone callback table entry, tone count word
BD = dict(name='BD', pid=0x8C, ptr=0x60091114, eng=3, cb_entry=0x6007F2FC, cb_real=0x60023A8D, count=0x600614D0, count_old=6,
          wave_sites=(0x6012F794, 0x6012FA52), limit_site=0x6012F7A4, sel=CODE_SELBD, cb=CODE_CBBD, stock=SLOTS['BD_STOCK'],
          clips=[SLOTS['BD0'], SLOTS['BD1'], SLOTS['BD2']], slot=CS)
SD = dict(name='SD', pid=0x8D, ptr=0x60095194, eng=2, cb_entry=0x6007F308, cb_real=0x60024003, count=0x600614D4, count_old=5,
          sel=CODE_SELSD, cb=CODE_CBSD, stock=SLOTS['SD_STOCK'], clips=[SLOTS['SD0'], SLOTS['SD1']], slot=CS)
SD_A_POOL, SD_B_POOL, V2B_POOL = 0x6012FACC, 0x6012FAD0, 0x6012FADC
SD_A_WAVE, SD_B_WAVE, V2B_WAVE = 0x60095192, 0x600971AC, 0x600B72C6
SD_LIM_SITE, SD_BLOCK, SD_BLOCK_END = 0x6012F7E2, 0x6012F7EC, 0x6012F80C
# HC: voice 2 wave A block of the wave server; the cell is a spare word of the voice state
HC_STRUCT = 0x600910E0
HC_CELL = HC_STRUCT + 0x10
HC = dict(name='HC', pid=0x92, ptr=HC_CELL, eng=3, cb_entry=0x6007F344, cb_real=0x6002443D, count=0x600614E8, count_old=6,
          sel=CODE_SELHC, cb=CODE_CBHC, stock=HC_STOCK, clips=[HC_CLIPS + k * HCS for k in range(4)], slot=HCS)
HC_BLOCK_LDR, HC_LIMIT_SITE, HC_WAVE = 0x6012F83C, 0x6012F84E, 0x600B5248
TOP = {'BD': 8, 'SD': 8, 'HC': 7}            # stock pads (tone indices below this are stock)


def asm_sel(top, lo, n, ptr, stock, clips, eng, reps, cs):
    """Tone selector: r0 = tone index in/out.  reps = [(tone idx, clip address)]."""
    s = ".syntax unified\n.thumb\n.text\n.thumb_func\nsel:\n"
    for k, (idx, addr) in enumerate(reps):
        s += (f"    cmp     r0, #{idx}\n    bne     rp{k}\n    ldr     r1, =0x{addr:08X}\n    ldr     r2, =0x{ptr:08X}\n"
              f"    str     r1, [r2]\n    movs    r0, #{eng}\n    bx      lr\nrp{k}:\n")
    s += f"    cmp     r0, #{top}\n    blo     stock\n"
    gap = (not n) or lo > top
    if n:
        if lo > top:
            s += f"    cmp     r0, #{lo}\n    blo     gap\n"
        s += (f"    cmp     r0, #{lo + n - 1}\n    bhi     ret\n    subs    r2, r0, #{lo}\n    ldr     r3, =0x{cs:X}\n"
              f"    muls    r2, r3, r2\n    ldr     r1, =0x{clips:08X}\n    adds    r1, r1, r2\n    ldr     r2, =0x{ptr:08X}\n"
              f"    str     r1, [r2]\n    movs    r0, #{eng}\n    bx      lr\n")
    if gap:
        s += "gap:\n    movs    r0, #0\n"
    s += f"stock:\n    ldr     r1, =0x{stock:08X}\n    ldr     r2, =0x{ptr:08X}\n    str     r1, [r2]\nret:\n    bx      lr\n    .ltorg\n"
    return s


def asm_cb(sel, real):
    return f"""
    .syntax unified
    .thumb
    .text
    .thumb_func
cbwrap:
    push    {{r0, r1, r2, r3, lr}}
    mov     r0, r1
    ldr     r3, =0x{sel | 1:08X}
    blx     r3
    str     r0, [sp, #4]
    pop     {{r0, r1, r2, r3, lr}}
    ldr     ip, =0x{real:08X}
    bx      ip
    .ltorg
"""


def asm_get(voices):
    """Getter wrapper: call the original, then map the tone number of the voices we patched."""
    s = f"""
    .syntax unified
    .thumb
    .text
    .thumb_func
wrap:
    push    {{r4, r5, r6, lr}}
    mov     r4, r1
    mov     r5, r2
    ldr     r3, =0x{GET_FN | 1:08X}
    blx     r3
    mov     r6, r0
    cmp     r6, #0
    beq     out
"""
    for k, v in enumerate(voices):
        last = k == len(voices) - 1
        s += f"    cmp     r4, #0x{v['pid']:X}\n    {'bne     out' if last else 'beq     ' + v['name'].lower()}\n"
    for k, v in enumerate(reversed(voices)):
        if k:
            s += f"{v['name'].lower()}:\n"
        s += f"    ldr     r3, =0x{v['sel'] | 1:08X}\n"
        if k < len(voices) - 1:
            s += "    b       call\n"
    s += """call:
    ldr     r0, [r5]
    blx     r3
    str     r0, [r5]
out:
    mov     r0, r6
    pop     {r4, r5, r6, pc}
    .ltorg
"""
    return s


# new SD wave-A block (32 bytes) replacing 0x6012F7EC..0x6012F80B
ASM_SDA = """
    .syntax unified
    .thumb
    .text
    .thumb_func
blk:
    ldr.w   ip, [ip]
    ldr     r6, [r0, #4]
    ldrh.w  ip, [ip, r6, lsl #1]
    adds    r6, r6, #1
    str     r6, [r0, #4]
    cmp     r6, r4
    bls     L1
    str     r4, [r0, #4]
L1:
    lsl.w   ip, ip, #16
    str.w   ip, [r2]
    ldr     r6, [r3]
    str     r6, [r7]
"""


def model(v, vs, idx):
    """What the selector must do for tone `idx`: (new idx, value written to the cell or None)."""
    reps = dict(zip(vs.rep_idx, v['clips'][vs.n:]))
    top = TOP[v['name']]
    if idx in reps:
        return v['eng'], reps[idx]
    if idx < top:
        return idx, v['stock']
    if vs.n and vs.first <= idx < vs.first + vs.n:
        return v['eng'], v['clips'][idx - vs.first]
    if vs.n and idx >= vs.first:
        return idx, None
    return 0, v['stock']


def selftest(img, patched, codes):
    """Run the generated routines on an emulated CPU (needs `unicorn`); skipped if it is not installed."""
    try:
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS
        from unicorn.arm_const import (UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                                       UC_ARM_REG_R3)
    except ImportError:
        print('  (self-test skipped: pip install unicorn)')
        return
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    mapped = set()
    for a in [CODE_GET, CODE_GET + 0x1000, CODE_SELHC, GET_FN, 0x20000000] + [v['ptr'] for v in patched] + \
            [v['cb_real'] for v in patched]:
        pg = a & ~0xFFF
        if pg not in mapped:
            mu.mem_map(pg, 0x10000 if pg == 0x20000000 else 0x1000)
            mapped.add(pg)
    for va, c in codes.items():
        mu.mem_write(va, c)
    VAL, RES, REC = CODE_GET + 0xF00, CODE_GET + 0xF10, 0x20005000
    mu.mem_write(GET_FN & ~1, thumb.assemble(f".syntax unified\n.thumb\n.thumb_func\ng: ldr r3, =0x{VAL:08X}\n ldr r3, [r3]\n"
                                             f" str r3, [r2]\n ldr r3, =0x{RES:08X}\n ldr r0, [r3]\n bx lr\n .ltorg\n"))
    rec = (f".syntax unified\n.thumb\n.thumb_func\nr: ldr ip, =0x{REC:08X}\n str r0, [ip]\n str r1, [ip, #4]\n"
           f" str r2, [ip, #8]\n str r3, [ip, #12]\n bx lr\n .ltorg\n")
    for v in patched:                 # entries may be 2 mod 4 (SD): a leading nop keeps literal alignment
        r = rec if v['cb_real'] % 4 == 1 else rec.replace('.thumb\n', '.thumb\n nop\n', 1)
        mu.mem_write(v['cb_real'] & ~3 if v['cb_real'] % 4 != 1 else v['cb_real'] & ~1, thumb.assemble(r))
    END = CODE_GET + 0xE00
    mu.mem_write(END & ~1, b'\x70\x47')
    UN = 0xDEAD0000
    rd = lambda a: struct.unpack('<I', bytes(mu.mem_read(a, 4)))[0]

    def run(entry, r0, r1, r2, r3):
        for v in patched:
            mu.mem_write(v['ptr'], struct.pack('<I', UN))
        mu.mem_write(REC, b'\xEE' * 16)
        mu.reg_write(UC_ARM_REG_SP, 0x20008000)
        mu.reg_write(UC_ARM_REG_LR, END | 1)
        for r, x in ((UC_ARM_REG_R0, r0), (UC_ARM_REG_R1, r1), (UC_ARM_REG_R2, r2), (UC_ARM_REG_R3, r3)):
            mu.reg_write(r, x)
        mu.emu_start(entry | 1, END, count=300000)
        return {v['name']: rd(v['ptr']) for v in patched}

    for v in patched:
        vs = v['vs']
        for idx in range(0, 16):
            ni, cell = model(v, vs, idx)
            ptrs = run(v['sel'], idx, 0, 0, 0)
            assert mu.reg_read(UC_ARM_REG_R0) == ni, (v['name'], idx)
            assert ptrs[v['name']] == (UN if cell is None else cell), (v['name'], idx)
            for o in patched:
                if o is not v:
                    assert ptrs[o['name']] == UN
            ptrs = run(v['cb'], 0, idx, 5, 6)                      # callback wrapper -> real callback gets the new idx
            assert struct.unpack('<4I', bytes(mu.mem_read(REC, 16))) == (0, ni, 5, 6), (v['name'], idx)
            assert ptrs[v['name']] == (UN if cell is None else cell)
            mu.mem_write(VAL, struct.pack('<I', idx)); mu.mem_write(RES, struct.pack('<I', 1))      # getter wrapper
            out = 0x20004000
            mu.mem_write(out, b'\xEE' * 4)
            ptrs = run(CODE_GET, 0x20006000, v['pid'], out, 0)
            assert rd(out) == ni and mu.reg_read(UC_ARM_REG_R0) == 1 and ptrs[v['name']] == (UN if cell is None else cell)
    out = 0x20004000
    mu.mem_write(VAL, struct.pack('<I', 9)); mu.mem_write(RES, struct.pack('<I', 1)); mu.mem_write(out, b'\xEE' * 4)
    ptrs = run(CODE_GET, 0x20006000, 0x8E, out, 0)               # another voice: untouched
    assert rd(out) == 9 and all(p == UN for p in ptrs.values())
    mu.mem_write(RES, struct.pack('<I', 0)); mu.mem_write(out, b'\xEE' * 4)
    ptrs = run(CODE_GET, 0x20006000, patched[0]['pid'], out, 0)  # getter failed: result passed through
    assert mu.reg_read(UC_ARM_REG_R0) == 0 and all(p == UN for p in ptrs.values())
    print('  chip 1 self-test: OK (selectors, callback wrappers, getter wrapper)')


def guard(app_a):
    """Make the stock HC range checks match the 7 entries of the HC tables (see HC_CHECKS)."""
    img = bytearray(app_a)
    for va, old, new in HC_CHECKS:
        assert bytes(img[va - B:va - B + 2]) == bytes.fromhex(old), hex(va)
        img[va - B:va - B + 2] = bytes.fromhex(new)
    return bytes(img)


def build(app_a, cfg, log=print, run_selftest=True):
    """cfg: {voice: VoiceSamples}.  Returns the patched app_a image (only guard() if BD, SD and HC have no samples)."""
    app_a = guard(app_a)
    voices = [dict(v, vs=cfg[v['name']]) for v in (BD, SD, HC) if v['name'] in cfg]
    if not voices:
        return app_a
    assert len(app_a) == STOCK_SIZE, 'not the stock app_a image'
    names = [v['name'] for v in voices]
    use = lambda n: n in names
    img = bytearray(app_a)
    hc_end = (HC_CLIPS + len(HC['clips'][:max(1, len(cfg['HC'].clips))]) * HCS) if use('HC') else DATA_END
    end = max(DATA_END, hc_end)
    assert end <= IMAGE_LIMIT
    img += b'\0' * (end - B - len(img))
    rd32 = lambda va: struct.unpack_from('<I', img, va - B)[0]
    wr32 = lambda va, x: struct.pack_into('<I', img, va - B, x)
    put = lambda va, b: img.__setitem__(slice(va - B, va - B + len(b)), b)

    def padded(wave, n, size):               # samples 0..n of a stock wave, zero padded to `size` words
        raw = bytes(img[wave - B:wave - B + 2 * (n + 1)])
        assert raw[-2:] == b'\0\0'
        return raw + b'\0' * (2 * size - len(raw))

    # ---- BD ---------------------------------------------------------------------------
    if use('BD'):
        put(SLOTS['BD_STOCK'], padded(BD['ptr'], 0x1036, NW))
        wr32(BD['ptr'], SLOTS['BD_STOCK'])
        for s in BD['wave_sites']:
            assert bytes(img[s - B:s - B + 2]) == bytes.fromhex('3437'), hex(s)
            put(s, bytes.fromhex('7f6b'))                 # adds r7,#0x34 -> ldr r7,[r7,#0x34]: wave base = [cell]
        assert bytes(img[BD['limit_site'] - B:BD['limit_site'] - B + 4]) == thumb.enc_movw(7, 0x1036)
        put(BD['limit_site'], thumb.enc_movw(7, NW - 1))
    # ---- SD ---------------------------------------------------------------------------
    if use('SD'):
        assert rd32(SD_A_POOL) == SD_A_WAVE and rd32(SD_B_POOL) == SD_B_WAVE and rd32(V2B_POOL) == V2B_WAVE
        put(SLOTS['SD_STOCK'], padded(SD_A_WAVE, 0x100C, NW))
        put(SLOTS['SDB_PAD'], padded(SD_B_WAVE, 0x100C, NW))
        put(SLOTS['V2B_PAD'], padded(V2B_WAVE, 0x100C, NW))
        wr32(SD['ptr'], SLOTS['SD_STOCK'])
        wr32(SD_A_POOL, SD['ptr'])
        wr32(SD_B_POOL, SLOTS['SDB_PAD'])
        wr32(V2B_POOL, SLOTS['V2B_PAD'])
        assert bytes(img[SD_LIM_SITE - B:SD_LIM_SITE - B + 4]) == thumb.enc_movw(4, 0x100C)
        put(SD_LIM_SITE, thumb.enc_movw(4, NW - 1))
        blk = thumb.assemble(ASM_SDA)
        assert len(blk) == SD_BLOCK_END - SD_BLOCK
        put(SD_BLOCK, blk)
    # ---- HC ---------------------------------------------------------------------------
    if use('HC'):
        assert bytes(img[HC_BLOCK_LDR - B:HC_BLOCK_LDR - B + 2]) == bytes.fromhex('a64f')
        assert rd32(0x6012FAD8) == HC_WAVE and not any(img[HC_CELL - B:HC_CELL - B + 4])
        put(HC_STOCK, padded(HC_WAVE, 0x103E, HNW))
        wr32(HC_CELL, HC_STOCK)
        put(HC_BLOCK_LDR, struct.pack('<H', 0x6800 | ((HC_CELL - HC_STRUCT) // 4 << 6) | 7))     # ldr r7,[r0,#0x10]
        assert bytes(img[HC_LIMIT_SITE - B:HC_LIMIT_SITE - B + 4]) == thumb.enc_movw(7, 0x103E)
        put(HC_LIMIT_SITE, thumb.enc_movw(7, HNW - 1))

    # ---- selectors, wrappers, tone counts ------------------------------------------------
    codes = {CODE_GET: None}
    for v in voices:
        vs = v['vs']
        v['clips'] = v['clips'][:len(vs.clips)]
        reps = list(zip(vs.rep_idx, v['clips'][vs.n:]))
        cs = HCS if v['name'] == 'HC' else CS
        sel = thumb.assemble(asm_sel(TOP[v['name']], vs.first or 0, vs.n, v['ptr'], v['stock'], v['clips'][0] if v['clips'] else 0,
                                     v['eng'], reps, cs))
        cbk = thumb.assemble(asm_cb(v['sel'], v['cb_real']))
        assert len(sel) <= 0x100 if v['name'] != 'HC' else len(sel) <= 0x80, (v['name'], len(sel))
        assert len(cbk) <= 0x80
        codes[v['sel']] = sel
        codes[v['cb']] = cbk
        if vs.n:
            assert rd32(v['count']) == v['count_old']
            wr32(v['count'], vs.first + vs.n - 1)
        assert rd32(v['cb_entry']) == v['cb_real']
        wr32(v['cb_entry'], v['cb'] | 1)
        for k, p in enumerate(vs.clips):
            put(v['clips'][k], audio.clip(p, HNW if v['name'] == 'HC' else NW, log))
            kind = 'new pad %d' % (vs.first + 1 + k) if k < vs.n else 'replaces pad %d' % (vs.rep_idx[k - vs.n] + 1)
            log('  %s %s: %s' % (v['name'], kind, p.split('/')[-1]))
    get = thumb.assemble(asm_get(voices))
    assert len(get) <= 0x100
    codes[CODE_GET] = get
    for s in SITES:
        assert bytes(img[s - B:s - B + 4]) == thumb.enc_bl(s, GET_FN), hex(s)
        put(s, thumb.enc_bl(s, CODE_GET))
    for va, c in codes.items():
        put(va, c)
    assert rd32(POOL_WORD) == POOL_OLD
    wr32(POOL_WORD, POOL_NEW)
    if run_selftest:
        selftest(img, voices, codes)
    return bytes(img)
