# Repeat-flight development diagnostic, 21 December 2026

Design recorded before running. This supplements A0 only. Leave the registered
pipeline, scoring, matching, thresholds and confirmation set unchanged.
Reuse the five development trees and fixed F1 meshes, HELIOS++ 2.2.2 and the
0.23 mrad LINZ-mid proxy. For replicates 1 through 10 set the trace seed to
20262000 + 1000 × replicate. This changes swath position, ray seed, strip
offsets and measurement noise. Keep all flights and report any failures.
Check each mesh against the earlier run. No new tree or leaf draws.

Compare the full-data crown seed and return centroid with the QSM stem
centre at 1.3 m. Also inspect a low-return centre using the coordinate median
of vegetation at 1–3 m above ground, requiring at least six returns from at
least two strips and a 90th percentile horizontal distance from the median
of at most 1 m. Abstain on insufficient support. This is a diagnostic for
isolated crowns. No ray object labels, known stem location or reference
heights in the estimators. Compare the crown return 99th percentile with
the peak, second highest and median of strip peaks against mesh height.
Use the same crown membership and terrain normalisation. Summarise within
tree before aggregating across trees. Describe flight variation separately
from the existing within-flight M results. No interval calibration or model
selection on these five trees.

## Observations

All 50 flights had unique phases and LAS digests. The wood, foliage and
scanner files matched the earlier 0.23 mrad run. All 50 matched crowns
passed an exact array check against the stage's assigned returns. The tool
in `tools/flight_landmarks.py` uses the same above-ground filter as make_spec
and checks strip support separately. The seed ground estimate varied from
−0.201 to +0.199 m over the flat-ground scenes.

Median absolute errors in metres over ten flights of each tree follow.
The first four columns use the same ground at the original seed. The final
four concern anchors before building a stem. The low column is conditional
on the support check.

| Tree | p99 | Peak | Second | Strip median | Seed | Centroid | Low | Supported |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 927e | .880 | .193 | .272 | .359 | .742 | .445 | .192 | 8/10 |
| 416a | .865 | .394 | .602 | .642 | 2.025 | 1.799 | .190 | 10/10 |
| 1390b | .271 | .102 | .154 | .206 | 3.130 | 3.202 | .301 | 6/10 |
| 1179 | .449 | .179 | .223 | .235 | 3.196 | 2.564 | .128 | 10/10 |
| 727 | .382 | .112 | .221 | .239 | 2.100 | 1.363 | .133 | 10/10 |

### Follow-up after seeing the flight diagnostics

Built 100 procedural models on the same data. Each pair used the same full
crown, seed ground, outline and procedural key. The comparison path supplied
the peak through a temporary height override labelled estimated and moved
the anchor to the low centre, with the centroid as a rendering fallback.
The normal build estimated lean and diameter again. We checked the actual
skeleton centre and diameter at 1.3 m. Height here is the estimated input,
not the maximum coordinate of the procedural mesh. These pairs are distinct
from the registered G and M ensembles.

| Tree | Stem baseline m | Stem trial m | DBH baseline cm | DBH trial cm |
|---|---:|---:|---:|---:|
| 927e | .630 | .198 | 7.501 | 8.372 |
| 416a | 1.918 | .299 | .745 | .830 |
| 1390b | 3.032 | .633 | 8.776 | 8.933 |
| 1179 | 3.020 | .272 | 2.096 | 2.332 |
| 727 | 1.924 | .259 | 1.300 | 1.498 |

Taking the median of the five tree medians, absolute height error fell
from .449 to .179 m and stem distance from 1.924 to .272 m. Peak height
was closer in 50/50 and built stem position in 48/50 flights. Among the
44 supported cases the built stem median was .263 m and maximum .670 m.
The six fallback cases had median 2.139 m and maximum 3.507 m. All four
unsupported 1390b flights stay in the table. Never give a fallback stem
the confidence of a supported one. Even supported hits may be understorey
or branches in a real stand.

DBH improved in only 8/50 paired builds. Keep peak height and the conditional
stem as diagnostics. Test a dedicated height input for rendering that keeps
the original allometric predictors fixed, plus explicit lean correction
at 1.3 m. Follow with outlier, terrain, understorey, neighbouring-crown and
multi-stem stress tests before any change of defaults. A raw peak can be
one noisy point. The fixed meshes and five repeatedly sampled individuals
cannot establish real-survey accuracy or calibrate a 90% interval. The
registered shortfalls remain open. No confirmation data were read.

The private flights archive has SHA-256
`9ed0b22bceada7882a1d78f6547da169aedf638387af26b0a024693d5d83c8e4`.
All 1,863 indexed files verified, including flight scripts, source archive,
LAS, work arrays, logs, measurements.json and built.json. Regenerate meshes
and ray text using the prior development inputs and flights.sh. The archive
omits those intermediate files and the transient procedural meshes.
