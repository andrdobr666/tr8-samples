# What was tested

Hardware: one TR-8 with system program v1.61 and the 7X7 expansion installed. Tags: **[unit]** heard/seen on the
TR-8, **[emu]** the generated code ran correctly on an emulated CPU against a model of what it must do (every build runs
this check), **[open]** built but not reported back from the unit yet.

| Feature | State |
|---|---|
| New tones directly above the stock count on BD (9 to 11), SD (9, 10), LT, MT, HT (10 to 12), RS (6, 7), CC (7, 8), RC (9), HC (8, 9), CH/OH (6, 7); stock tones unchanged | [unit] (earlier builds of the same code; the tool reproduces the HC/CC/RC/CH/OH test firmware byte for byte) |
| Replacing a stock tone: BD tone 2 | [unit] |
| Gap tones (between the stock count and the first new tone) play stock tone 1; the set in `SAMPLES/` (tones 10 and 11 on every voice) | [open] |
| Replacing a stock tone on SD, LT, MT, HT, RS, CH/OH, CC, RC, HC | [emu] |
| CH and OH sharing one list (pad N plays the same sample on both) | [unit] |
| Saved tone numbers above the stock count are replaced by tone 1 at kit load, on voices without samples; the `rescue` build | [emu] for chip 2, [open] for chip 1 (HC) and on the unit |
| HC: the selector also runs at kit load | [emu] for the wrapper, [open] on the unit |
| Tone numbers above 12 | not allowed (not tried) |

Not tried: other firmware versions, a TR-8 without the 7X7, combining with other patches.

Known hazards seen on the test unit: see "Safety" in the main README (saved settings that contain tone numbers the stock
firmware cannot start with).
