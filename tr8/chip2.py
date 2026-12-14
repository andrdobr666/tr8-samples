"""Chip 2 (application image "app_b"): LT, MT, HT, RS, CC, RC and the CH/OH pair.

These voices are served by the wave server at 0x601058xx.  For each voice the instruction that loads the wave base
(a literal pool load) is replaced by a load from a cell in the voice state struct (0x6006A50C), and a selector
fills the cell.  The selector is called from two places:
  * the voice's live tone-change function (its clamp `cmp r4,#N; blo; movs r4,#0` is replaced by `bl selector; nop`)
  * the kit-load routine (one hook, which runs every selector on the tone numbers of the kit being loaded)
A new pad or a replaced pad points the cell at the clip and selects the voice's sample tone (PCM tone index);
a stock pad points the cell at the stock wave (zero padded where the limit was raised).
CH and OH read one wave base in one instruction: they get one shared cell, one stock copy and one clip list, and
their selector writes the stock pointer only for the sample tone.

The stock kit-load routine uses the saved tone number as a table index without a range check (it accepts 0..15).  The
hook therefore also covers the voices that have no samples: a tone number above their stock count becomes tone 1.

Memory: hook 0x60110000, selectors 0x60110100.., clips from 0x60111000, the RTOS pool start moves above the clips.
Never write to the fast-code copy of the program (ITCM): that froze the unit; cells live in the voice state struct.
"""
import struct

from . import audio, thumb

B = 0x60000000
SITE = 0x60006E7A                  # kit-load routine: bl to our hook
POOL_WORDS, POOL_OLD = (0x6000443C, 0x601017AC), 0x6010D760
HOOK = 0x60110000
CLIPS = 0x60111000
STRUCT = 0x6006A50C
PUSH = 0x10                        # the kit-load hook pushes 4 registers
STOCK_SIZE = 0x10662C

# kind 'n2': 2-byte `ldr rt,[pc,..]` -> `ldr rt,[r0,#off]`; 'w4': `ldr.w ip,[pc,..]` -> `ldr.w ip,[r0,#off]`;
# 'wlr': `ldr.w lr,[pc,..]` (CH+OH) -> `ldr.w lr,[r0,#off]` and the limit movw ip,#0x203E raised
# nw = clip length in words, slot = bytes per clip slot, pcm = tone index of the sample tone, stockn = stock tones
INSTR = [
    dict(n='LT', stockn=9, pcm=3, nw=0x400D, slot=0x8100, clamp=0x60007420, kind='n2', fn2=0x601058FC, old='8e4f', reg=7,
         off=0x70, stock=0x600725F2, sp=0x0C, cnt=0x600614D8, cnt_old=8),
    dict(n='MT', stockn=9, pcm=3, nw=0x400D, slot=0x8100, clamp=0x60007892, kind='n2', fn2=0x60105926, old='854e', reg=6,
         off=0x74, stock=0x6007A60C, sp=0x10, cnt=0x600614DC, cnt_old=8),
    dict(n='HT', stockn=9, pcm=3, nw=0x400D, slot=0x8100, clamp=0x60007D1E, kind='n2', fn2=0x60105952, old='7b4e', reg=6,
         off=0x78, stock=0x60082626, sp=0x14, cnt=0x600614E0, cnt_old=8),
    dict(n='RS', stockn=5, pcm=3, nw=0x100D, slot=0x2100, clamp=0x600081AE, kind='w4', fn2=0x60105984, old='dff8c0c1', reg=12,
         off=0x08, stock=0x6008A640, sp=0x18, cnt=0x600614E4, cnt_old=4),
    dict(n='CC', stockn=6, pcm=2, nw=0x8000, slot=0x10100, clamp=0x60008CD6, kind='n2', fn2=0x60105A48, old='424e', reg=6,
         off=0x04, stock=0x6009678A, sp=0x24, cnt=0x600614F4, cnt_old=5),
    dict(n='RC', stockn=8, pcm=2, nw=0x8000, slot=0x10100, clamp=0x6000901A, kind='n2', fn2=0x60105A82, old='354c', reg=4,
         off=0x00, stock=0x600A678A, sp=0x28, cnt=0x600614F8, cnt_old=7),
    dict(n='CH', stockn=5, pcm=2, nw=0x8000, slot=0x10100, clamp=0x60008504, kind='wlr', fn2=0x601059D2, old='dff87ce1', reg=14,
         off=0x7C, stock=0x6009270C, sp=0x1C, cnt=0x600614EC, cnt_old=4, shared=True, limsite=0x601059D8),
    dict(n='OH', stockn=5, pcm=2, nw=0x8000, slot=0x10100, clamp=0x60008918, kind=None, fn2=None, old='', reg=14,
         off=0x7C, stock=0x6009270C, sp=0x20, cnt=0x600614F0, cnt_old=4, shared=True),
]
CLAMP_OLD = {'LT': 9, 'MT': 9, 'HT': 9, 'RS': 5, 'CC': 6, 'RC': 9, 'CH': 5, 'OH': 5}   # `cmp r4,#N` in each live tone function
CHIP2 = tuple(i['n'] for i in INSTR)
RC_CHECK = 0x6000901A              # RC: `cmp r4,#9` lets index 8 through, the RC tables have 8 entries and a null word


def asm_sel(i):
    s = (".syntax unified\n.thumb\n.text\n.thumb_func\nsel:\n    push    {r0, r1}\n")
    for k, (idx, addr) in enumerate(zip(i['rep_idx'], i['slots'][i['nadd']:])):
        s += (f"    cmp     r4, #{idx}\n    bne     rp{k}\n    ldr     r0, =0x{addr:08X}\n    ldr     r1, =0x{i['cell']:08X}\n"
              f"    str     r0, [r1]\n    movs    r4, #{i['pcm']}\n    pop     {{r0, r1}}\n    bx      lr\nrp{k}:\n")
    s += f"    cmp     r4, #{i['stockn']}\n    blo     stock\n"
    if i['nadd']:
        s += (f"    subs    r0, r4, #{i['lo']}\n    cmp     r0, #{i['nadd']}\n    bhs     bad\n    ldr     r1, =0x{i['slot']:X}\n"
              f"    muls    r0, r1, r0\n    ldr     r1, =0x{i['slots'][0]:08X}\n    adds    r0, r0, r1\n"
              f"    ldr     r1, =0x{i['cell']:08X}\n    str     r0, [r1]\n    movs    r4, #{i['pcm']}\n"
              f"    pop     {{r0, r1}}\n    bx      lr\n")
    guard = f"    cmp     r4, #{i['pcm']}\n    bne     done\n" if i.get('shared') else ''
    s += (f"bad:\n    movs    r4, #0\nstock:\n{guard}    ldr     r0, =0x{i['stock']:08X}\n    ldr     r1, =0x{i['cell']:08X}\n"
          f"    str     r0, [r1]\ndone:\n    pop     {{r0, r1}}\n    bx      lr\n    .ltorg\n")
    return s


def asm_hook(ins, plain=()):
    """Kit-load hook: run the selector of each voice in `ins`; only check the range of the voices in `plain`."""
    body = ''
    for i in ins:
        body += (f"    ldr     r4, [sp, #0x{i['sp'] + PUSH:X}]\n    ldr     r0, =0x{i['sel'] | 1:08X}\n    blx     r0\n"
                 f"    str     r4, [sp, #0x{i['sp'] + PUSH:X}]\n")
    for k, i in enumerate(plain):
        body += (f"    ldr     r4, [sp, #0x{i['sp'] + PUSH:X}]\n    cmp     r4, #{i['stockn']}\n    blo     ok{k}\n"
                 f"    movs    r4, #0\n    str     r4, [sp, #0x{i['sp'] + PUSH:X}]\nok{k}:\n")
    return (".syntax unified\n.thumb\n.text\n.thumb_func\nhook:\n    push    {r2, r3, r4, lr}\n" + body +
            "    pop     {r2, r3, r4, lr}\n    ldr     r0, =0x601081E0\n    bx      lr\n    .ltorg\n")


def model(i, idx):
    """What the selector must do for tone `idx`: (new tone idx, value written to the cell or None)."""
    reps = dict(zip(i['rep_idx'], i['slots'][i['nadd']:]))
    sh = i.get('shared')
    if idx in reps:
        return i['pcm'], reps[idx]
    if idx < i['stockn']:
        return idx, (i['stock'] if (not sh or idx == i['pcm']) else None)
    if i['nadd'] and i['lo'] <= idx < i['lo'] + i['nadd']:
        return i['pcm'], i['slots'][idx - i['lo']]
    return 0, (None if sh else i['stock'])


def selftest(ins, codes, chook, plain=()):
    try:
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS
        from unicorn.arm_const import (UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R4, UC_ARM_REG_R0, UC_ARM_REG_R2,
                                       UC_ARM_REG_R3)
    except ImportError:
        print('  (self-test skipped: pip install unicorn)')
        return
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    mu.mem_map(0x60110000, 0x1000)
    mu.mem_map(0x6006A000, 0x1000)
    mu.mem_map(0x20000000, 0x10000)
    mu.mem_write(HOOK, chook)
    for i, c in zip(ins, codes):
        mu.mem_write(i['sel'], c)
    END = 0x60110F00
    mu.mem_write(END & ~1, b'\x70\x47')
    rd = lambda a: struct.unpack('<I', bytes(mu.mem_read(a, 4)))[0]
    init = {}

    def clear():
        for i in ins:
            init[i['cell']] = 0xDEAD0000 + i['sp']
            mu.mem_write(i['cell'], struct.pack('<I', init[i['cell']]))

    for i in ins:
        for idx in range(0, 18):
            clear()
            mu.reg_write(UC_ARM_REG_SP, 0x20008000)
            mu.reg_write(UC_ARM_REG_LR, END | 1)
            mu.reg_write(UC_ARM_REG_R0, 0x11111111)
            mu.reg_write(UC_ARM_REG_R4, idx)
            mu.emu_start(i['sel'] | 1, END, count=2000)
            ni, cell = model(i, idx)
            assert mu.reg_read(UC_ARM_REG_R4) == ni and mu.reg_read(UC_ARM_REG_R0) == 0x11111111, (i['n'], idx)
            assert rd(i['cell']) == (init[i['cell']] if cell is None else cell), (i['n'], idx, hex(rd(i['cell'])))
            for o in ins:
                if o['cell'] != i['cell']:
                    assert rd(o['cell']) == init[o['cell']]
    clear()                                              # the kit-load hook, all selectors in table order
    mu.reg_write(UC_ARM_REG_SP, 0x20008000)
    mu.reg_write(UC_ARM_REG_LR, END | 1)
    vals = {i['n']: ((i['lo'] if i['nadd'] else 0) if k % 2 == 0 else 1) for k, i in enumerate(ins)}
    for i in ins:
        mu.mem_write(0x20008000 + i['sp'], struct.pack('<I', vals[i['n']]))
    for r in (UC_ARM_REG_R0, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4):
        mu.reg_write(r, 0x22222222)
    mu.emu_start(HOOK | 1, END, count=8000)
    exp = dict(init)
    for i in ins:
        ni, cell = model(i, vals[i['n']])
        if cell is not None:
            exp[i['cell']] = cell
        assert struct.unpack('<I', bytes(mu.mem_read(0x20008000 + i['sp'], 4)))[0] == ni, i['n']
    for i in ins:
        assert rd(i['cell']) == exp[i['cell']], i['n']
    assert mu.reg_read(UC_ARM_REG_R0) == 0x601081E0 and mu.reg_read(UC_ARM_REG_R4) == 0x22222222
    assert mu.reg_read(UC_ARM_REG_R2) == 0x22222222 and mu.reg_read(UC_ARM_REG_R3) == 0x22222222
    assert mu.reg_read(UC_ARM_REG_SP) == 0x20008000
    for idx in range(16):                                # voices without samples: every number a kit can hold
        clear()
        mu.reg_write(UC_ARM_REG_SP, 0x20008000)
        mu.reg_write(UC_ARM_REG_LR, END | 1)
        for i in list(ins) + list(plain):
            mu.mem_write(0x20008000 + i['sp'], struct.pack('<I', idx))
        mu.emu_start(HOOK | 1, END, count=8000)
        for i in ins:
            assert rd(0x20008000 + i['sp']) == model(i, idx)[0] < i['stockn'], (i['n'], idx)
        for i in plain:
            assert rd(0x20008000 + i['sp']) == (idx if idx < i['stockn'] else 0), (i['n'], idx)
        assert mu.reg_read(UC_ARM_REG_SP) == 0x20008000
    print('  chip 2 self-test: OK (selectors + kit-load hook)')


def build(app_a, app_b, cfg, log=print, run_selftest=True):
    """cfg: {voice: VoiceSamples}.  Returns (app_a, app_b); tone counts live in app_a, the voices in app_b."""
    ins, nxt, grp = [], CLIPS, None
    for t in INSTR:
        vs = cfg.get(t['n'])
        if not vs:
            continue
        i = dict(t, vs=vs, cell=STRUCT + t['off'], nadd=vs.n, lo=vs.first if vs.n else t['stockn'],
                 rep_idx=vs.rep_idx, files=vs.clips)
        nclip = len(i['files'])
        if i.get('shared'):
            if grp is None:                       # CH and OH: padded stock wave and clips are allocated once
                grp = dict(stock=nxt)
                nxt += 2 * i['nw']
                grp['slots'] = [nxt + j * i['slot'] for j in range(nclip)]
                nxt += nclip * i['slot']
            i['stock'], i['slots'] = grp['stock'], grp['slots']
        else:
            i['slots'] = [nxt + j * i['slot'] for j in range(nclip)]
            nxt += nclip * i['slot']
        ins.append(i)
    plain = [t for t in INSTR if t['n'] not in cfg]
    assert len(app_b) == STOCK_SIZE, 'not the stock app_b image'
    for k, i in enumerate(ins):
        i['sel'] = HOOK + 0x100 * (k + 1)
    assert HOOK + 0x100 * (len(ins) + 1) <= CLIPS
    img_end = (nxt + 0xFFF) & ~0xFFF
    pool_new = img_end + 0x1000
    codes = [thumb.assemble(asm_sel(i)) for i in ins]
    chook = thumb.assemble(asm_hook(ins, plain))
    assert max(map(len, codes + [chook])) <= 0x100
    if run_selftest:
        selftest(ins, codes, chook, plain)

    a = bytearray(app_a)
    for i in ins:
        if i['nadd']:                             # tone count word (last selectable tone index) lives in app_a
            old, = struct.unpack_from('<I', a, i['cnt'] - B)
            assert old == i['cnt_old'], (i['n'], old)
            struct.pack_into('<I', a, i['cnt'] - B, i['lo'] + i['nadd'] - 1)
    b = bytearray(app_b)
    assert bytes(b[SITE - B:SITE - B + 4]) == bytes.fromhex('a6484038')
    b.extend(b'\0' * (img_end - B - len(b)))
    for pw in POOL_WORDS:
        assert struct.unpack_from('<I', b, pw - B)[0] == POOL_OLD
        struct.pack_into('<I', b, pw - B, pool_new)
    if 'RC' not in cfg:
        assert bytes(b[RC_CHECK - B:RC_CHECK - B + 2]) == bytes.fromhex('092c')
        b[RC_CHECK - B:RC_CHECK - B + 2] = bytes.fromhex('082c')
    stock_done = set()
    for i, c in zip(ins, codes):
        cell = i['cell']
        if i.get('shared'):
            if i['stock'] not in stock_done:
                raw = bytes(b[0x6009270C - B:0x6009270C - B + 2 * 0x203F])
                assert raw[-2:] == b'\0\0'
                b[i['stock'] - B:i['stock'] - B + 2 * i['nw']] = raw + b'\0' * (2 * i['nw'] - len(raw))
                stock_done.add(i['stock'])
        else:
            assert not any(b[cell - B:cell - B + 4]), i['n']
        struct.pack_into('<I', b, cell - B, i['stock'])                       # initial value = stock wave
        fn = i['fn2']
        if fn is not None:
            assert bytes(b[fn - B:fn - B + len(i['old']) // 2]) == bytes.fromhex(i['old']), i['n']
        if i['kind'] == 'n2':
            assert i['off'] <= 0x7C
            b[fn - B:fn - B + 2] = struct.pack('<H', 0x6800 | (i['off'] // 4 << 6) | i['reg'])
        elif i['kind'] == 'w4':
            b[fn - B:fn - B + 4] = struct.pack('<HH', 0xF8D0, (12 << 12) | i['off'])      # ldr.w ip,[r0,#off]
        elif i['kind'] == 'wlr':                                              # ldr.w lr,[r0,#off], limit -> nw-1
            b[fn - B:fn - B + 4] = struct.pack('<HH', 0xF8D0, (14 << 12) | i['off'])
            assert bytes(b[i['limsite'] - B:i['limsite'] - B + 4]) == thumb.enc_movw(12, 0x203E)
            b[i['limsite'] - B:i['limsite'] - B + 4] = thumb.enc_movw(12, i['nw'] - 1)
        cl = i['clamp']
        assert bytes(b[cl - B:cl - B + 6]) == struct.pack('<HHH', 0x2C00 | CLAMP_OLD[i['n']], 0xD300, 0x2400), i['n']
        b[cl - B:cl - B + 4] = thumb.enc_bl(cl, i['sel'])
        b[cl - B + 4:cl - B + 6] = bytes.fromhex('00bf')
        b[i['sel'] - B:i['sel'] - B + len(c)] = c
        if i.get('shared') and i['n'] == 'OH':
            continue                                                          # clips are written with CH
        for k, va in enumerate(i['slots']):
            data = audio.clip(i['files'][k], i['nw'], log)
            assert len(data) == i['nw'] * 2 <= i['slot']
            b[va - B:va - B + len(data)] = data
            kind = ('new pad %d' % (i['lo'] + 1 + k)) if k < i['nadd'] else 'replaces pad %d' % (i['rep_idx'][k - i['nadd']] + 1)
            log('  %s %s: %s' % ('CH+OH' if i.get('shared') else i['n'], kind, i['files'][k].split('/')[-1]))
    b[HOOK - B:HOOK - B + len(chook)] = chook
    b[SITE - B:SITE - B + 4] = thumb.enc_bl(SITE, HOOK)
    return bytes(a), bytes(b)
