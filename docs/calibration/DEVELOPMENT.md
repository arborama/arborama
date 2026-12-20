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
