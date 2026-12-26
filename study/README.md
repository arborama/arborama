# Calibration study code

Code for the study registered in [docs/calibration/PREREGISTRATION.md](../docs/calibration/PREREGISTRATION.md): do
Arborama's ensemble bands hold the truth as often as they say? MIT, like the rest of Arborama. It is not part of the
`arborama` package. Arborama never sees the truth, and a change here does not change the source hash its outputs carry.

| Folder or file | What it does |
| --- | --- |
| `calib_study/` | scoring: bands, coverage and its interval, PIT, CRPS and energy score, inflation by *k*, matching, the envelope and crown-base truths, the check that refuses outputs made any other way |
| `calib_study/power.py` | operating characteristics: how often each verdict comes out if the ensembles are exactly calibrated |
| `helios/scene.py`, `helios/presets.json` | scenes, surveys, scanner files and survey noise for HELIOS++ 2.2.2 |
| `development_gate.py` | the registered spread gate, from the five simulated development clouds |
| `score_development.py` | scores the five frozen development trees, to test this code before the tag |
| `truth/` | the truth side: pinned downloads, the frozen draw, the truth tables of each track, gates G1 and G2, truth errors and counts ([what is there](../docs/calibration/TRUTH_TABLES.md)) |
| `scenes.py`, `track.py` | from truth tables and clouds to cells, and from a cell's folders to its tables and the registered tests. Trees that are not development trees are refused before the 0.2.0 tag |
| `virtual_report.py` | joins the simulated track's scores and writes its tables and tests, once, on the server |
| `track_check.py` | runs those scripts on the five development trees |
| `counts_provisional.json` | stand-in tree and cell counts for `power.py`, until the truth tables exist |

```
PYTHONPATH=study:src python -m calib_study.power study/counts_provisional.json --out oc.json
PYTHONPATH=study:src python study/score_development.py RUN REFERENCES out.json --arm M
```

`helios/scene.py` writes the input of HELIOS++ and runs it as an external program (`$HELIOS`). HELIOS++ has its own
licence (GPL and LGPL) and none of it is included. The leaves come from the separate GPL package leafgen-py.

**Status.** The presets are frozen (amendment A0). All registered single-tree flights are made
(`docs/calibration/RUN_LOG.md`). Confirmatory trees are being built and scored. Tests are `tests/test_study_*.py`. Their expected values are worked out by hand from the
registered text or taken from the cited papers.
