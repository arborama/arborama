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

**F1 validation remains open.** The five development trees were drawn using the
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

This work uses the [Calders et al. Wytham data](https://doi.org/10.5281/zenodo.7307956)
(CC BY 4.0) and [associated paper](https://doi.org/10.1002/2688-8319.12197)
with [LeafGen v1.0.0](https://doi.org/10.5281/zenodo.15518679). No
confirmatory model was built. No simulation, arm spread verdict, release
tag or A0 filing follows from these development results.
