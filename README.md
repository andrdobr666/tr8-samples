# tr8-samples

Play **your own WAV files** from extra tone numbers of the Roland TR-8. Put a file named `10_kick.wav` into
`SAMPLES/BD/` and the BD instrument gets a tone 10 that plays it. A file can also *replace* a stock tone. Every
voice works the same way (BD, SD, LT, MT, HT, RS, CH/OH, CC, RC, HC), the stock tones are not touched, and kits
can use the new tones like any other.

The tool reads Roland's official update file (system program v1.61) and writes a modified copy that the
TR-8's own updater accepts. This repository contains **no Roland code or data**; you download the update from
Roland.

> Not affiliated with or endorsed by Roland. Flashing modified firmware is at your own risk. Read
> [Safety](#safety-read-this-first) before you flash. The update never rewrites the boot loader or the updater,
> so the original firmware can always be flashed again, except after a power cut during the flash.

## How it looks

```
SAMPLES/
  BD/10_thump.wav        -> BD tone 10 plays thump.wav
  BD/11_punch.wav        -> BD tone 11
  SD/2_rimshot.wav       -> SD tone 2 is replaced by rimshot.wav (the stock tone 2 is gone)
  LT/10_floor_tom.wav    -> LT tone 10
  CH/10_hat_closed.wav   -> CH tone 10 AND OH tone 10 (the two hats share their samples)
  HC/10_clap.wav ...
```

The repository ships a ready test set with two sounds per instrument, numbered 10 and 11 ([`SAMPLES/`](SAMPLES/)).
They come from the Roland R-8 and are not covered by the MIT license, see [`SAMPLES/NOTICE.md`](SAMPLES/NOTICE.md).

## Requirements

* Python 3.9+ with `numpy` (`pip install -r requirements.txt`)
* `clang` (assembles about 100 bytes of ARM code per voice; macOS: `xcode-select --install`, Linux: `apt install clang`)
* Roland's **TR-8 system program v1.61**: download it from the
  [Roland support page](https://www.roland.com/us/support/by_product/tr-8/updates_drivers/9d8e26ad-8810-479e-84d7-13d3f1362497/)
  and unzip it (`tr8_sys_v161/TR8_UPD.BIN`). The tool refuses any other file.
* Optional: `pip install unicorn` runs every generated routine on an emulated CPU while building (recommended).
* A TR-8 with the AC adaptor, a USB cable, and a back-up of your kits and patterns (see Safety).

## Quick start

```sh
pip install -r requirements.txt
python3 tr8samples.py list                                  # what will happen, from the SAMPLES folders
python3 tr8samples.py build tr8_sys_v161/TR8_UPD.BIN -o TR8_UPD_samples.BIN
```

Then flash `TR8_UPD_samples.BIN` the same way as Roland's own update (rename it to `TR8_UPD.BIN` on the TR-8 drive):

1. Back up kits and patterns with the TR-8 USB backup.
2. Hold step button **[1]** and switch on the power. BD to RC flash.
3. Connect USB. A drive named **TR-8** appears. Copy the file to its root as `TR8_UPD.BIN` (nothing else).
4. Eject the drive and unplug USB. Press step button **[2]**. Wait until BD to RC and steps 1 to 16 all flash.
5. Switch the power off and on. Pick an instrument and select its tone number 10 the way you select any stock tone
   (the tone numbers now go up to your highest new number), then play.

Official procedure and what to check: Roland's update page, or
[tr8-re's UPDATE.md](https://github.com/yo1frenchtoast/tr8-re/blob/main/docs/UPDATE.md).

## Your own samples

Make a folder per instrument under `SAMPLES/` (or point to another folder with `-s`). Name each file
`<pad>_<anything>.wav`. `<pad>` is the tone number the TR-8 shows. Any PCM WAV works (8/16/24/32-bit, any
sample rate, mono or stereo): it is converted to 44.1 kHz mono 8-bit, the loudest peak is normalised, long
files are cut with a short fade-out and short files are padded with silence.

| Rule | Example |
|---|---|
| A number **above** the stock tone count adds a new tone | `LT/10_x.wav`: LT has 9 stock tones, so this is new |
| A number **up to** the stock count **replaces** that stock tone | `LT/2_x.wav`: LT tone 2 plays x |
| New numbers must be **consecutive** | `10_`, `11_`, `12_` (not `10_`, `12_`) |
| Tones between the stock count and the first new one play **stock tone 1** | RS has 5 stock tones: starting at `10_` makes RS 6 to 9 play tone 1 |
| **CH and OH share one list.** Use `SAMPLES/CH`; every file counts for both hats | `CH/10_x.wav` is tone 10 on CH and on OH |
| The highest tone number is **12** | `12_x.wav` is the last |

Limits per instrument (stock tones / clip length / most samples, new and replacing together):

| Voice | Stock tones | Clip length | Most samples |
|---|---|---|---|
| BD | 8 (the 8th is a 7X7 model) | 0.74 s | 3 |
| SD | 8 (7 and 8 are 7X7 models) | 0.74 s | 2 |
| LT, MT, HT | 9 | 0.37 s | memory |
| RS | 5 | 0.09 s | memory |
| CH + OH (shared) | 5 | 0.74 s | memory |
| CC | 6 | 0.74 s | memory |
| RC | 8 | 0.74 s | memory |
| HC | 7 | 0.37 s | 4 |

"Memory" means flash: the second processor's program has about 1.4 MB. The build tells you if everything does
not fit; use fewer or shorter files. Samples are 8-bit quality (that is the TR-8's wave format).
The clip length is what the voice's player reads; longer files are cut.

## Safety (read this first)

* **Back up first.** Use the TR-8 USB backup for kits and patterns. The saved settings (kits, patterns, setup and the
  7X7 flag) live in a flash area that Roland's update does not write, so a normal flash keeps them.
* **Do not save kits or patterns with a new or replaced tone selected while a samples build is installed**, and put
  every instrument back on a stock tone before you switch the power off. Tone numbers beyond the stock count
  stored in the saved settings can make the **stock** firmware fail to start. We saw this twice on the test unit
  (buttons dead, sequence running); it is the likely cause, not proven. The stock code supports it: it does not check
  these numbers when it loads a kit ([details](docs/HOW_IT_WORKS.md#saved-tone-numbers-what-the-stock-firmware-does-with-them)).
* **Flash stock again for normal use**: samples builds are for sound design, a kit that uses sample tones does not
  work on a stock unit.
* **Recovery.** Step **[1]** at power-on always reaches the updater, even with a modified firmware (the boot loader
  checks the button before it loads the application). Flash Roland's original `TR8_UPD.BIN` again. If the unit
  still starts badly (buttons dead), try the rescue build first. It keeps your kits, patterns and the 7X7. It is the stock
  firmware plus a range check on the saved tone numbers (checked in emulation only, not yet tried on a unit in this state):

  ```sh
  python3 tr8samples.py rescue TR8_UPD.BIN -o TR8_UPD_rescue.BIN
  ```

  If it starts, select stock tones, save the kits, then flash Roland's file. If it does not, the saved settings are damaged: restore a raw dump of that area from your own unit,
  or wipe it, which **removes all kits and patterns and the 7X7**:

  ```sh
  python3 tr8samples.py userarea wipe    TR8_UPD.BIN -o TR8_UPD_wipe.BIN
  python3 tr8samples.py userarea restore TR8_UPD.BIN my_userarea_dump.BIN -o TR8_UPD_restore.BIN
  ```

  Flash the result as usual. (This tool cannot create a dump; one exists only if you made it earlier.)
  Afterwards restore kits and patterns from the USB backup.
* Do not cut the power while the updater writes.

## Compatibility

* Roland system program **v1.61** only. Tested on a TR-8 with the 7X7 expansion installed.
* It changes the same two program images as the patches of
  [tr8-re](https://github.com/yo1frenchtoast/tr8-re) (motion, per-instrument length, bar chain), and cannot be
  combined with them.

## What was verified on a real TR-8

See [docs/VERIFIED.md](docs/VERIFIED.md). The design is described in [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

## Tests

```sh
pip install -r requirements-dev.txt
python3 -m unittest discover tests                        # no Roland file needed
TR8_STOCK=tr8_sys_v161/TR8_UPD.BIN python3 -m unittest discover tests   # builds firmware, runs the emulator checks
```

## License

MIT, see [LICENSE](LICENSE), for the code. The sounds in `SAMPLES/` are Roland R-8 sounds and are not part of that license
([`SAMPLES/NOTICE.md`](SAMPLES/NOTICE.md)). Roland, TR-8, R-8 and 7X7 are trademarks of Roland Corporation.
