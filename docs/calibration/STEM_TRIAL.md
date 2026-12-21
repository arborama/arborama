# Separating the diameter predictor and the stem anchor

Development experiment on the same five individuals and ten repeat flights
per tree as [the flight diagnostics](FLIGHT_DIAGNOSTICS.md). Design recorded
before this follow-up. Hold the existing registered workflow fixed.

1. Keep the display peak and low-return support check. Predict diameter with
   the original p99 height, original area-based crown radius, form and allometry.
   Exclude any measured diameter from this override.
2. On the first build measure the actual horizontal offset of the model at
   1.3 m. When the low estimate is supported, subtract that offset from the
   target to position the base. Rebuild against the fixed returns and outline
   and check the resulting section. Leave unsupported centroid placements
   untouched. Ground is fixed within each flat test scene.
3. Measure diameter at 1.3 and 1.4 m. Compare the 1.3 m result against the
   reference. Report the effect of the 0.1 m difference in section height
   separately. No adjustment to the diameter with reference data. Also
   compare the supplied Palearctic temperate mixed preset as a sensitivity
   calculation on the same p99 and radius, without fitting or changing
   the global default. Use per-tree medians before aggregating.

## Results

All 100 additional procedural meshes built. Values below are median
absolute errors over ten flights for each individual. Baseline means
the original p99 and seed. Peak means the earlier peak-height and
low-centre trial. Revised uses the p99 predictor and second-pass anchor.
Regional compares the alternative prediction directly at nominal DBH.

| Tree | Baseline stem m | Peak stem m | Revised stem m | Baseline DBH cm | Peak DBH cm | Revised DBH cm | Regional cm |
|---|---:|---:|---:|---:|---:|---:|---:|
| 927e | .630 | .198 | .210 | 7.501 | 8.372 | 7.501 | .397 |
| 416a | 1.918 | .299 | .201 | .745 | .830 | .745 | 5.793 |
| 1390b | 3.032 | .633 | .417 | 8.776 | 8.934 | 8.776 | 6.232 |
| 1179 | 3.020 | .272 | .125 | 2.096 | 2.332 | 2.096 | 8.026 |
| 727 | 1.924 | .259 | .147 | 1.300 | 1.498 | 1.300 | 7.472 |
| Median | 1.924 | .272 | .201 | 2.096 | 2.332 | 2.096 | 6.232 |

Relative to the peak trial the stem improved in 41 of 50 paired flights,
with one tree worse on its median. The 44 supported stems had median
error .165 m and maximum .450 m. Their median model offset from the
estimated target fell from .207 to .010 m. The six unsupported placements
still had median error 2.139 m and maximum 3.507 m. Keep them separate.
Peak height errors were unchanged.

The display-height effect on diameter is reversible. The revised
diameter at 1.3 m differed from the original by at most .0001 cm to
four decimal places. The median absolute section difference between 1.3
and 1.4 m was .036 cm, maximum .059 cm. The larger remaining discrepancies
therefore need better tree-specific evidence or allometry. Switching
regions alone did poorly here. Avoid tuning on five individuals.

The tool is limited to controlled flat scenes with identical form and
crown radius. There is no measured-diameter override. A real scene needs
new ground sampling at the corrected anchor and explicit uncertainty
when low returns cannot identify a stem. No registered or production
estimator changed. Private study files include the two-pass driver, 50
paired rows, log and checksums under flights/stem_trial.
