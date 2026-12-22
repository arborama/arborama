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
