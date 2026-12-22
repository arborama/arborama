# Development checks for 0.2.0

The [registration](PREREGISTRATION.md) defines the study. These checks leave it unchanged.

Run the offline tests with `python -m pytest -q`. The three synthetic crowns exercise both arms. They
do not count towards the five development trees in section 5.

For the registered check, use the frozen five development trees simulated under LINZ-mid with F1
foliage. Run each through both arms with 32 members, pulse resampling for M, the same seed, the
default measuring heights and the same scene inputs. Keep the two tree JSONs from each run.

Create a JSON array with one row like this per reference tree, using paths relative to the roster.

```json
{"id":"reference-01","split":"development","preset":"LINZ-mid","foliage":"F1",
 "G":"scene01/out/uncertainty/t00001.json","M":"scene01/out/uncertainty/M/t00001.json"}
```

Run `python tools/development_spread.py roster.json > spread.json` with the same Arborama checkout.
The script pairs scene inputs and options, checks member numbers, recomputes spreads and exclusions
from individual members, and records hashes. It uses the roster's reference IDs because separate
single-tree scenes can all use the same crown key. Verify the declared split, preset and foliage against
the selection and simulation records. The files alone cannot establish those facts.

Report each arm separately. Investigate insufficient member counts before interpreting zero-width
results. A positive spread alone cannot establish calibrated coverage. Keep the five-tree result
separate from software tests and include it in A0.

## Wytham development check, 21 December 2026

**The F1 port passed on the five development trees at factor eight.**
The separate example-tree test passed at the published demo settings.
The original results and follow-up are recorded below.

### Original candidate budget

The five development trees were drawn using the
procedure recorded before the first run in the separate GPL LeafGen repository
(`validation/WYTHAM.md`). Optimised run 1 of each tree went through ten Octave
and ten Python runs on the dedicated Nectar instance. A second calculation
from all 100 saved outputs reproduced the initial comparison values.

The original Python port passed two trees. The corrected port at a3c1f17
passed three after the neighbour search correction described in that repository.
The retest used the same trees, area targets, seeds, thresholds and unmodified
reference outputs. The published example is a separate software check.

| Development tree | Set area (m²) | Python range after correction (m²) | Octave range (m²) | Retest |
| --- | ---: | ---: | ---: | --- |
| 927e | 64.164 | 64.164–64.168 | 64.164–64.166 | Pass |
| 416a | 103.672 | 103.672–103.675 | 103.672–103.675 | Pass |
| 1390b | 85.637 | 50.119–51.351 | 50.428–51.315 | Area fails |
| 1179 | 37.474 | 37.474–37.478 | 37.474–37.479 | Pass |
| 727 | 90.467 | 87.976–89.281 | 87.758–89.034 | Area fails |

All five passed the distribution, target, count, voxel and intersection tests
on retest. The pre-registered rule requires every Python run to be within
1% of the set total. Both implementations exhausted their finite candidate
supply below target on two trees. Preserve those cases and report achieved
and requested areas separately. Octave remains the registered fallback if
the port has not passed by A0. The fallback alone will not guarantee that
a specified LAI is realised.

### Matched development retest

The earlier failures came from a finite proposal budget in both
implementations. Under sections 7.1 and 9, the operational LeafGen
settings are recorded before A0. Following development diagnostics we
selected the published `OverSamplingFactor` option at **8 for all five
trees in both implementations**. The setting increases the area of
proposed leaves available before collision rejection. All targets,
distributions, geometry, QSMs, seeds and thresholds were retained.

| Tree | Target m² | Python m² | Octave m² | Largest Python error | Checks passed |
| --- | ---: | ---: | ---: | ---: | ---: |
| 927e | 64.1640 | 64.1643–64.1680 | 64.1646–64.1680 | 0.0062% | 13/13 |
| 416a | 103.6715 | 103.6719–103.6750 | 103.6716–103.6752 | 0.0034% | 13/13 |
| 1390b | 85.6366 | 85.6366–85.6407 | 85.6372–85.6396 | 0.0048% | 13/13 |
| 1179 | 37.4742 | 37.4749–37.4776 | 37.4743–37.4784 | 0.0089% | 13/13 |
| 727 | 90.4675 | 90.4690–90.4710 | 90.4676–90.4709 | 0.0039% | 13/13 |

The GPL repository's driver 13691b9 and factor-eight result files record
the 100 fresh runs. The original scoring code reproduced all comparisons.
Python had no intersecting leaf pairs. The example tree retained factor
two. The LeafGen validation requirement is met for this configuration.
Use the explicit factor when preparing F1 and its F2 voxelisation, report
achieved and requested area, and record the setting and earlier failures
in A0. The separate LINZ-mid simulation and paired arm spread gate remain
open. No result on a confirmatory tree is implied.

This work uses the [Calders et al. Wytham data](https://doi.org/10.5281/zenodo.7307956)
(CC BY 4.0) and [associated paper](https://doi.org/10.1002/2688-8319.12197)
with [LeafGen v1.0.0](https://doi.org/10.5281/zenodo.15518679). No
confirmatory model was built. No simulation, arm spread verdict, release
tag or A0 filing follows from these development results.

## LINZ-mid development simulation and uncertainty, 21 December 2026

**The five-tree development run completed.** The primary resampling arm
had non-zero spread for all nine quantities. Its nominal 90% intervals
missed the reference height of all five trees. This is a reason to
investigate sensitivity to the height estimator. It provides no
confirmatory coverage estimate.

### Inputs and audit

[The development input annex](A0_DEVELOPMENT.md) was committed at
61a9f5a before tracing. The five simulations used the same validated
F1 trees above with explicit two-sided leaves. The scanner is a proxy.
The relative accuracy fallback and sensor match still need confirmation
for the final A0 settings. Each tree had one crown and exactly three
strips. No match or member was excluded. The LAS check reconstructed
the return groups by GPS time, checked return order and strip membership
and verified the combined ground and vegetation pulse times after import.
All ten primary member files passed the paired spread checker twice.
The second output was byte identical.

| Tree | Returns/m² | Tree hits | Pulses | Multiple-return pulses | Seed to foot (m) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 927e | 15.300 | 1,189 | 54,170 | 398 | 1.06 |
| 416a | 15.331 | 1,212 | 54,349 | 474 | 2.26 |
| 1390b | 15.164 | 488 | 54,277 | 247 | 4.14 |
| 1179 | 15.149 | 492 | 54,185 | 208 | 3.26 |
| 727 | 15.114 | 638 | 54,003 | 259 | 1.77 |

The runs used the dedicated Nectar instance, Ubuntu 24.04.5 LTS,
16 vCPUs, Python 3.12.15, HELIOS++ 2.2.2 as a separate process and
the Arborama source from 7c61f2a. The recorded implementation identifier
is `0.2.0.dev0+src.0e9bcceb49971690`. The initial XML loader required an
explicit declaration. Three workers collided while creating a shared
fallback atlas before any of their members ran. They restarted with
the existing complete atlas and identical inputs. The separate cache
fix at 5ad9b93 was tested after this issue and was not substituted into
the benchmark. No scoring rules changed.

### Section 5 spread check

Each column used 32 members on each of five trees. The whole-strip
column is a separate sensitivity run. All 480 builds succeeded. Entries
show the minimum and maximum spread over the five trees on the registered
scales. A zero in G means point error only. Trunk spread is RMS distance
from the coordinate-wise median. Envelope spread averages cell SDs.

| Quantity and scale | G | M, pulse | M, strip |
| --- | ---: | ---: | ---: |
| Height, m | 0 | 0.065–0.199 | 0.047–0.216 |
| Crown base, m | 0 | 0.480–2.568 | 0.425–4.439 |
| Crown radius, log(r + 0.1 m) | 0 | 0.011–0.173 | 0.012–0.277 |
| Trunk position, m | 0 | 0.320–1.335 | 0.217–1.350 |
| DBH, log | 0.458 | 0.452–0.527 | 0.458–0.479 |
| Wood volume ≥5 cm, log | 0.932–1.007 | 0.943–1.264 | 0.946–1.062 |
| Shadow, log | 0.019–0.064 | 0.071–0.239 | 0.083–0.448 |
| Leaf-on envelope, log(r + 0.1 m) | 0.267–0.398 | 0.613–0.805 | 0.581–0.890 |
| Wood envelope, log(r + 0.1 m) | 0.339–0.436 | 0.693–0.839 | 0.587–0.907 |

The scenes all have key t00001 and the same ensemble seed. This gives
the same multiplicative residual draws for log DBH in G. The trees have
distinct reference IDs and inputs. Whole strips gave smaller height
spread on four trees and larger crown-base spread on four. With just
three strips, the bootstrap has few distinct combinations.

### Reference diagnostics

The following checks use primary M, type-6 intervals and the leave-one-out
trunk disc from section 6. The reference top includes leaf vertices and
the upper extent of the capped wood cylinders. The stem cylinder crossing
1.3 m was unique in each tree. The last column gives the distance of the
reference stem from the ensemble centre and the radius of the 90% disc.

| Tree | Top (m) | Highest simulated hit before added noise (m) | Crown p99 (m) | M median and 90% interval (m) | Stem error / radius (m) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 927e | 26.863 | 26.656 | 26.143 | 26.125 [25.783, 26.300] | 0.884 / 0.599 |
| 416a | 19.811 | 19.698 | 18.996 | 18.961 [18.781, 19.404] | 2.177 / 2.268 |
| 1390b | 13.727 | 13.682 | 13.535 | 13.520 [13.389, 13.608] | 3.446 / 0.603 |
| 1179 | 20.519 | 20.418 | 20.104 | 20.131 [20.047, 20.325] | 2.806 / 0.904 |
| 727 | 18.576 | 18.479 | 18.200 | 18.193 [18.084, 18.358] | 1.672 / 0.441 |

The highest traced returns were 0.045–0.207 m below the reference
tops. The 99th percentile of the ground-normalised returns was another
source of downward displacement. Computing it across all usable tree
hits instead of those assigned to the crown changed it by under 5 mm.
Pulse resampling measures variability around the observed crown and
does little about a systematic gap to the reference maximum. Similarly,
a stable crown top can be horizontally distant from the stem. Only
416a's disc included the stem. The DBH and wood volume intervals
included their respective QSM references in all five examples.
These four reference checks are developmental. Neither tuning to these
cases nor a change to the registered estimator follows from them.

The private reproducibility bundle includes the source archive, scanner,
flight XML, per-file hashes, LAS, scene inputs, raw and paired outputs,
strip runs, diagnostics, scripts, environment locks and failure logs.
Its compressed SHA-256 is
`075a2174fa29f7659985e4e5032bd8d76ddbf01c5e91b074d264e2dbc4489ed0`.
Keep it separate from a public release. No held-out trees were built.

### Repeat at 0.23 mrad

The [input addendum](A0_DEVELOPMENT.md) at 63ef6c6 records the scanner
identification and nominal divergence found after the initial proxy run.
We repeated both primary arms using 0.23 mrad. The two flight records
for each tree agreed after removing the different scanner hash. All input
meshes matched by hash. Random seeds are paired, although the pulses
and noise draws can differ once a beam hits a different set of surfaces.

| Tree | Returns/m² | M height median and 90% interval (m) | Stem error / radius (m) |
| --- | ---: | ---: | ---: |
| 927e | 15.272 | 25.986 [25.799, 26.329] | 0.611 / 0.560 |
| 416a | 15.283 | 19.077 [18.688, 19.546] | 2.347 / 2.618 |
| 1390b | 15.121 | 13.540 [13.437, 13.667] | 3.018 / 0.869 |
| 1179 | 15.141 | 20.115 [19.988, 20.434] | 3.038 / 0.622 |
| 727 | 15.104 | 18.212 [18.056, 18.322] | 2.034 / 0.486 |

All 320 members built. Using the original code for comparability meant
one cold pine atlas writer needed a restart. The first attempt to score
stopped on the pending tree. Two later checks on all ten outputs agreed.
G again had positive spread on five quantities and M on all nine. The
reference inclusion pattern was unchanged for every tree. The median
height error across five M medians changed from −0.389 to −0.405 m.
Median stem distance changed from 2.177 to 2.347 m. A narrower beam
alone did not address either systematic difference on these trees.

The repeats share reference trees. They do not double the sample size.
The flight geometry remains a simplification and the contractual
relative accuracy still needs checking. A useful next development
diagnostic is to separate estimator bias from pulse variability using
independent simulated flights per tree. Keep the registered primary
estimator, interval and scoring definitions unchanged.

SHA-256 of the separate sensitivity archive is
`9c390d10a84cbb318b7a7858684b2ed6dff167c7a8e8123b2101488df0edfd41`.

## The 0.2.0 candidate, 23 December 2026

### Spread gate

The gate was repeated on the candidate for the tag, version 0.2.0 with
source hash `95af57609767f512`. It used the same five simulated clouds
at 0.23 mrad. The crowns were rebuilt from the saved returns and both
arms ran with 32 members, seed 20261220 and exported surfaces, on macOS
with Python 3.12.14. All 320 members built. **The result is the same.**
Arm M has a positive spread on all nine quantities. Arm G has one on
five, and none on height, crown base, crown radius and trunk position.
The spreads agree with the 21 December run to 0.03 or better on their
scales.

The gate was first run on source hash `2f0953fc9d0aa731`. The fixes of
0.1.2 then changed the package, and the gate was run again with
identical spreads.

This gate is valid for that source hash and these clouds. It must be
repeated if any package file changes, or if the frozen LINZ-mid preset
differs from this proxy.

### Scoring code

`study/score_development.py` scored the same members with the study's
scoring code. On the outputs of 21 December it gave the errors and the
inclusion pattern of the separate diagnostics above, tree by tree. The
candidate gives the following 90% inclusion. Five trees test the code.
They do not estimate coverage.

| Quantity | G | M | Mean absolute error of M's median |
| --- | ---: | ---: | ---: |
| Height | 0/5 | 0/5 | 0.51 m |
| Crown base | 0/5 | 3/5 | 2.8 m |
| Crown radius | 0/5 | 2/5 | 0.62 m |
| Trunk position | 0/5 | 1/5 | 2.2 m |
| DBH | 5/5 | 5/5 | 4.7 cm |
| Wood volume ≥5 cm | 5/5 | 5/5 | 0.27 m³ |
| One-day shadow | 0/5 | 1/5 | 574 m²·h |
| Envelope cells, mean share | 0.24 | 0.62 | 0.73 m |

G's zero-width quantities can only be right by chance.

### Leaf cards in the shadow

The model's one-day shadow is 1.4 to 3.6 times the reference (M medians).
Part of this comes from the raster: a leaf card is stamped as at least
five cells, 0.31 m², when its opaque area is about 0.1 m². Counting each
card at its own area lowers the shadow by 12 to 26% on the medians. The
model is then still 1.2 to 2.7 times the reference. The
registered text can be read either way, so the change waits for a
decision and is not in the candidate.

### Voxel foliage in HELIOS++ 2.2.2

`study/helios/check_voxels.py` flew over a 2 m deep block of small leaves
with spherical orientations, one ray a pulse. Explicit leaves let 36% of
rays through and theory says 37%. In the 0.5 m voxel grid every second
layer caught nothing. A ray that leaves one voxel starts again just inside
the next one, whose entry then lies behind it and is discarded. The same
leaf area scattered at random inside each voxel gave 38% and the steady
thinning with depth of the explicit leaves. F2 must not be run on this
version as a voxel grid. The replacement waits for a decision.

The test used a Mac build of 2.2.2 with return energies unlike those of
the Linux build of the development runs, so it looked at geometry only.
Do not trace study clouds on that build.

### Beam divergence

HELIOS++ logs a default of 3 mrad for survey legs that name no divergence.
The development runs did not use it. On tree 1390b the furthest returns
lie 0.43 m and 0.39 m from the tree at 0.25 and 0.23 mrad. The outermost
sub-ray allows 0.42 m and 0.38 m. At 3 mrad it would allow 5 m.
`study/helios/check_footprint.py` repeats the check on any traced scene.

### Presets

`study/helios/presets.json` holds drafts from open tiles. Auckland 2024 was
flown at about 2,020 m with a circular scan near 20 degrees off nadir and a
mean pulse rate of 1.02 MHz. The LINZ-mid proxy uses 2,500 m, straight
lines and 1.5 MHz. The sensor of the Munich flight is not named in any
source found, so that preset has no divergence yet.

## LINZ-mid with a circular scan, 23 December 2026

Following [decisions D7 and D8](A0_DECISIONS.md), the five development
trees were flown again with HELIOS++ 2.2.2 on Linux, using the LINZ-mid
preset in `study/helios/presets.json`. Each cloud holds 14.4 to 14.9
returns per square metre. The furthest return lies within 2 cm of the
limit the declared beam allows on every tree. `check_voxels.py` was run
on the same build and showed the same missing layers.

**The spread gate gives the same result.** It ran on the candidate with
source hash `0b3ca9ebe4304d93`, which includes the shadow fix. All 320
members built. Arm M has a positive spread on all nine quantities and arm
G on five. This is the gate for that hash and preset
(`study/development_gate.py`).

| Quantity | G held the reference | M held the reference | Mean absolute error of M's median |
| --- | ---: | ---: | ---: |
| Height | 0/5 | 1/5 | 0.49 m |
| Crown base | 0/5 | 1/5 | 3.7 m |
| Crown radius | 0/5 | 3/5 | 0.55 m |
| Trunk position | 0/5 | 1/5 | 2.0 m |
| DBH | 5/5 | 5/5 | 4.6 cm |
| Wood volume ≥5 cm | 5/5 | 5/5 | 0.20 m³ |
| One-day shadow | 0/5 | 2/5 | 364 m²·h |
| Envelope cells, mean share | 0.30 | 0.56 | 0.70 m |

Five trees test the code and the preset. They do not estimate coverage,
and nothing was changed in response to these figures.
