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
