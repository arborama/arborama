# Run log of the calibration study

Events during the registered runs that a reader should know of. Settings and rules are in the [pre-registration](PREREGISTRATION.md), [amendment A0](A0.md) and [A0_DECISIONS.md](A0_DECISIONS.md). Nothing here changes them.
Times are New Zealand time.

## 23 December 2026: the check that accepts a flight was corrected after the confirmatory flights had begun

The 400 confirmatory trees have been flown since 21:52, first with the code of f4f58c0. Sets started after 22:16 use 2f72899. The simulation code (`study/helios`) and the presets are the same in both. The first set, LINZ-mid with F1 leaves, ended with two trees flagged.

**What the check did.** `study/run_virtual.py` compares each finished flight with the filed preset before accepting it. It is a safeguard of ours, not part of the registered text. From 9bce658 (20:18) it compared the returns per
square metre with the preset's target and accepted 0.8 to 1.25 times the target (0.8 to 1.6 for Bavaria-like, whose target counts first returns only).

**Why that was wrong.** A pulse that passes through many leaves gives more returns. Tree 446, the one with the most leaves of all 460 (628,934), gave 19.1 returns per square metre against a target of 15 and was flagged. Its pulses were at
1.013 times the filed rate, within the range of the others (0.978 to 1.033).

**What the check does now.** From 2f72899 (22:16) it compares pulses, not returns, with the rate that the preset's height, speed and strips give over the plane, and accepts 0.95 to 1.05 times that rate. These limits were set after
tree 446's pulse rate and those of the other flights had been seen. An independent reader found that a flight with 10% too much speed or height is always refused, and that errors up to about 3 to 7% can pass. The comparison of settings and tree is unchanged.

**What it touched.** Tree 446 under LINZ-mid with F1 leaves. Its cloud is the one flown first and was not flown again. The new check was run at 22:17 over every flight accepted or flagged until then, 1,193 in all:

| Group | Flights | New check refuses | Old check refuses |
|---|---|---|---|
| Development, all 13 sets | 750 | 0 | 0 |
| Confirmatory, LINZ-mid F1 | 399 | 0 | 1 (tree 446) |
| Confirmatory, LINZ-mid F2, until then | 44 | 0 | 0 |

Their pulse rates lie between 0.978 and 1.033 times the filed ones.

**What did not change.** No setting, tree, seed, cloud or score. No confirmatory tree had been built, so no confirmatory score existed. Scores of the development trees had been opened.

**The second flagged tree,** 2023-01-12_55_53_54_000030, was stopped by the server, which ran out of memory with fifteen simulations at once. That simulation held over 13 GB. It has no cloud from that attempt. A second pass flies every missing tree two at
a time with the same settings and seeds. No tree is built until all 6,200 confirmatory clouds are there.

## 24 December 2026: the same check corrected a second time

**What happened.** The check of 2f72899 refused seven trees under LINZ-low, the same seven with F1, F2 and no leaves: 1016, 264a, 901, 1532b, 640b, 2023-01-13_74_000142 and 2023-01-16_44_000003. Their pulses were 5 to 13% above the rate it
expected. It was found at 00:25.

**Why the check was wrong.** It took a strip's pulses to be spread evenly across the swath. They are not. HELIOS++ moves an oscillating mirror by equal angles, so pulses thin out towards the side, and slows it over the last 50 pulses before each turn, so
they crowd together at the very edge (`OscillatingMirrorBeamDeflector.cpp`, version 2.2.2). LINZ-low is the only preset with such a mirror. Each of the seven trees has one strip 1,290 to 1,298 m to its side, and the swath's edge is at 1,330 m. The place of the
strips is drawn as filed, and such places belong to that draw.
Two more trees with a strip that far out, 1859 and 2023-01-16_43_000024, came to 1.042 and 1.047 and had passed.

**What the check does now.** It works out from the filed height, angle, pulse rate, scan rate and mirror how many pulses each strip should put on the plane. The limits stay at 0.95 to 1.05. Sets started after 00:29 use this code (23065a2). All flights made until 00:28 were
checked again, and none is refused:

| Group | Flights | Pulses against the filed rate |
|---|---|---|
| Development, all 13 sets | 750 | 0.999 to 1.024 |
| Confirmatory, LINZ-mid (without 2023-01-12_55_53_54_000030, which waits for the second pass, in each of the three sets) | 1,197 | 1.011 to 1.020 |
| Confirmatory, LINZ-low | 1,200 | 0.990 to 1.037 |
| Confirmatory, AHN4-like | 1,200 | 1.001 to 1.010 |
| Confirmatory, 3DEP-like F1, until then | 307 | 1.002 to 1.016 |

**What did not change.** No setting, tree, seed, cloud or score, and no limit. The seven trees keep the clouds first flown. No confirmatory tree had been built, so no confirmatory score existed.

**A correction to the entry of 23 December.** It says that a flight with 10% too much speed or height was always refused. Under LINZ-low the check of that day would have passed four trees flown 10% too fast. With the present check it is true
for every tree and preset. Errors of a few percent can still pass, and under LINZ-low even a height 6% too great passes for about half of the trees. The settings themselves are compared exactly, so this check only
guards against a simulator that does not do what its settings say.

## 24 December 2026, 05:31: all flights made

All 5,750 registered single-tree flights exist (60 development and 400 confirmatory trees under four presets with F1, F2 and no leaves, and the 230 TreeML trees under Bavaria-like without leaves), and the 1,380 clouds thinned to LINZ-mid-6. The check
of 23065a2 accepts every flight.

Five confirmatory flights had been stopped by the server for lack of memory and were made between 05:20 and 05:31, one at a time, with the same settings and seeds: 2023-01-12_55_53_54_000030 under LINZ-mid with F1, F2 and no leaves, and
2023-01-12_55_53_54_000097 under 3DEP-like with F1 and under Bavaria-like. No confirmatory tree had been built by then.
