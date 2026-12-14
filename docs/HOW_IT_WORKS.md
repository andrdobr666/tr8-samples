# How it works

The TR-8 has two sound processors ("chips"), each running its own program image of the update file
(`Appli#1` = chip 1, `Appli#2` = chip 2). Both images are LZSS-compressed in the container
(see [`tr8/container.py`](../tr8/container.py)) and load at `0x60000000` in SDRAM. The tool decompresses them, patches
them, recompresses them and fixes the module headers (size and byte sum). The boot loader, the updater and the saved
settings area are never written.

## Where the sounds are played

| Chip | Voices | Wave server |
|---|---|---|
| 1 (`app_a`) | BD, SD, HC | function at `0x6012F774`, three voices with counters at `[0x600910E0]+0/4/8` |
| 2 (`app_b`) | LT, MT, HT, RS, CH, OH, CC, RC | function at `0x601058D2`, voice state at `0x6006A50C` (one counter per voice) |

Each voice has one **sample tone** among its stock tones: the TR-8 plays the other tones from its sound models and
this one tone from a PCM wave in the program image (BD tone 4, SD tone 3, LT/MT/HT/RS tone 4, CH/OH/CC/RC tone 3, HC tone 4;
found with square-wave "beep" builds). The wave server reads the 16-bit words of that wave (8-bit value in the high
byte) at the voice's playback counter and stops at a length limit.

## The change, per voice

1. **Wave base from a cell.** The instruction that loads the wave base from a literal pool word now loads it from a
   *cell* (a word that nobody else uses): on chip 2 a spare word of the voice state struct, on chip 1 the first word of the
   old BD/SD wave or a spare word of the voice struct (HC).
2. **Longer waves.** Where the stock limit is short (BD, SD, HC, CH/OH), the length limit (a `movw`) is raised to
   the clip length. LT, MT, HT, RS, CC and RC keep their stock limit. The stock wave is copied, zero padded to that length, into the extended image and the cell
   initially points at the copy, so stock sounds are exactly as before. Neighbouring waves that shared a limit
   register (SD wave B, one wave of voice 2) are moved to padded copies too.
3. **A tone selector** (a few instructions per voice) maps the tone number: replaced or new tone -> cell = clip address and
   tone = the voice's sample tone; stock tone -> cell = stock copy; tone in the gap before the first new one -> tone 1.
4. **Two call sites feed it.**
   * Chip 1: the parameter getter (`0x6000F844`, called from four sites: the kit load of BD, SD and HC, and a generic reader) and the tone callback table (`0x6007F2FC`+12 per voice)
     are wrapped; the wrappers call the selector with the tone number and pass the mapped number on.
   * Chip 2: each voice's live tone-change function has `cmp r4,#N; blo; movs r4,#0` (the clamp) replaced by
     `bl selector; nop`, and the kit-load routine (`0x60006E7A`) calls a hook that runs every selector on the tone
     numbers read from the kit.
   * The same hook checks the range of the chip 2 voices that have no samples (see "Saved tone numbers").
5. **Tone count words** (in `app_a`, `0x600614D0 + 4*voice`) are raised to the last new tone so the front panel can reach it.
6. **Memory.** The new code, stock copies and clips sit in the image above the stock end. The RTOS pool start word
   (`0x600104A8` on chip 1, `0x6000443C` and `0x601017AC` on chip 2) moves above them.

CH and OH read one wave base in one instruction (with separate counters), so they get one cell, one stock copy and one clip
list; their selector writes the stock pointer only for the sample tone, so a hat on a synthesised tone never undoes the other
hat's clip.

## Saved tone numbers: what the stock firmware does with them

Read in the disassembly, not yet checked on a unit. A kit can hold any tone number from 1 to 16 (index 0 to 15): the
parameter table accepts that whole range, and the tone count only limits what the front panel can select.

| Where | Stock behaviour with a number above the stock count |
|---|---|
| Chip 2, kit load (`0x60006E7A` to `0x60006FB0`) | **No range check.** The number is used directly as an index in two pointer tables per voice. For example LT 10 reads the next table, and RC 9 reads a null word |
| Chip 2, live tone change | Checked (the clamp that the selectors replace), but RC accepts 9 although its tables have 8 entries |
| Chip 1, BD and SD | Checked: the tables have 11 and 8 entries, and the checks agree |
| Chip 1, HC | Checked against 9, but the tables have 7 entries followed by two null words: HC 8 and 9 read null |

This is a good candidate for the "buttons dead" failure after a return to the stock firmware. The link between the
two is **not proven**: nobody has yet reproduced the failure with one known tone number in a kit.

So every build now checks the saved number for all voices, with or without samples. `tr8samples.py rescue` builds the
stock firmware with only these checks. It is meant to start a unit whose kits hold such numbers without a wipe. The
checks do not change the saved kits: select stock tones and save the kits again before you go back to the stock file.

How to prove it on a unit (back up first): with a samples build, save one kit with RC on tone 9 and all other voices on
stock tones; flash the stock file; see if it starts; then flash the rescue build.

## Leads for later versions

Also read in the code, not tried on a unit:

* **More than 8 bits.** Both wave servers read a whole 16-bit word (`ldrh`), shift it left by 16 and write it out;
  nothing masks the low byte. It is 0 in the stock BD and LT waves. Filling it may give more than 8 bits of resolution.
  Such clips compress less well, so fewer fit in flash.
* **Tones 13 to 16.** A kit can already store them, so `MAX_PAD` could go to 16 without a change of the parameter table.
* **Three more BD models.** The BD tables and checks have 11 entries, but only 8 tones can be selected. Entries 9 to 11
  are valid pointers (`0x60087E70`, `0x6008A9CC`, `0x6008B014`). What they sound like is not known.
* **Chip 1 space.** The nine 64 KB BD/SD slots are always reserved, even when they are empty. Allocating them on demand,
  as chip 2 does, would leave room for more clips.

## Things that went wrong on the way (so you do not repeat them)

* Code or data placed inside the program's zero-fill ranges is erased at start-up; everything lives above them.
* **Never write at run time into the fast-code copy (ITCM) of the program**: the unit froze. Pointers live in data words.
* The saved settings can end up with tone numbers the stock firmware cannot start with; see the README.
* The chip 1 image is kept at or below `0x340000` bytes here (images up to `0x32C000` bytes ran on the unit; bigger ones were
  not tried on a healthy unit).

## Files

| File | |
|---|---|
| `tr8samples.py` | command line |
| `tr8/container.py`, `lzss.py` | update file: parse, check, recompress, verify |
| `tr8/voices.py` | stock tone counts, the `SAMPLES` naming rules |
| `tr8/chip1.py`, `chip2.py` | the patches (addresses are for v1.61 only; each is asserted before it is written) |
| `tr8/audio.py` | WAV to device format |
| `tr8/thumb.py` | assembling with clang, `BL` / `MOVW` encoders |
| `tr8/userarea.py` | wipe / restore the saved-settings area |
