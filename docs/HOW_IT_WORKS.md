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
2. **Longer waves.** The length limit (a `movw`) is raised to the clip length (0x400D words for the toms, 0x8000 for
   cymbals and BD/SD ...). The stock wave is copied, zero padded to that length, into the extended image and the cell
   initially points at the copy, so stock sounds are exactly as before. Neighbouring waves that shared a limit
   register (SD wave B, one wave of voice 2) are moved to padded copies too.
3. **A tone selector** (a few instructions per voice) maps the tone number: replaced or new tone -> cell = clip address and
   tone = the voice's sample tone; stock tone -> cell = stock copy; tone in the gap before the first new one -> tone 1.
4. **Two call sites feed it.**
   * Chip 1: the parameter getter (`0x6000F844`, called from three sites) and the tone callback table (`0x6007F2FC`+12 per voice)
     are wrapped; the wrappers call the selector with the tone number and pass the mapped number on.
   * Chip 2: each voice's live tone-change function has `cmp r4,#N; blo; movs r4,#0` (the clamp) replaced by
     `bl selector; nop`, and the kit-load routine (`0x60006E7A`) calls a hook that runs every selector on the tone
     numbers read from the kit.
5. **Tone count words** (in `app_a`, `0x600614D0 + 4*voice`) are raised to the last new tone so the front panel can reach it.
6. **Memory.** The new code, stock copies and clips sit in the image above the stock end. The RTOS pool start word
   (`0x600104A8` on chip 1, `0x6000443C` and `0x601017AC` on chip 2) moves above them.

CH and OH read one wave base in one instruction (with separate counters), so they get one cell, one stock copy and one clip
list; their selector writes the stock pointer only for the sample tone, so a hat on a synthesised tone never undoes the other
hat's clip.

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
