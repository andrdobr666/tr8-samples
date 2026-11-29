# SAMPLES

One folder per instrument. Files are named `<pad>_<name>.wav`, where `<pad>` is the tone (pad) number on the
TR-8 display. This test set has two sounds per instrument, numbered 10 and 11, so every instrument has them on
tones 10 and 11. They are sounds from the Roland R-8 (the file names are the R-8's wave names); see [NOTICE.md](NOTICE.md).

Rules (details in the main README):

* a number above the stock count of the instrument = a new tone; up to the stock count = replaces that stock tone
* new numbers must be consecutive (10, 11, 12 ...); numbers in between play stock tone 1
* CH and OH share one list: use `SAMPLES/CH` (`SAMPLES/OH` is only read if `SAMPLES/CH` has no WAV files)
* any WAV (PCM, any rate, mono or stereo) works; it is converted to 44.1 kHz mono 8-bit and cut to the instrument's limit
