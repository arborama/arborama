# Truth tables: what is there, and the readings they needed

23 December 2026. Working record for amendments A0 and A1 of the [pre-registration](PREREGISTRATION.md). Everything here comes
from the published sources alone. No Arborama output has been built for, joined to or compared with a confirmatory tree.

The scripts are in `study/truth/`. `finalise.py` writes the counts, the truth errors, the list of doubtful trees and the
sha256 of every table into one `summary.json`. Tables are not in this repository; they are released with the study under
the licences below.

## Sources

| Track | Source | Licence | Dates | Files |
|---|---|---|---|---|
| Virtual | Wytham Woods, Zenodo 7307956 v1.0 (Calders et al. 2022) | CC BY 4.0 | leaf-off scans | run 1 of 230 trees, read out of `DATA_QSM_opt.zip` |
| Virtual, Munich | TreeML-Data, Figshare 6788358 (Yazdi et al. 2024) | CC0 | 9–16 January 2023 | table, models, matrices; 3,785 tree clouds (the table has 3,755 trees) streamed, thinned and kept |
| Weiser | PANGAEA 942856 version 2 (Weiser et al. 2022) | CC BY-SA 4.0 | airborne 5 July 2019; ground scans summer 2019 | per-tree files and plot airborne clouds, 12 plots; the ground near each stem from the plot scans |
| Munich | Bavarian laser points, DGM1, LoD2 | CC BY 4.0 | GPS dates listed per tile | 37 laser tiles with the survey's own sha256 |
| Christchurch | Christchurch City Council, Tree (OpenData) | CC BY 4.0 | snapshot of 22 December 2026, 13:13 UTC, 186,687 rows | sha256 `03ee6b73…` |
| Christchurch | LINZ capture area, Christchurch 2024–25 | CC BY 4.0 | flown 10 December 2024 to 20 January 2025 | `capture-area.geojson` |

Every file has a line in a `manifest.jsonl` with its URL, size, sha256, licence and time. Members read out of an archive on the
web carry the archive's CRC, and their own sha256 where the whole member was kept or read.

## Counts

| Track | Scored set |
|---|---|
| Virtual | 230 Wytham and 230 TreeML trees as drawn: 200 and 200 confirmatory (67, 67 and 66 a third), 30 and 30 development. All 460 models give every wood truth |
| Weiser | 258 trees with ground and airborne scans, in 12 plots: BR01 15, BR02 42, BR03 41, BR04 9, BR05 35, BR06 29, BR07 15, BR08 13, KA09 15, KA10 11, KA11 16, SP02 17. 1,491 stems enter the matching |
| Munich | 3,705 trees in 40 projects. Of the 3,755, 9 have no model (3,746 do; the paper says 3,744), 12 fail gate G2 and 30 are development trees, one of them among the 12 |
| Christchurch | 2,083 trees: 2,000 sampled and 84 survey-accurate, one of them in both. 125,597 records enter the matching: 125,549 Current and the 48 of T12 |

The Weiser clouds are thinned as registered, five times each to 15 and 6 returns/m². The plot boundary is the cloud's convex hull. The 60 clouds of each density came out at
14.95 to 15.05 and 5.98 to 6.04.

## Weiser ground

The filter of T2 ran once on the 120 thinned clouds. The 12 full-density clouds follow. The settings were entered first (f826cc3). `weiser_classify.py` writes the clouds and
`weiser_ground_check.py` compares them with the ground scans, for the record only. At the 83 scored stems of the five plots read so far, five
thinnings each, the filter's ground (median within 2 m) against the scan ground:

| Density | Median | 5th to 95th percentile | More than 0.5 m apart | No ground point within 2 m |
|---|---|---|---|---|
| 15 returns/m² | +0.06 m | −0.32 to +0.52 m | 25 of 410 | 5 of 415 |
| 6 returns/m² | +0.05 m | −0.29 to +0.61 m | 41 of 374 | 41 of 415 |

The plot medians run from −0.09 to +0.19 m (BR05). A ground set too high makes a tree look too short by the same amount, and that stays in the
study's result. The other seven plots follow when their scans are read.

## LeafGen

The [run of record](A0_DECISIONS.md) (Octave seeds 301–310, Python seeds 401–410) **passes on all six trees** with the target check
read on pooled leaves, as D3 says. **Read run by run, all six trees fail it**: 30 of 240 port statistics exceed the largest Octave
one, where two identical generators would give about 22. Every other check passes either way. F1 therefore uses the port.

## Gate G1: passed

All 40 projects. TreeML stems against low airborne returns give an offset of 0.02 m east and −0.02 m north (95% half-width 0.02 m). House
fronts against LoD2 walls give 0.007 m east and −0.011 m north (0.006 m). The two differ by 0.015 m. There is no sign of the 0.8 m
datum offset the text warned about.

## Operating characteristics

Rerun with these counts. Weiser's 258 trees all have every scalar truth, so the scalar figures below are final for the matching's upper
bound. The envelope figures use the counted cells without leaves until the leaf-on table is done.

| | Called calibrated, if it is |
|---|---|
| A scalar quantity in the virtual cell (400 trees) | 83% |
| A scalar quantity on Weiser (plot ICC 0, replicate ICC 0.7) | 83% (75% with plot ICC 0.05, 66% with 0.10) |
| A scalar quantity in all three required cells | 58% |
| Wood volume and shadow, both virtual cells | 70% |
| Envelope, all three cells | over 99% |

No quantity is underpowered. Even honest bands would fail to be called calibrated in all three cells about four times in ten, always
as inconclusive and never as miscalibrated.

## Doubtful trees

All stay in the scored set, because the text has no rule for leaving them out. `doubtful.csv` lists each one.

- 57 of the 258 Weiser trees have no stem slice that passes the circle fit, so their stem axis is vertical at the authors' position.
- 6 Weiser trees have a scan DBH more than about 20% from the tape's. 9 have no leaf-on drone cloud.
- 5 TreeML models reach more than 1 m above (up to 6.7 m) the height their authors publish.
- 11 Wytham models hold a few cylinders of no length.
- Munich, of the 3,705: 300 clouds have their lowest part more than 1 m from the authors' stem. At 517 trees the airborne ground differs by more
  than 0.5 m from the tree's base, nearly always below it. 54 clouds reach more than 1 m above the published height, one by 38 m.
- **Munich trunk diameters.** 47 scored trees have a published DBH over 4 m, 8 of them the file's mark for "no value" (2.7e308). See T14.

## Whole-track scripts

`study/scenes.py` and `study/track.py` take a cell from its folders to its tables, and `study/track_check.py` runs them on the
five development trees. The virtual cell gives the same scores as the earlier separate script, apart from 0.01 m²·h in one-day
shadow (the scene's latitude is no longer rounded). A made-up real track of two plots, five thinnings and truth errors also
runs to its tables. Any tree that is not a development tree is refused until the package is the tagged 0.2.0. A cell file for
Christchurch is not written, because its airborne cloud is not here.

## Readings T1 to T13, settled

All were accepted by Tim Welch on 23 December 2026 and are entered in section 11 and [A0_DECISIONS.md](A0_DECISIONS.md). None was chosen with
any Arborama result in view.

| # | Where the text is silent or cannot be followed | Decision |
|---|---|---|
| T1 | **Weiser height.** The text names "the authors' per-tree TLS height". They publish none for these trees, and say scan heights are less reliable than airborne or drone ones | The top of the tree's TLS cloud above the ground. Drone height stays secondary and sets the error (0.18 m so far, with the authors' stem height as the ground until the plot scans are read) |
| T2 | **Weiser ground class.** The airborne clouds carry one class for every point. Arborama needs ground points | The SMRF filter in PDAL at its published defaults, on each cloud, never tuned |
| T3 | Weiser stem position. The paper defines it as the mean of a slice through the bottom of the stem. No field position is published | Model position at the stem's foot; truth error 0, a stated limit |
| T4 | Weiser file suffixes (140m, 200m, 300m) | They are the plot's side, says the paper, and there is one file a plot. Nothing to choose |
| T5 | **Changes a definition.** The text's stem is "branch order 0". TreeML's models give order 0 to loose pieces that join nothing (a median of 47 a tree) as well as to the stem | The stem is the first branch. The other reading moves the crown base by 0.16 m at most on the 230 drawn models without leaves; the other Munich trees are not measured yet |
| T6 | Cylinders of no length in 11 Wytham models | Left out: they have no surface or volume |
| T7 | Wytham runs are numbered 0 to 9 | "Run 1" is the file numbered 1, as in the LeafGen test |
| T8 | "Crown projection area times LAI": which area | The one the authors publish, as in the LeafGen test |
| T9 | Leaf seeds, and where the scenes stand | Seeds 30001 up (Wytham) and 40001 up (TreeML) in drawn order. TreeML scenes stand in Munich, for the sun's height |
| T10 | Gate G1: which of two agreeing offsets is applied | The house fronts'. They differ by 0.015 m |
| T11 | Christchurch height classes and shares | 5, 8, 11, 14, 17 and 20 m; shares in proportion to size |
| T12 | Christchurch "Survey Accurate" trees. The text counts 247: 168 "Current" and 79 "Defects Liability", with no date filter, though it also says "Current" only | Both statuses, with the date filter: 36 + 48 = 84. Of the other 163, 117 have no date and 46 an older one |
| T13 | 2,089 Christchurch records appear twice, alike in every field | Counted once |

## T14, open: Munich trunk diameters

**Not decided and not in section 11.** The registered truth is the DBH in TreeML's table. Set against the diameter of the same tree's model at
1.3 m (3,746 trees), the median ratio is 1.01 and half of the trees lie between 1.00 and 1.06. But 347 published values are more than 1.25 times
the model's and 185 more than twice. For 7 the published value is less than 1/1.25 of the model's. The largest model diameter is 0.90 m, while 100
published ones exceed 1.5 m, on trees as low as 6 m. No Arborama output was involved.

Proposal: a Munich tree is scored for DBH only if the published value is a number and lies within a factor of 1.25 of its model's diameter at 1.3 m
(about five times the registered truth error of 0.042 in log units). The other trees stay in for every other quantity. The result on the
truth as registered, without the trees that have no value, is reported beside it. The rule favours trees that are easy to measure from the ground, a limit to state.
