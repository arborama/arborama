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
