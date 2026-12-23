# Decisions made before amendment A0

23 December 2026. Decided by Tim Welch after the development runs described in [DEVELOPMENT.md](DEVELOPMENT.md) had been
seen, and before any confirmatory tree was simulated, built or scored. The [pre-registration](PREREGISTRATION.md) lists them
in section 11. No threshold, test or truth source changes, except where an entry says so. The complete amendment A0, with the preset
numbers, counts and operating characteristics, follows later.

## D1. Readings of the text

| Where | Reading |
|---|---|
| Section 5, arm M | The ground model stays the full-data build's. A member redraws every pulse, ground pulses too, but rebuilds only the parts section 5 lists |
| Section 3, height | A usable return is more than 0.5 m above the stem's ground, both for the count of 20 and for the 99th percentile |
| Section 3, envelope classes | Model samples outside the crown's height span carry no class and do not vote. A cell's class is that of most of the ensemble's classed samples in it, ties to the less measured |
| Section 3, shadow | The model's wood casts a shadow as well as its leaf cards |
| Section 7.3 | A Munich segment keeps every class inside its mask except ground, the noise classes included. Their number is reported |
| Sections 5 and 6 | The rule of 28 members in 32 is applied quantity by quantity. A tree can be scored for height and left out for wood volume |
| Sections 3 and 5 | Jucker et al. (2017) means its global equation (Eqn 6), with s = 0.45 for single trees |
| Sections 6 to 8, scoring | See D2 |

## D2. Readings in the scoring code (`study/calib_study`)

- Bands are quantiles of the member values in their own units. Inflation and truth-error draws work on the scale of section 6,
  and the values are turned back into units first.
- A truth on a band's end is covered. Truth values are rounded to 1e-6, the resolution of the scored values.
- Several units a tree (envelope cells, thinning replicates) are averaged within the tree before trees are averaged.
- Truth-error draws differ for every tree, quantity, arm and replicate.
- Matching makes as many pairs as the 5 m limit allows and, among those, takes the least total distance.
- Stem removal uses the shortest distance to the stem's centre line and the stem's radius at the sample's height. Nothing is
  removed above the last stem cylinder. A reference stem with a gap at 1.3 m uses the nearer end within 0.10 m.
- The Weiser stem fit stops at the first slice not accepted. A slice of fewer than 10 points, or a circle of more than 1 m radius,
  is not accepted. With no slice accepted the axis is vertical at the authors' position with the TLS DBH, and the tree is counted.
- A quantity needs *k* > 10 if no *k* on the grid reaches 90% on all the training data or **in any one fold**.
- One plot or source alone leaves nothing to train on: inconclusive. If nothing fails test (c) but a quantity that is not
  underpowered is inconclusive, the test is reported as not passed (inconclusive).

## D3. LeafGen port: the target check (section 7.1)

"The port's realised leaves" are the leaves of the ten port runs pooled, as in the check before it. Read run by run, two identical
generators would fail at least half the time. **The choice decides the result**: on the development runs at factor eight all five
Wytham trees pass pooled and fail at least one target run by run. The run-by-run result is published beside the pooled one.

The rule on intersecting leaves stays as written. The port was corrected instead (leafgen-py a3c1f17), so it differs from LeafGen
v1.0.0 on that one path.

## D4. LeafGen port: the run of record

One new run with seeds named here first: Octave 301 to 310 and Python 401 to 410, on the example tree at its published settings and
on the five Wytham trees at an oversampling factor of eight. All earlier runs are development runs. Whatever this run gives stands.

## D5. True crown radius: which raster cells count (section 7.1)

A 0.25 m cell counts when any wood or leaf reaches it, on every track. This makes a solid crown's radius about 0.13 m too
large (7% at 2 m, 2% at 6 m). Counting cells by their centres would avoid that, but would make a leafless crown nearly vanish and
cannot be used on point clouds. The bias is stated wherever crown radius is reported.

## D6. F2 foliage (section 7.1). This replaces a named method

The text represents F2 with the voxel loader of HELIOS++. In the registered version, 2.2.2, a ray that crosses one voxel skips the
next, so every second layer of a crown catches nothing ([DEVELOPMENT.md](DEVELOPMENT.md); `study/helios/check_voxels.py`). F2 is
instead the same 0.5 m voxels with each voxel's leaf area placed as small leaves (0.002 m²) at random places and spherical angles
inside it. Every voxel keeps its leaf area. F1 and F2 still share one truth.

## D7. LINZ-mid (section 7.1)

The scan is a circle about 20° off nadir from about 2,020 m, as Auckland 2024 was flown, in place of the straight lines of the
development proxy. Numbers and sources are in `study/helios/presets.json`. The five development flights and the spread gate are
repeated on it before A0 is filed.

## D8. Shadow of the model's leaf cards (section 3). A fix before the tag

"Discs of their opaque area" is taken at its word: a raster cell is in shadow when its centre is under a card's disc. The code
had stamped at least five cells a card, as `shade_area` does, which raised the one-day shadow of the development trees by 14 to 35%.
`shade_area` itself, outside the study, is unchanged.

## D9. Height and stem position: no change

In the development runs arm M's 90% bands missed the true top of all five trees and the true stem of four. The registered estimators
stay in 0.2.0 and are tested as written.

## Readings T1 to T13: truth tables and real-track inputs (sections 3, 7.1, 7.2, 7.3 and 7.4)

Decided by Tim Welch on 23 December 2026, after the truth tables had been drafted ([TRUTH_TABLES.md](TRUTH_TABLES.md)) and before any
Arborama output was built for, joined to or compared with a confirmatory tree.

| # | Question | Decision |
|---|---|---|
| T1 | **Weiser height. This replaces a named truth.** The authors publish no ground-scan height for these trees | The top of the tree's own ground-scan cloud above the ground at its stem. Ground scans can miss treetops, and the authors trust airborne and drone heights more, so an apparent overestimate by the model may be a missed top. Drone height stays the secondary truth, is reported beside it, and gives the truth error |
| T2 | **Weiser ground class.** The airborne clouds carry one class for every point, and Arborama needs ground points | The filter fixed below |
| T3 | Weiser stem position | Compared at the foot of the stem, as the authors define it. No error is published and no field position exists, so the truth error is 0, a stated limit |
| T4 | Weiser file names (140m, 200m, 300m) | The side of the plot, not a flying height. One file a plot |
| T5 | **This changes a definition of section 3** (the stem is "branch order 0"). TreeML gives order 0 to loose pieces as well as to the stem | The stem is the first branch. Crown base moves by 0.16 m at most on the 230 drawn models without leaves; the other Munich trees are not measured yet |
| T6 | Cylinders of no length in 11 Wytham models | Left out |
| T7 | Wytham "run 1" | The file numbered 1. The runs are numbered 0 to 9 |
| T8 | The crown projection area that multiplies the leaf area index | The one the data's authors publish, as in the LeafGen test |
| T9 | Leaf seeds and place of the scenes | Seeds from 30001 (Wytham) and 40001 (TreeML) in drawn order. TreeML scenes stand in Munich |
| T10 | Which of two agreeing offsets gate G1 applies | The one from house fronts. The two differ by 0.015 m |
| T11 | Christchurch height classes | Lower limits 5, 8, 11, 14, 17 and 20 m; the 2,000 trees shared in proportion to class size |
| T12 | "Survey Accurate" trees in Christchurch. **The text is at odds with itself:** its filter says status "Current" only, but its count of 247 "live" trees is 168 "Current" and 79 "Defects Liability" (alive, still the planting contractor's), with no date filter | Both statuses count, and the two-year date filter applies: 36 + 48 = 84. The 48 are scored for every quantity and enter the matching. The sample of 2,000 is still drawn from "Current" trees alone, and no other "Defects Liability" record is used. This replaces an answer of 36 given earlier the same day, before the 79 had been noticed |
| T13 | 2,089 Christchurch records that appear twice, alike in every field | Counted once |

### T2: the ground filter

PDAL 2.6.0. The Simple Morphological Filter (Pingel, Clarke and McBride 2013, doi:10.1016/j.isprsjprs.2012.12.002) as PDAL implements it (`filters.smrf`), at PDAL's published defaults, written out so
that a later version cannot change them: cell 1 m, slope 0.15, scalar 1.25, threshold 0.5 m, window 18 m, no cut net, on last and only
returns. Ground becomes class 2 and every other point class 1.

It runs on each thinned cloud by itself, because those clouds stand for flights of that density, and with the same settings on the
full-density clouds that section 7.2 also reports. Its ground is compared with the
ground-scan ground at the stems and the difference is reported. **The settings are not changed whatever that comparison shows.** The
settings were written here before the filter was run on any Weiser cloud.

## T14: Munich trunk diameters (section 7.3). This changes a registered rule

Decided by Tim Welch on 23 December 2026 ("Yes to T14"), before any Arborama output was built for, joined to or compared with a Munich tree.

The text takes the DBH in TreeML's table as the truth for every scored tree. Set against the diameter of the same tree's model at 1.3 m (the
operator of the virtual track), the median ratio is 1.01 and half of the 3,746 trees with a model lie between 1.00 and 1.06. Some values are impossible,
up to kilometres, and the table marks a missing one with 2.7e308.

**Rule.** A tree is scored for DBH only if the published value is a number and lies within a factor of 1.25 of its model's diameter, which is
about five times the registered truth error (0.042 in log units). The published value stays the truth. The model only decides whether it is used.

- 354 of the 3,746 trees with a model fall outside. Among the 3,705 scored trees it is 350: 332 published values are too large, 7 too small, 8 are missing,
  and 3 models have no stem at 1.3 m. 3,355 trees in all 40 projects are scored for DBH.
- These trees stay in for height, crown base, envelope, trunk position, wood volume and the matching. They are not counted as trees Arborama lost.
- **Limit.** The rule keeps the trees whose stems are easy to measure from the ground, so DBH coverage in Munich speaks for those trees.
- **Reported beside it:** the DBH result on the truth as registered, without the 8 trees that have no value (`scenes.py munich --registered-dbh`).

## T15 to T17: clusters, Munich's two grounds, and the Auckland block

Decided by Tim Welch on 23 December 2026, before any Arborama output for a confirmatory Munich tree, a Christchurch tree or the block. They fill gaps, and change no
truth, threshold or exclusion rule.

- **T15, clusters in Christchurch (section 6).** The design effect needs clusters. The 1 km squares of the NZTM grid serve, 221 of them with a scored tree. They are also the scenes of
  `scenes.py christchurch`. The Christchurch check is indicative and enters no test.
- **T16, two grounds in Munich (section 7.3).** The registered comparison stands: the published height above TreeML's tree base, against the model's height above the airborne ground.
  Beside it, height and crown base are compared as elevations (`scenes.py munich --by-elevation`). The bands of the envelope keep their own grounds. The leafless development trees,
  first scored a few minutes after this was decided, came out about 0.8 m too low. Five development trees with leaves, scored before the decision, had also come out about 0.4 m too low (median). The gap between the grounds partly hides such an error in Munich, so the two results should be read together.
- **T17, the Auckland block (section 7.5).** A block is a Stats NZ meshblock of 2026 on land, of 1 to 5 hectares, in one of the five local boards of the isthmus (Stats NZ codes 07610 and
  07612 to 07615), wholly inside LINZ's capture area of Auckland Part 1 2024. The candidates, sorted by code, are ordered by `numpy.random.default_rng(20261220)`. The first is the
  block. If Arborama's crown stage finds fewer than 20 crowns in it, the next is taken. The crowns are counted before the first real-track
  result, because section 9, rules 6 and 7 allow no later change of block. Nothing else may pass a block over. `study/truth/block.py` holds the rule. Tim Welch agreed to a
  random draw from isthmus blocks inside the flight. The meaning of "block" and its limits were set here, before the draw.
- **T17, the draw.** 2,806 candidates among 3,881 meshblocks. **The block is meshblock 4002327**, 2.67 hectares. The next in order are 0560200, 0532101 and 0624301
  (`study/truth/block.json`). **Order of events:** the rule was to be committed first. The repository's content check refused that commit over a place name, and the draw ran
  a moment later, before this was noticed. So no commit proves that the rule came first. The rule was not changed after the draw. The boards' names were then replaced by their codes
  and the script was run again on the same files, with the same candidates and order.

## T18: the stand scene (section 7.1)

Decided by Tim Welch on 23 December 2026, after amendment A0 was filed and before any confirmatory tree was simulated. **A0 left this scene out by mistake.** Section 9, rule 5 wants every simulation setting
filed before the first confirmatory flight, so this entry completes A0. The scene is secondary: no verdict and no test depends on it. Up to this point only development trees had been flown.

- **Trees.** All 835 trees that the Wytham table places in the 1.4 ha area, each as its optimised run 1 model, at the model's own place in the stand (in the 588 models read so far the foot is 0.2 m from the mapped stem in the median). Every base is put on a
  flat plane at height 0.
- **Leaves (F1).** The 230 drawn trees keep their leaf area index, leaves and truth. The 20 trees marked dead are bare and use no draw. The other 585, sorted by tree number as text, draw an index from 2.8 to 5.9 with
  `default_rng([20261220, 71])` and take leaf seeds from 50001, in that order. Leaf area is the index times the published crown projection area, as for the drawn trees.
- **Flight.** LINZ-mid as filed. The plane is the box round the feet of the 835 models (the start of the first cylinder), its edges moved outwards to whole metres and then by 30 m on every side, about 200 × 160 m. Its centre stands at
  616000 E, 5737000 N (EPSG:32630), where the single Wytham scenes stand, with the stand's x to the east and y to the north. The three strips run east, placed by the rule of the single trees with half the plane's north to south width in
  place of 30 m, and their ends move out with the plane. Arborama's box is the whole plane. Every seed comes from the scene name "stand".
- **Memory.** The scene is flown whole if the server holds it. If not, it is flown in 2 × 2 equal blocks of the plane, with the same strips and seeds. A pulse belongs to the block that holds its aim point on the plane, and a block holds every tree with
  any part within 15 m of it. The blocks' pulses are joined before survey noise is added, and the report says which way it was flown.
- **Scoring.** Both arms. All 835 stems enter the matching of section 7, and the 200 confirmatory trees are scored. The trees share one scene, so the intervals take 20 m squares as clusters, much as T15 does for
  Christchurch. The squares start at the plane's south-west corner, and a tree belongs to the square that holds its model's foot.

**24 December 2026: this scene is not flown (T19).** Decided by Tim Welch. By our record no confirmatory score had been opened. The simulator took 2.5, 2.8 and 3.2 KB of memory a mesh face on three single trees. The stand has about 23.5 million leaves and
2.5 million branch pieces, roughly 250 million faces, so it needs about 600 to 800 GB whole and about 250 to 350 GB for each of the four blocks above. The server has 62 GB. The settings above stay as filed and are not used.

## Departures from the frozen rules

Section 9, rule 1 froze the truth definitions and exclusion rules when the text was tagged. **T1, T5, T12 and T14 depart from it.** So does D6, for
the simulated foliage of F2, and so does D3, whose reading decides whether the LeafGen port passes. All were decided from the sources and the development
trees alone, before any confirmatory tree was simulated, built or scored. The report lists them as deviations.

- T14: the result on the registered truth is reported beside the changed one. D3: the run-by-run result is published beside the pooled one.
- T1: the registered truth does not exist.
- T5, T12 and D6 are reported in the changed form only.
