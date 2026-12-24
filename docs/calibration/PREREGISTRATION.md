# Do the error bars hold? Pre-registration of a calibration study for Arborama's tree ensembles

*CC BY 4.0. Pre-registration, registered 20 December 2026 as tag `calibration-prereg-1`. No result of this study existed when it was registered.*

Arborama 0.1.0 (doi:10.5281/zenodo.25432653; all versions: doi:10.5281/zenodo.25432652) builds each tree from airborne LiDAR and labels every part of it **measured**, **estimated** or **guessed** (see `docs/evidence.md`). `arborama uncertainty` rebuilds a tree many times and redraws the guessed parts each time, which gives each output quantity a spread. This study tests whether those spreads are honest: does the true value fall inside the stated bands at the stated rate?

This document fixes the question, the data, the simulation design, the scoring, the recalibration and the pass/fail tests before any result is seen. Section 11 lists every change made after the commit, with its date.

---

## 1. Question

When Arborama gives a tree an 80% or 90% band for a quantity, does the truth fall inside that band about 80% or 90% of the time? The test is run on two kinds of truth:

- **exact virtual truth**: simulated airborne scans over open, measured 3D tree models;
- **real truth**: open terrestrial scans and field measurements of trees that were also flown with airborne LiDAR.

If the bands are wrong, how much would they have to widen (or could they narrow) to become honest? And should any evidence label change as a result?

### Closest prior work

We searched OpenAlex, arXiv and Crossref on 20 December 2026 with eight queries, screened 279 records by title and read 8 abstracts (Appendix A gives the databases, query strings and counts). Google Scholar, Scopus and Web of Science were not searched. In that search we did not find a published test of whether the uncertainty attached to a reconstructed tree is calibrated against truth, using coverage, probability integral transform (PIT) histograms and the continuous ranked probability score (CRPS). The closest work we found:

- Verhoeven, Casella, Åkerblom and Raumonen (2026) propagate LiDAR measurement uncertainty to tree metrics from quantitative structure models (QSMs), on three trees. They assess precision, not agreement with the true tree.
- Parkan and Tuia (2018) give each point of an airborne-LiDAR crown segment a shape probability from ensembles of similar segments, and compare the filtered segments with manual ones. They do not test whether the probabilities hold at their stated rates.
- Calibrated uncertainty has been tested for area-level and map-level biomass predictions, for example prediction intervals from airborne LiDAR plots (Mukhopadhyay et al. 2024) and interpolated spaceborne LiDAR biomass (Young and Keshav 2026). These predict a number per plot or pixel, not a reconstructed tree.
- Bermudez et al. (2026) estimate tree-level biomass in cities from airborne LiDAR and optical data, using two-dimensional crowns.
- Simulating airborne scans over measured tree models is established and is not claimed here. Schäfer et al. (2023) found that real-tree models (point clouds from drone scans) and simplified tree models gave different simulated metrics. See also their reproduction data (Schäfer et al. 2023, doi:10.35097/1337, CC BY 4.0) and HELIOS++ (Winiwarter et al. 2022).
- Paired airborne and terrestrial scans are not all from forests: Wilkes et al. (2018) paired them for urban trees in Camden, London.

### What this study does

- applies a coverage test to reconstructed tree structure;
- scores the crown envelope per height band and per compass sector;
- reports results separately for each evidence label;
- releases the scoring code and tables as an open benchmark.

## 2. Hypotheses

These are directional predictions. Section 8 holds the pass/fail decisions. Every result is published, whichever way it falls. Terms used here (primary virtual cell, verdict, underpowered, *k*) are defined in sections 6 to 8. Each hypothesis is either **supported** or **not supported** by the rule given.

- **H1. The guessed-only bands are too narrow.** Arm G, DBH, 90% band. Supported if the upper end of the 95% interval for coverage is below 0.85 in all three cells: the primary virtual cell under F1, under F2, and the Weiser decisive cell.
- **H2. Bands on measured quantities are close on virtual truth.** Arm M. Supported if height and overall crown radius both get the verdict "calibrated" on the primary virtual cell under both F1 and F2.
- **H3. Trunk position and DBH are the most overconfident.** Arm M. The quantities scored on the Weiser track are ranked by *k* fitted on all Weiser plots (section 8c). A quantity that cannot be recalibrated because it needs *k* > 10 ranks above every fitted value. Zero-width quantities are left out. Supported if no other quantity has a *k* strictly greater than the smaller of the two *k* values for trunk position and DBH.
- **H4. Real flights are harder than simulated ones.** Arm M. Primary test: the Munich paired comparison on given segments (section 7.3), which scores the same trees simulated and flown, with the same segment on both sides. For each quantity scored on both sides, D_q is the mean over paired trees of (tree-level 90% coverage on the flown side minus that on the simulated side), with a 95% interval from 2,000 resamples of projects (seed `20261220`). A quantity is "lower on the real flight" if the upper end of that interval is below 0. Supported if more than half of the quantities scored on both sides are lower on the real flight. Secondary, not tested: the same comparison with Arborama's own crown stage on the flown side; the Weiser track on the authors' given segments against the virtual single-tree cell (LINZ-mid, F1); and the Weiser track against the stand scene.
- **H5. Filled parts of the envelope are worse.** Uses the point error of the ensemble median, so it works in both arms. Primary virtual cell, F1 (F2 reported). Within each decile of relative height (from the truth height), the median absolute radius error is computed separately for band-sector cells labelled *profile* and *measured* (section 3). D is the mean, over deciles with at least 20 cells of each label, of (profile median minus measured median), weighted by the smaller of the two cell counts. Supported if the 95% interval for D (2,000 resamples of trees, seed `20261220`) lies above 0. Second part: E is the median absolute radius error in deciles 1 to 3 minus that in deciles 4 to 10, all labels. That part is supported if the 95% interval for E lies above 0. Coverage by label is reported for arm M.
- **H6. Density matters.** Arm M, F1, both sources, LINZ-mid against LINZ-mid-6 (the same simulated clouds thinned to 6 pts/m², section 7.1). For each scored quantity, R is the mean CRPS on LINZ-mid-6 divided by the mean CRPS on LINZ-mid (energy score for trunk position). A quantity is "worse at low density" if the 95% interval for R (2,000 resamples of trees, seed `20261220`) lies above 1. Supported if more than half of the scored quantities are worse. LINZ-low against LINZ-mid is reported as a whole-preset effect (density, angle and scanner together) and tests nothing.

**Power.** If H2 is not supported and a cell it needs is labelled underpowered (section 8b), the result is reported as "not supported (underpowered)".

## 3. Quantities scored and their evidence labels

Arborama runs from **airborne LiDAR only** in every track. No inventory record is given to it, so no value can be read straight from the truth. The labels below are the ones Arborama assigns in that mode (`src/arborama/trees/procedural.py`). Results are reported per label, using the label each tree actually received.

| Quantity | Model definition | Evidence label (airborne-only) |
|---|---|---|
| Height | 99th percentile height of the tree's returns above its stem's ground | measured (guessed if fewer than 20 usable returns) |
| Crown base | 5th percentile height of returns above 1 m; growth-form default if fewer than 40 returns | estimated, or guessed when returns are sparse |
| Overall crown radius | CHM crown outline (circle of equal area), else the 95th percentile radius of returns | measured (guessed fallback when there is neither outline nor returns: a quarter of the height) |
| Radius per band and sector | see "Envelope scoring operator" below | three classes per model band-sector: *measured*, *blended* (blended towards the profile, or filled by circular interpolation between sectors) and *profile* (filled from the growth-form profile) |
| Trunk position (x, y) | centre of the model stem at the height the truth position refers to (section 7) | estimated (crown seed in the canopy height model) |
| DBH | model stem diameter at the **truth source's measuring height**: 1.3 m for Wytham, TreeML and Weiser, 1.4 m for Christchurch | estimated (allometry, Jucker et al. 2017) |
| Wood volume, branches over 5 cm | sum of π r² L over model segments with diameter of 5 cm or more (after Demol et al. 2022) | guessed (branching) |
| One-day shadow area | see the definition below, in m²·h | guessed (leaf layout and density) inside a measured envelope |

The model crown base is Arborama's own estimator and includes any stem returns; that is part of what is tested. The truth crown base uses one stem-removal rule on every track (below).

**Envelope classes.** In 0.1.0, `procedural.Envelope` uses bands relative to the crown (from crown base to top), blends bands with 12 to 20 returns towards the profile (weight = count / 20), and fills sectors with no returns by circular interpolation. The exact thresholds of the tagged 0.2.0 code are copied into A0. Each model sample point (below) carries the class of the model band-sector it was generated in. A scored cell takes the class held by most of its model sample points. Ties go to the less measured class (profile before blended before measured). A cell with no model points takes the class of the model band-sector that contains the cell's mid-height and mid-bearing, measured about the model stem. If that point is outside the model crown, the cell is classed *outside crown* and reported on its own.

**Envelope scoring operator (model and truth alike).**

- **Cells.** 1 m height bands above ground and 16 sectors of 22.5°, numbered from grid north, around the vertical line through the **true** stem position (section 7). Model and truth radii are both taken in this frame, so position error is included. A shape-only variant, with each centred on its own stem, is secondary.
- **Samples.** On the virtual track, model surfaces and reference surfaces are both sampled uniformly by area at 400 points per m², with fixed seeds. On the real tracks, the truth is a terrestrial point cloud. It is thinned to one point per 0.05 m voxel (the point nearest the voxel centre), and the model samples are thinned the same way.
- **Which model surfaces.** In leaf-on cells (F1, F2, Weiser, Christchurch) the model samples are the leaf cards at their opaque area plus the branch and stem cylinders. In leaf-off cells (W and Munich) the model samples are the branch and stem cylinders only, because the truth there has no leaves. Arborama still builds its leaf cards; they are left out of the samples. The same rule applies to the secondary virtual crown-radius truth (section 7.1).
- **Radius.** The 95th percentile of the horizontal distances of the cell's samples from the stem line.
- **When a cell counts.** It is scored only if the truth holds at least 10 samples in it (0.025 m² of surface at 400 per m²).
- **Empty model cells.** A counted cell with no model samples has a model radius of 0. The number of such cells is reported.

A known residual difference in leaf-off cells: model wood is generated down to fine twigs, while reference QSMs and street-side scans miss some fine twigs. It is reported, not corrected.

**Crown base truth: one stem-removal rule.** On every track the truth crown base is the 5th percentile height, above 1 m, of truth samples after removing stem samples. A sample is a stem sample if it lies within (stem radius at its height + 0.10 m) of the stem axis. The axis and radius come from:

- virtual track: the reference stem cylinders (branch order 0);
- Munich: the TreeQSM stem cylinders (branch order 0);
- Weiser: circles fitted to the thinned TLS cloud in 0.5 m height slices, starting at 1.3 m from the authors' stem position and moving up. Each slice uses the points within 1 m of the previous centre and is accepted if the RMS residual of the circle fit is below 0.05 m. Above the last accepted slice the axis continues vertically from the last centre with the last radius. Leaning stems are therefore followed as far as the stem can be fitted.

Branch topology is no longer used on the virtual track, so all three tracks use the same geometric rule.

**One-day shadow area.**

- The tree's shadow on flat ground, rasterised at 0.25 m.
- Summed every 30 minutes over the local summer solstice (21 June north of the equator, 21 December south), at the tree's real latitude, while the sun is at least 10° up.
- The model's leaf cards count as discs of their opaque area, as in `shade_area`.
- Shadow truth is computed once per reference tree, from its explicit leaves (opaque at their area) and its wood (opaque). The same truth is used for F1, F2 and every preset. Shadow area is not scored in wood-only (W) cells or in Munich, because the leaf-off truth has no leaves.

**Code changes before any run.** The study needs changes to Arborama 0.1.0. They will be released and tagged as Arborama 0.2.0 before any confirmatory tree is built, and the tag, commit and version DOI are recorded in A0.

- **Measuring height.** 0.1.0 reports DBH at 1.4 m only. 0.2.0 adds a `dbh_height_m` setting.
- **More quantities.** 0.1.0 records leaf area, wood volume, shade at two sun elevations, sky-through and DBH. 0.2.0 adds the rest of the table above, including the stem centre at a given height and the class of each envelope band-sector.
- **Separate surfaces.** 0.2.0 exports leaf cards and wood cylinders separately, so the scoring code can sample wood only in leaf-off cells. This changes no build.
- **Members.** 32 members per tree (the 0.1.0 default is 8).
- **Arm M.** Each member can also resample the airborne returns (section 5). This changes the README line "varying only their guessed parts", which 0.2.0 updates.
- **Band definition.** Bands use the quantile rule in section 6.

## 4. Data

Only openly licensed data is used, in every part of the study, including setting up and tuning. Each source is credited wherever its values appear.

| Source | Use | Licence | Cite and credit |
|---|---|---|---|
| Wytham Woods TLS and QSMs, Zenodo record 7307956 (v1.0, 2022) | Virtual track: reference trees; QSM run spread for Munich truth error | CC BY 4.0 | Dataset: Calders et al. (2022), *Terrestrial laser scanning data Wytham Woods: individual trees and quantitative structure models (QSMs)*, v1.0, doi:10.5281/zenodo.7307956. Paper, as the record asks: Calders et al. (2022), *Ecological Solutions and Evidence* 3(4): e12197, doi:10.1002/2688-8319.12197 |
| TreeML-Data, Figshare collection 6788358 | Virtual track: reference trees; Munich track: truth | CC0 (every item, per the Figshare API; the collection's DataCite record lists CC BY 4.0, and we credit the authors in either case) | Yazdi et al. (2024), *Scientific Data* 11: 28, doi:10.1038/s41597-023-02873-x; doi:10.6084/m9.figshare.c.6788358 (both cited, as the authors ask). Its tree models were fitted with TreeQSM 2.4.1 (Raumonen and Åkerblom 2022, doi:10.5281/zenodo.6539580) |
| Weiser et al. multi-platform forest scans, PANGAEA 942856 (version 2) | Weiser track: ALS input, TLS, ULS and field truth | **CC BY-SA 4.0** | Weiser et al. (2022), *Earth System Science Data* 14: 2989–3012, doi:10.5194/essd-14-2989-2022; data set doi:10.1594/PANGAEA.942856 |
| Bavarian airborne laser points (Laserdaten), DGM1, LoD2 buildings | Munich track: ALS input; registration check | CC BY 4.0 | "Geobasisdaten: Bayerische Vermessungsverwaltung – www.geodaten.bayern.de (Daten verändert), Lizenz: CC BY 4.0" |
| Christchurch City Council, Tree (OpenData), ArcGIS item 0c557c04453e435ba1e50389db0ede90 | Christchurch check: noisy reference | CC BY 4.0 (licence on the item) | "Christchurch City Council, Tree (OpenData), CC BY 4.0", with the item link and snapshot date |
| Christchurch LiDAR 2024–25 (LINZ Data Service) | Christchurch check: ALS input (primary) | CC BY 4.0 | Environment Canterbury, via Toitū Te Whenua LINZ. The credit line is copied from the LINZ Data Service layer page when the data is pinned and recorded in A0 |
| Christchurch, Canterbury 2020–2021, doi:10.5069/G9KD1W3T | Christchurch check: ALS input (secondary); LINZ-mid density statistics | CC BY 4.0 | Christchurch City Council (sponsor), Environment Canterbury and Toitū Te Whenua LINZ; captured by Landpro; distributed by OpenTopography (DataCite record checked 20 December 2026) |
| Christchurch and Ashley River, Canterbury 2018–2019, doi:10.5069/G91J97WQ | LINZ-low preset statistics only | CC BY 4.0 | Environment Canterbury (sponsor) and Land Information New Zealand; captured by Aerial Surveys; distributed by OpenTopography (DataCite record checked 20 December 2026) |
| Auckland Part 1, New Zealand 2024, doi:10.5069/G9HH6H8T | LINZ-mid preset statistics; one-block shade breakdown | CC BY 4.0 | Ministry for the Environment (sponsor), Toitū Te Whenua LINZ and Regional Software Holdings Limited; captured by Woolpert; distributed by OpenTopography (DataCite record checked 20 December 2026) |
| AHN4 sample tiles | AHN4-like preset statistics only (from file headers) | CC0 1.0 (confirmed on PDOK or ahn.nl at the time of use and recorded in A0) | Actueel Hoogtebestand Nederland |
| USGS 3DEP sample tiles | 3DEP-like preset statistics only (from file headers) | public domain | U.S. Geological Survey 3D Elevation Program |
| HELIOS++ 2.2.2 | Simulated airborne scans | GPL-3.0-or-later / LGPL-3.0-or-later | Winiwarter et al. (2022). Run as an external program and never bundled with Arborama's MIT code. Its output point clouds are not bound by its licence. |
| LeafGen v1.0.0 (github.com/InverseTampere/leafgen) | Explicit leaves on reference trees, through a Python port (section 7.1) | GPL-3.0 (code); its example data CC BY 4.0 (derived from Wytham Woods) | Mönkkönen, Van den Broeck, Ali-Löytty, Calders and Raumonen (2025), and the code release Mönkkönen (2025), doi:10.5281/zenodo.15518679. The port is a derivative of LeafGen, so it is GPL-3.0, released as its own package and never bundled with Arborama's MIT code. GNU Octave running the original code is the fallback. The generated leaf meshes are released, so the benchmark can be rerun without either. |

**Sources not used, and why.**

- **BioDiv-3DTrees** (doi:10.25625/8PB1IF, CC BY 4.0) is held in reserve. Its tree models come as one 108 GB archive that cannot be read in parts.
- **ForestSemantic** is not used because of its CC BY-NC-ND licence.
- **The Christchurch and Selwyn 2015 epoch** is not used. Its licence is listed differently in two places (CC BY 3.0 NZ against CC BY 4.0).

**Pinning.** Every remote file is recorded with its URL, size, sha256 and Last-Modified date when it is fetched. The Bavarian tiles can be replaced batch by batch, and the Auckland 2024 set is marked as subject to update, so the pinned copy is the one scored. The Christchurch tree layer changes daily, so one dated snapshot is frozen, hashed and used throughout.

**Changes to sources.** Every released file says how its source was changed (thinned, clipped, filtered, resampled), as CC BY 4.0 and CC BY-SA 4.0 require.

## 5. Two ensemble arms (32 members each)

Each tree is built 32 times in each arm, with fixed seeds. Both arms run from the Arborama 0.2.0 tag.

- **Arm G (guessed only, as in Arborama 0.1.0).** Each member redraws the parts that 0.1.0 varies:
  - the growth-model seed, which sets branching and leaf layout;
  - the leaf texture;
  - the DBH allometry residual (s = 0.45 in log units for single trees, Jucker et al. 2017);
  - foliage density, where it is guessed.

  Height, crown base, overall crown radius, the model envelope and trunk position are held fixed. The scored radius per band and sector is still expected to vary, because it is taken from the member's own branches and leaf cards, which change with the growth-model seed and leaf layout. Which quantities are scored in arm G is decided by the spread gate below, not assumed. The expected result is that DBH, wood volume, shadow area and radius per band and sector are scored, and height, crown base, overall crown radius and trunk position are zero-width.

- **Arm M (guessed parts plus measurement noise).** Each member also resamples the airborne returns around the tree:
  - **Pulses.** Every pulse within 10 m of the tree's crown outline from the full-data build (the tree's own returns and its neighbours') is resampled with replacement, keeping every return of a pulse together. A pulse is identified by its GPS time; where GPS time is missing, single returns are resampled.
  - **Rebuild.** From the resampled pulses the member rebuilds the local canopy height model, then re-runs crown outline, crown seed and segmentation inside that buffer. The member's tree is its crown whose seed is nearest the full-data seed. If no member crown has a seed within 5 m of it, the member counts as failed.
  - **Estimators.** The same estimators a normal build uses are then re-run on the member's segmented returns: height, overall crown radius, crown base, envelope and trunk position. DBH follows from the member's height and crown diameter, plus the allometry residual.
  - **Given segments.** Where a track uses given tree segments (sections 7.2 and 7.3), the member resamples only the pulses in that segment and skips segmentation.
  - **No tuned parameters.** The bootstrap has none, so nothing in arm M is fitted to any truth.
  - **Strip variant (secondary).** Resampling whole flight strips (point source ID) is run as a secondary variant on trees covered by three or more strips.
  - **A known weakness.** The bootstrap is known to understate the spread of extreme percentiles, such as the 99th-percentile height. The study measures how much that matters.

**Spread gate (both arms).** Before A0 is filed, a unit test builds both arms on five development trees (section 7.1) under LINZ-mid, F1, and computes each quantity's member standard deviation on the quantity's scale (section 6). A quantity is scored in an arm only if its member standard deviation is above zero on all five trees. Otherwise it is zero-width in that arm: it gets point error only, because a zero-width band cannot be calibrated. A0 records the result for every quantity and arm.

**Failed members.** A member that fails to build is dropped. A tree is scored if at least 28 of its 32 members build; otherwise it is excluded and counted. The failure rate is reported for each quantity and track, and a sensitivity analysis repeats the main results on trees with all 32 members.

## 6. Bands and scores

**Bands.** The central 50%, 80% and 90% bands are taken from the n member values (n = 28 to 32) with the Weibull plotting-position quantile: Hyndman and Fan (1996) type 6, `numpy.percentile(..., method="weibull")`.

- **Why type 6.** If the truth and the members are exchangeable, the 90% type-6 band covers the truth about 90% of the time.
- **Why not the numpy default.** The default (type 7) band covers only about 85% for a perfectly calibrated 32-member ensemble. That would put a calibrated model on the edge of the pass window.

**Trunk position.**

- **Centre.** The coordinate-wise median (east and north separately) of the members' positions.
- **Band.** A disc around that centre. Its radius is the type-6 quantile of the leave-one-out distances: for each member, its distance to the coordinate-wise median of the other members.
- **Covered** if the truth's distance from the centre is at most the disc radius.
- **PIT** is the randomised rank of the truth's distance among the leave-one-out member distances.
- **Score.** The fair energy score (Gneiting et al. 2008) replaces CRPS.
- Per-axis (east and north) bands are reported as a secondary analysis.

**Scale of each quantity.** Inflation (section 8c) and the truth-error adjustment (section 7) work on this scale.

| Quantity | Scale |
|---|---|
| Height, crown base | additive (metres) |
| Trunk position | distances from the centre, scaled about it |
| DBH, wood volume, shadow area | log. These are positive by construction; a member value of 0 or less counts as a failed member |
| Overall crown radius, radius per band and sector | log of (radius + 0.1 m), because an empty cell has radius 0 |

**Tree-level coverage.** For scalar quantities, a tree's coverage is 1 if the truth is in the band and 0 if not. For the envelope, it is the mean of the cell indicators over the tree's counted cells, so each tree has equal weight. Relative height uses the truth height. Pooling all cells with equal weight is secondary. On the Weiser track a tree's coverage is also averaged over the thinning replicates in which it is scored (section 7.2).

**Coverage estimate and interval.** The estimate p̂ is the mean of the n tree-level coverages. The 95% interval is the Wilson score interval (Wilson 1927) with an effective sample size n_eff:

- **Clusters.** DE = 1 + (m̄ − 1) ρ̂, where m̄ = Σ m_j² / Σ m_j over the clusters j (plots on the Weiser track, projects in Munich), and ρ̂ is the one-way ANOVA estimate of the intraclass correlation of the tree-level coverages, set to 0 if negative (Kish 1965). On the virtual track each tree is its own scene, so DE = 1.
- **Effective sample size.** n_eff = min(N_ind, n · p̂(1 − p̂) / s²) / DE, where s² is the variance of the n tree-level coverages (divisor n) and N_ind is the total number of 0/1 indicators averaged (cells, replicates). If s² = 0, n_eff = N_ind / DE.
- **Why this form.** For binary tree-level coverages s² = p̂(1 − p̂) exactly and N_ind = n, so n_eff = n / DE, the usual design-effect rule. For averaged coverages (envelope cells, thinning replicates) the formula uses their actual variance, so the interval is neither too wide nor too narrow because of the averaging.

**Scores, for every quantity, arm, track and cell:**

1. **Coverage** of the 50%, 80% and 90% bands, with the interval above.
2. **PIT histograms.** The randomised rank r of the truth among the n + 1 values (ties broken at random) becomes u = (r − 1 + U) / (n + 1), with U drawn from Uniform(0, 1). u is shown in 10 equal bins (Hamill 2001; Gneiting, Balabdaoui and Raftery 2007). A chi-square uniformity statistic is reported but decides nothing.
3. **CRPS**, using the fair estimator for finite ensembles (Ferro 2014; Gneiting and Raftery 2007), in the quantity's units, and relative to the mean absolute error of the ensemble median.
4. **Point error** of the ensemble median: bias, mean absolute error and RMSE.
5. **Envelope error:** median absolute radius error and coverage per cell, by decile of relative height and by envelope class.
6. **Bias against spread.** On the quantity's scale: bias is the median over trees of (ensemble median − truth); spread is the median over trees of the half-width of the 90% band; their ratio is reported.

CRPS, point error and bias intervals come from 2,000 resamples of trees (virtual track) or of plots and projects (real tracks), seed `20261220`. They are descriptive and decide nothing.

## 7. Tracks

**Leaf-on and leaf-off results are never pooled.** Each track and cell is reported on its own.

**Truth error.** Truth is not exact on the real tracks. For each real-track truth source an error σ is fixed from truth-only comparisons, never from Arborama output. Each member then gets an independent draw with that σ, with a fixed seed, before bands are taken. Draws are normal on the quantity's scale (section 6) unless the table says otherwise. Coverage with this adjustment is **primary**. Raw coverage is reported beside it. Where σ = 0 the two are identical.

| Track | Quantity | σ |
|---|---|---|
| Virtual | all | 0. The truth is the scene itself, so it is exact. The spread over Wytham's 10 QSM runs is reported as the noise in the reference against the real tree. |
| Weiser | height (TLS) | standard deviation of (TLS − ULS height) on trees with both, divided by √2 |
| Weiser | DBH (TLS) | standard deviation of (log TLS − log tape DBH) on trees with both, divided by √2 |
| Weiser | overall crown radius (TLS) | standard deviation of [log(r_TLS + 0.1 m) − log(r_ULS + 0.1 m)] on trees with both clouds, divided by √2, where r_ULS is the same equal-area operator applied to the per-tree ULS cloud |
| Weiser | crown base (TLS) | standard deviation of (TLS − field hypsometer crown base) on trees in the six field plots, divided by √2 |
| Weiser | trunk position (TLS) | if the inventory tables give stem positions: for each axis, the standard deviation of (TLS − field position) after removing each plot's mean offset, divided by √2, drawn independently per axis. If they do not: 0, a stated limitation |
| Weiser | radius per band and sector | 0: no independent repeat measurement per cell. A stated limitation |
| Munich | DBH | 0.042 in log units: ln(1.043), from the deviation of about 4.3% (1.5 cm) against manual measurement that Yazdi et al. (2024) report for their sample trees. The paper does not say whether this is a standard deviation, a mean absolute deviation or a bias; we assume it is one standard deviation. The manual values are taken as exact, so this is not divided by √2 |
| Munich | wood volume (TreeQSM) | the pooled within-tree standard deviation of log wood volume (branches over 5 cm) across the 10 QSM runs of every eligible Wytham tree (section 7.1): the square root of the mean, over trees, of the variance across runs |
| Munich | crown base (TreeQSM branch cylinders) | the pooled within-tree standard deviation, in metres, of the crown base truth operator (section 3) applied to each of the 10 Wytham QSM runs of every eligible Wytham tree |
| Munich | height, radius per band and sector, trunk position | 0: no independent repeat measurement. A stated limitation |
| Christchurch | height | uniform ±0.5 m (rounding to whole metres), added in metres |
| Christchurch | overall crown radius | uniform ±0.25 m, added in metres. CrownSpread is read as a diameter rounded to whole metres, so the radius is uncertain by half of ±0.5 m. In the sensitivity analysis that reads CrownSpread as a radius, ±0.5 m |
| Christchurch | DBH | 0 |

- **Where the draw is added.** Uniform draws are added to each member value in metres, before the value is put on the scale of section 6. A member radius below 0 after the draw is set to 0.
- **Assumptions.** Dividing by √2 assumes the two methods have equal error. The Wytham QSM run spread measures only the spread from fitting QSMs, on a different scanner, forest and TreeQSM version from TreeML, so it is a lower bound on the TreeML model error. Both are stated as assumptions.
- **When.** The Weiser and Munich σ values are filed as amendment A1 when the truth tables are hashed, before any Arborama output is joined to them. The Wytham-derived values use the Wytham data only.

**Matching, for every track where Arborama runs its own crown stage.**

- **Who enters.** Every truth stem with a known position in the scene enters the assignment, not only the stems that are scored. On Weiser this is every tree in the authors' tree tables with a stem position, whatever clouds it has. In Munich it is every TreeML tree in the project, including development trees, trees without a TreeQSM model and trees removed by G2. In Christchurch it is every Current record inside the flight footprint, not only the sampled ones. Every Arborama crown in the scene enters too.
- **Pairing.** Truth stems and crowns are paired one to one by the Hungarian method, minimising the total horizontal distance from truth stem to crown seed (full-data build). Pairs more than 5 m apart are not allowed. Only pairs whose truth stem is in the scored set are scored, so a scored stem cannot take the crown that belongs to an unscored neighbour.
- **Reported beside each coverage figure:** unmatched scored truth trees by height third (from truth height), unmatched crowns, and crowns whose outline holds two or more truth stems.
- **Sensitivity analysis:** unmatched scored truth trees counted as not covered.
- **Virtual single-tree scenes.** The scored crown is the one whose seed is nearest the true stem. Trees with no crown are excluded and counted; trees split into several crowns are counted and scored on the nearest crown. Sensitivity analysis: both counted as not covered.
- Streets also hold trees that are in no truth set (private trees, unscanned trees). Their crowns are unmatched; this is reported, not corrected.

**Trunk position height.** The model stem centre is taken at the same height above ground as the truth position: 1.3 m on the virtual track; the height in the Weiser authors' definition of their TLS stem position (recorded in A0); the stem base for Munich and Christchurch, whose positions are base points (confirmed from the sources' descriptions in A0).

### 7.1 Virtual track (exact truth)

**Reference trees.** 230 Wytham Woods trees and 230 TreeML trees, drawn with seed `20261220`.

- Each pool is split into thirds by height. Within each third the trees are put in a random order with the seed. The first 10 in each third are **development trees** (30 per source). The next 67, 67 and 66 trees (from tallest third to lowest) are **confirmatory trees** (200 per source).
- Development trees are used to build and test Arborama 0.2.0, the LeafGen port and the scoring code. Confirmatory trees are not built by Arborama until the 0.2.0 tag is final. Only confirmatory trees enter any test.
- *Wytham:*
  - trees inside the 1.4 ha study area with DBH of at least 10 cm ("eligible Wytham trees");
  - trees flagged in the authors' own summary table are excluded;
  - optimised run 1 of each tree is the reference;
  - the spread over its 10 runs is reported as the noise in the reference itself, and sets the Munich QSM truth error (section 7).
- *TreeML:* drawn from all 40 projects, among the 3,755 trees in the main dataset (the authors' "trashtree" files excluded) that have a TreeQSM model (3,744 according to Yazdi et al. 2024; the count of model files found is recorded in A0). The 30 TreeML development trees are left out of the Munich scored set.

**Truth taken from each reference tree.**

| Quantity | Truth |
|---|---|
| Height | top of the reference tree (wood and leaves) above the ground |
| Crown base | section 3: 5th percentile height, above 1 m, of reference surface samples (400 per m², leaves where present and wood) after the stem-removal rule, using the reference stem cylinders |
| Overall crown radius | primary: radius of the circle with the same area as the reference tree's vertical crown projection (wood and leaves where present, rasterised at 0.25 m). Secondary: 95th percentile horizontal radius of the reference surface samples about the truth stem, with wood-only model samples in W cells (section 3) |
| Radius per band and sector | the envelope operator in section 3 |
| Trunk position | centre of the reference stem at 1.3 m |
| DBH | reference stem diameter at 1.3 m |
| Wood volume | sum of π r² L over reference cylinders of at least 5 cm diameter |
| Shadow area | section 3, from the explicit leaves; leaf-on cells only |

**Tree and foliage representation.** Wytham and TreeML were scanned leaf-off. Schäfer et al. (2023) found that the way trees are represented changes simulated results, so representation is a factor with two leaf-on levels and one leaf-off level.

- **F1, explicit leaves:** leaf meshes placed on the reference wood with the LeafGen QSM direct method, through the validated Python port (below). Its version and settings are recorded in A0.
- **F2, voxel foliage:** the **same** leaves turned into a 0.5 m leaf area density grid (HELIOS++ voxel loader). The grid is used only as HELIOS++ input. F1 and F2 then differ only in how the leaves are represented to the scanner, and they share one truth. A shadow truth computed from the voxel grid is reported as a secondary sensitivity analysis.
- **W, wood only:** no leaves, the leaf-off level.
- **Leaf angle:** spherical distribution.
- Arborama's own leaf cards are never used as truth, because that would be circular.

**Total leaf area per tree.** Crown projection area times a leaf area index (LAI) drawn uniformly, with seed `20261220`, from a range fixed now from published measurements. Shadow coverage is reported by tercile of LAI.

- **Wytham trees: 2.8 to 5.9.** Brown et al. (2024) measured Wytham Woods with leaf-on digital hemispherical photography at ten 20 m × 20 m plots on 20–22 July 2021. Their plant area index ranged from 4.50 to 6.92 (their Table 2), and plant area index exceeded LAI by 18% to 61% (their Table 3). Every plot's LAI therefore lies between 4.50 / 1.61 = 2.80 and 6.92 / 1.18 = 5.86, which sets the range. Their mean LAI, about 4.0, lies inside it.
- **TreeML trees: 1.2 to 4.7.** The main TreeML genera are those with at least 5% of the trees in Parhizgar et al. (2025, Table 1), which covers 3,283 TreeML trees: *Tilia* (816), *Acer* (745), *Platanus* (509), *Robinia* (495), *Populus* (275) and *Aesculus* (256). The range runs from the lowest to the highest LAI reported for urban trees of these genera in three studies from southern Germany, all by hemispherical photography in summer:
  - Moser-Reischl et al. (2021), six cities including Munich: LAI at 20 cm DBH of 1.2 (*Robinia*), 2.0 (*Platanus*), 2.2 (*Aesculus*) and 2.2 (*Tilia*);
  - Rahman et al. (2019), Munich street trees: mean LAI 3.64 (*Tilia cordata*, 10 trees) and 2.61 (*Robinia pseudoacacia*, 10 trees);
  - Moser-Reischl et al. (2025), 15 urban species: the highest maximum LAI was 4.7 (*Tilia cordata*), as stated in the article's abstract.
- **Stated limits.** No value for *Acer* or *Populus* was found in the sources above, so the range is assumed to cover them. Brown et al. report LAI per unit of ground in a closed canopy, which is used here as LAI per unit of crown projection. Hemispherical photography differs between studies, and Moser-Reischl et al. (2025) note that their values need a correction factor. Because of these limits, the shadow verdict is not a headline calibration claim (section 8b).

**LeafGen port and its validation.** The study runs LeafGen's QSM direct method through a Python port written for it, so the benchmark needs no MATLAB. Before it is used, and before A0 is filed, the port must pass this test against LeafGen's own output:

- **Reference output.** LeafGen v1.0.0 (doi:10.5281/zenodo.15518679), unmodified, run in GNU Octave (version recorded in A0) on: (i) the example tree in the repository's `src/example-data`, with the settings of the published demo script `main_qsm_direct.m`; and (ii) five Wytham development trees, with the study's F1 settings. Ten runs per tree, with different seeds. Any change needed only to make the code run in Octave is listed in A0 and must not touch the method. Any foliage output files the LeafGen authors have published for these inputs are added to the reference.
- **Port output.** Ten runs per tree with the same inputs and settings.
- **What is compared.** For each run, leaf-area-weighted distributions of: leaf centre height relative to tree height; horizontal distance of the leaf centre from the stem axis, relative to crown radius; leaf normal inclination; leaf normal azimuth; and single-leaf area. Also total leaf area, leaf count, the number of intersecting leaf pairs, and leaf area per 0.5 m voxel.
- **Pass rule.** All of these, on every tree:
  - total leaf area of every port run is within 1% of the set total;
  - for each distribution, the two-sample Kolmogorov–Smirnov statistic between the pooled port leaves and the pooled reference leaves is no larger than the 95th percentile of the statistics between pairs of single reference runs (45 pairs);
  - for each distribution with a target set by the user, the statistic between the port's realised leaves and the target is no larger than the largest such statistic among the reference runs;
  - the mean leaf count of the port runs lies within the range of the reference runs;
  - the median correlation of voxel leaf area between single port runs and single reference runs (100 cross pairs) is at least the 5th percentile of the correlations between pairs of single reference runs;
  - no port run has more intersecting leaf pairs than the most in any reference run.
- **If it fails.** The port may be fixed and retested on the same trees (development trees only). If it has not passed when A0 is due, F1 runs the original LeafGen code in GNU Octave instead, and A0 records this.
- **Release.** The test, its results and the reference outputs are released with the port.

**Simulation design (HELIOS++ 2.2.2).**

- **Scene.** One tree at a time on a flat 60 m × 60 m ground plane.
- **Flight.** Three parallel strips from a fixed-wing platform. The tree's position across the swath is drawn uniformly, so scan angles vary between trees.
- **Classification.** Points are classified from the hit object (ground = 2, tree = 5). This perfect classification is a known simplification of the virtual track.
- **Survey noise.** Ranging noise, platform position noise and between-strip offsets are set from each source survey's stated accuracy (or, where none is stated, from the specification the survey was flown to), by this rule: stated 95% values are divided by 1.96 to give 1σ; the vertical 1σ is split equally in variance between ranging noise and platform vertical position noise; the horizontal 1σ is platform horizontal position noise; attitude noise is 0; each strip gets one constant 3D offset drawn from a normal distribution with the stated between-strip (relative) accuracy as 1σ per axis. The figures and their sources are recorded in A0.
- **Output.** LAS 1.4 with GPS time, scan angle, return number and a point source ID per strip.

**Presets.** Density, scan-angle range, maximum returns and flying height come from measured file headers of open tiles, not from nominal specifications. Density is always all returns of every class per m². Values measured so far:

| Preset | Target (all returns) | Scan angle | Basis |
|---|---|---|---|
| LINZ-mid (**primary**) | about 15 pts/m² | ±20° | Density: Christchurch 2020–21 after withheld points (about 14.5) and Auckland 2024 Part 1 (16.8). Scan angle: Auckland 2024 Part 1. Christchurch 2020–21 is only ±8°; its sensor is confirmed in A0 and it does not set the angle |
| LINZ-mid-6 | 6 pts/m² | ±20° | LINZ-mid clouds thinned by pulse: each pulse (all its returns) is kept with probability 6 / D, seed `20261220`, where D is the number of returns of every class inside the 60 m × 60 m scene divided by 3,600 m². Same scanner and angle, so only density changes. No new simulations |
| LINZ-low | about 6 pts/m² | −24° to +29°, simulated as ±29° | Christchurch 2018–19 (5.9) |
| AHN4-like | from sampled AHN4 headers | from headers | Netherlands national survey |
| 3DEP-like | from sampled 3DEP headers | from headers | United States national programme |
| Bavaria-like (TreeML trees only, W only) | about 16 first returns/m², 19–29 all returns | about ±26° | the 34 Munich tiles over the TreeML projects |

**Scanner model.** For each preset this is the HELIOS++ scanner closest in beam divergence and pulse rate to the survey's sensor. If none fits, a custom scanner file is written and published. The exact numbers, scanner files and sampled tiles are filed in A0 before any simulation runs.

**Design size.**

- Every reference tree (development and confirmatory) is run under LINZ-mid, LINZ-low, AHN4-like and 3DEP-like, each crossed with F1, F2 and W: 460 × 12 = 5,520 simulations.
- The 230 TreeML trees are also run under the Bavaria-like preset with W: 230 more.
- LINZ-mid-6 comes from thinning the LINZ-mid clouds.
- Both ensemble arms are built on every simulated cloud.

**Primary virtual cell.** LINZ-mid, confirmatory trees of both sources pooled, Arborama 0.2.0 as tagged, scored separately under F1 and under F2. Each arm has its own primary cell. The pooled result decides; each source is also reported on its own, and the report states where one source alone would get a different verdict.

A secondary stand scene places all Wytham trees in the 1.4 ha area at their mapped positions (LINZ-mid, F1), scored on the confirmatory Wytham trees. This adds crown segmentation error and is reported separately.

### 7.2 Weiser track (real, leaf-on forest)

**Input.** The plot ALS from Weiser et al. (2022): RIEGL VQ-780i, flown 5 July 2019, leaf-on, mean density 72.5 pts/m².

- **Thinning.** The ALS is thinned by pulse (GPS time) to the LINZ-mid density (decisive) and the LINZ-low density. Each pulse, with all its returns, is kept with probability target density / D, where D is the number of returns of every class inside the plot boundary divided by the plot area. Five replicate thinnings use seeds `20261220` to `20261224`. Full density is also reported.
- **Replicates and matching.** Each replicate runs the crown stage and the matching rule (section 7) on its own, so a tree can be matched in some replicates and not others. A tree's coverage is the mean over the replicates in which it is matched. A tree matched in fewer than 3 of the 5 replicates counts as unmatched for that cell. The number of trees matched in each replicate is reported. Sensitivity analysis: every replicate in which a tree is unmatched counts as not covered. The range of coverage across replicates is reported.
- **Altitude subsets.** The published files carry altitude suffixes (140m, 200m, 300m) that the source does not explain. Which subset is used is chosen from the file descriptions alone and recorded in A0, before any Arborama run on Weiser data.

**Segmentation.** For trunk position, the authors' per-tree ALS clouds are used as given segments (primary), so matching cannot cut off large position errors; Arborama's own crown stage is secondary. For every other quantity, Arborama's own crown stage runs on the plot ALS with the matching rule in section 7 (primary), and the given segments are secondary.

**Trees.** Our listing of the PANGAEA files on 20 December 2026 found 1,491 trees: 1,480 with an ALS cloud, 264 with a TLS cloud, 258 with both and 249 with ALS, TLS and drone (ULS) clouds. Field inventory covers six plots (BR01, BR03, BR05, KA09, KA10 and KA11), which hold 1,060 inventoried trees in all (Weiser et al. 2022); at most 133 of the TLS trees lie in those plots. The scored set is the trees with both a TLS and an ALS cloud. Every tree with a stem position enters the matching. The exact counts, per plot, are recomputed from the tables and recorded in A0.

**Truth.** One source per quantity for every tree; results are also reported by truth source.

| Quantity | Primary truth | Secondary |
|---|---|---|
| Height | the authors' per-tree TLS height | ULS height |
| Trunk position | the authors' TLS stem position | — |
| Radius per band and sector | the per-tree TLS cloud, envelope operator (section 3) | — |
| Overall crown radius | equal-area radius of the vertical projection of the per-tree TLS cloud (thinned to 0.05 m voxels, rasterised at 0.25 m) | half the field crown diameter (two dripline readings), six plots |
| DBH | the authors' TLS-derived DBH | field tape at 1.3 m, six plots |
| Crown base | section 3: 5th percentile height, above 1 m, of the per-tree TLS cloud thinned to 0.05 m voxels, after the stem-removal rule with the fitted stem axis | field hypsometer crown base, six plots |

- Heights are above the ground at the stem position: from the terrain model in the Weiser data if one is published, otherwise the 1st percentile height of plot TLS points within 2 m of the stem. Which applies is recorded in A0.
- There are no tree models (QSMs), so wood volume is **not** scored on this track.
- Shadow area from a voxelised TLS cloud is reported as secondary only.

These are forest plots in south-west Germany, not urban trees.

### 7.3 Munich track (real, leaf-off urban stratum)

**Data.** Bavarian ALS over the 40 TreeML street projects, used at its native density. Sampled GPS times in five of the 34 tiles fall on 25 and 27 February 2022. The flight dates of every tile used are read from GPS time and recorded in A0, with each tile's sha256 and Last-Modified date. TreeML truth comes from car-mounted stop-and-go RIEGL VZ-400i scans of 9–16 January 2023 and tree models fitted with TreeQSM 2.4.1. Both are leaf-off. This is a **leaf-off stratum**: it is never pooled with leaf-on results, and leaf-on use cannot be judged from it.

**Gates, run on the data alone before any Arborama output is joined to truth.**

- **G1, horizontal registration.** Estimate the offset between TreeML and the Bavarian data in two ways: fit TreeML building points to the LoD2 buildings or ALS class 6, and match TLS stems to stems in the ALS. This rules out a datum offset of about 0.8 m.
  - If the offset is estimated to within 0.3 m (95% interval), apply it to the TreeML positions and clouds and record it.
  - Otherwise, do not score trunk position in Munich. The other quantities are still scored.
- **G2, trees changed between flight and scan.** Exclude trees with no ALS vegetation returns above 2 m inside the TLS crown projection; these were removed or planted after the flight.
  - Screening on height agreement would reuse the same ALS that Arborama reads, which is circular. So a height-difference screen (more than the larger of 2 m and 20%) is applied **only** in a secondary analysis.

**Scored set.** All TreeML trees with a TreeQSM model that pass G2, minus the 30 development trees, matched to Arborama crowns by the rule in section 7.

**Scored quantities and truth.**

- Height: TreeML tree height (CSV). DBH: TreeML DBH (CSV), at 1.3 m.
- Crown base: section 3, on samples (400 per m²) of the TreeQSM cylinders, after the stem-removal rule with the TreeQSM stem cylinders. The TreeML CSV crown base is secondary.
- Radius per band and sector: from the per-tree TreeML clouds with the envelope operator and wood-only model samples, only in cells that pass the 10-sample rule (street-side scans miss far-side crown).
- Trunk position: TreeML location after G1, if G1 passes.
- Wood volume over 5 cm: from the TreeML tree models (litres converted to m³). Because those models are themselves fitted, this truth carries its own error (σ in section 7).
- Shadow area is not scored, since there are no leaves.

**Paired comparison (primary test of H4 and Munich part of test e).** The 200 confirmatory TreeML trees of the virtual track were also simulated under the Bavaria-like preset (W). Each of them is scored twice, simulated and flown, with arm M.

- **Given segments on both sides (primary).** On the flown side, the tree's segment is every ALS return inside its TLS crown projection (rasterised at 0.25 m, dilated by 0.5 m, after the G1 offset), with the ground from the returns the data provider classed as ground. On the simulated side, the same mask, placed the same way relative to the tree, is applied to the simulated cloud. Arborama builds both from the segment and skips segmentation.
- **What is still different.** Within the mask, the flown side can hold returns from neighbouring trees, street furniture and vehicles, uses the provider's classification, and comes from a real sensor, flight and date. The simulated side has none of these. The paired gap therefore measures how far simulation sits from a real flight for a given segment. Segmentation error is not part of it.
- **Pairs.** A pair enters if the tree passes G2 and both sides build (at least 28 members). A tree lost on either side is dropped from both and counted. Sensitivity analysis: a tree that builds only on the simulated side counts as not covered on the flown side.
- **If G1 fails.** The mask cannot be placed reliably. The primary comparison then uses the secondary design below, and the report says so.
- **Own crown stage (secondary).** On the flown side, Arborama's own crown stage and the matching rule run on the project ALS; on the simulated side the single-tree scene is used as before. Pairs lost to matching are handled as above.

### 7.4 Christchurch check (real, leaf-on urban, indicative only)

**Data.** The frozen snapshot of Christchurch City Council's open Tree (OpenData) layer against the 2024–25 Christchurch flight (10 December 2024 to 20 January 2025, leaf-on). This flight matches most observation dates better than 2020–21 (flown 18 December 2020 to 17 February 2021), which is run as a secondary analysis. Leaf state is checked from each point's GPS time.

**The reference is noisy.**

- Heights and crown spreads are visual estimates rounded to whole metres.
- DBH is recorded in **metres**, with some entries apparently in centimetres.
- No data dictionary is published.

**Filters.**

- Status "Current" only.
- Observation date a real date within two years of the flight's middle date.
- Placeholder planted dates dropped.
- DBH:
  - values of 0, 0.01 or null dropped;
  - values above 3 dropped, not converted, because some may be girths;
  - the rest converted from metres to centimetres;
  - read as at 1.4 m, the height used in the item's own definition of a tree (item description); no field-level protocol is published.
- CrownSpread read as a crown **diameter**. A sensitivity analysis reads it as a radius.

**Scored set.**

- A random sample of 2,000 Current trees at least 5 m tall, stratified by height class (seed `20261220`).
- Plus every live tree whose location is "Survey Accurate" and that is at least 5 m tall (247 on 20 December 2026; most survey-accurate records are young plantings).
- Records are paired with crowns by the matching rule in section 7, with every Current record in the flight footprint entering the assignment. Approximate locations are used only for that pairing, never as position truth.

**Quantities.** Height, crown spread and DBH for all scored trees. Trunk position only on the survey-accurate set, reported as indicative.

**Reporting.** Coverage is reported raw and with the truth-error draws of section 7 (rounding). This track does **not** enter the tests in section 8.

### 7.5 One-block shade breakdown (descriptive)

**Data.** One Auckland isthmus block, flown in Auckland Part 1 2024, using open data only. The block is named in A0 before any run.

**Method.** Arm G ensembles are re-run varying one guessed part at a time: growth-model seed, leaf texture, DBH residual and foliage density. The share of variance in the block's one-day shade that each part contributes is reported. This is descriptive and tests nothing.

## 8. Success tests (fixed now)

**(a)** The full coverage table is published whatever it shows.

**(b) Calibration verdict.** Each cell gets one verdict for each quantity's 90% band, from the coverage interval in section 6:

- **insufficient data** if the cell has fewer than 100 scored trees, or (real tracks) fewer than 5 plots or projects with scored trees;
- otherwise **calibrated** if the whole 95% interval lies inside [0.85, 0.95];
- **miscalibrated** if the whole interval lies outside [0.85, 0.95];
- **inconclusive** otherwise.

A quantity's overall verdict combines its required cells: the primary virtual cell under F1, the primary virtual cell under F2, and the Weiser decisive cell (LINZ-mid thinning, averaged over the replicates). It is **calibrated** if every required cell is calibrated; **miscalibrated** if any required cell is miscalibrated; **insufficient data** if any required cell has insufficient data and none is miscalibrated; and **inconclusive** otherwise.

- The point estimate is reported, but the verdict uses the interval.
- Wood volume and shadow area have no Weiser truth, so their best possible verdict is "calibrated on the virtual track only".
- The shadow verdict depends on the leaf area index range (section 7.1) and is not a headline calibration claim.
- The Munich leaf-off stratum gets its own verdict under the same rules. It does not stand in for the Weiser track.
- Tests (b) and (c) are applied to each arm separately. Each arm is judged only on the quantities that pass its spread gate (section 5).

**Operating characteristics and the power rule.** Before any confirmatory run, a simulation estimates how often each verdict would come out if the ensembles were exactly calibrated. Its results are filed in A0.

- **Design.** For each quantity and cell it uses the actual numbers of eligible trees per plot or project (from A0). For the envelope it uses each tree's number of counted cells, which depends on the truth alone. For Weiser it uses five replicates per tree and all eligible trees, so it is an upper bound on the matched number.
- **Model.** In each of 10,000 replicate studies, each 0/1 indicator is drawn as Bernoulli(p), with logit(p) = a + u_j + v_i (+ w_ir for replicates). u_j is a plot or project effect, v_i a tree effect shared by a tree's cells or replicates, w_ir a cell or replicate effect. All are normal with variances set by intraclass correlations on the logit scale, ICC = τ² / (τ² + π²/3). The intercept a is set so that the expected coverage is exactly 0.90. The data are then scored by the rules in sections 6 and 8 exactly as the real data will be, including the effective sample size and the estimated design effect.
- **Settings.** Plot or project ICC 0, 0.05 and 0.10. Within-tree ICC 0.3 for envelope cells and 0.7 for thinning replicates (replicates share the tree and its truth and differ only in which pulses are kept), with 0.1 and 0.5 (cells) and 0.5 and 0.9 (replicates) reported.
- **For test (c).** For scalar quantities the simulation also runs the recalibration itself: each tree gets 32 members and a truth drawn independently from one normal distribution (exchangeable, so exactly calibrated), *k* is fitted on the training folds and the held-out verdict is computed as in (c). For the envelope and replicate-averaged quantities, the held-out cell uses the (b) simulation for the same trees, which ignores the noise from fitting *k*; this is stated.
- **P(calibrated | calibrated).** For every quantity, arm and cell, the share of replicates with the verdict "calibrated" is reported, as are the shares for the other verdicts, and the share giving an overall verdict of "calibrated" across the required cells.
- **Decisive setting.** The power rule uses plot or project ICC 0 and the central within-tree ICC. This gives the highest P, so a quantity is excused only when even an ensemble with no plot effect would usually fail to be called calibrated.
- **Power rule, fixed now.** A quantity whose P(calibrated | calibrated) is below 0.5 in a cell is reported as **underpowered** in that cell, beside its verdict. Low power to confirm calibration is not low power to detect miscalibration, so the label only excuses an **inconclusive** verdict: an underpowered held-out cell whose verdict is inconclusive does not count against test (c). A miscalibrated verdict, or a need for *k* > 10, always counts, however low P is.
- **What to expect.** With 400 pooled virtual trees and DE = 1, P is about 0.83. With about 258 Weiser trees and no averaging it is about 0.55 before any design effect (exact binomial with the Wilson rule), so Weiser cells are labelled underpowered only if the estimated design effect or matching losses pull P below 0.5. Combining three required cells makes an overall "calibrated" verdict rarer still. The simulation gives the exact figures.

**(c) Recalibration.** For each quantity, a variance inflation factor *k* is fitted.

- **What k does.** On the quantity's scale (section 6), each member value *y* becomes *m* + *k*(*y* − *m*), where *m* is the ensemble median. For trunk position, member positions are scaled about the coordinate-wise median, which scales the leave-one-out distances by *k*. Bands are then recomputed.
- **How k is fitted.** On the training data, *k* is the smallest value on the grid {0.10, 0.15, …, 10.00} that gives pooled 90% coverage (mean tree-level coverage) of at least 0.90. *k* below 1 is reported as "bands can be narrowed".
- **Folds.**
  - Quantities with Weiser truth: leave one plot out over the Weiser plots with scored trees for that quantity. The fitted *k* is applied to the held-out plot, and held-out tree-level coverages are pooled over all folds into one held-out cell. A plot-based held-out cell needs at least five folds; with fewer it is inconclusive.
  - Wood volume and shadow area: leave one source out on the primary virtual cell under F1: fit on Wytham and apply to TreeML, then the reverse. These two folds are a different design from plot folds, and the five-fold minimum does not apply to them. The held-out coverages of both sources (400 trees) are pooled into one held-out cell. Each source's held-out verdict is also reported. F2 is reported as secondary.
  - Munich: leave one TreeML project out, reported as its own stratum. Munich does not enter test (c).
- **What counts as success.** The held-out cell gets a verdict under the rules in (b), and its P(calibrated | calibrated) comes from the operating-characteristics simulation. Recalibration **succeeds** for a quantity if the verdict is calibrated, **fails** if it is miscalibrated or the quantity needs *k* > 10, and is **inconclusive** otherwise.
- **Test (c), per arm.** The quantities in the test are those scored in the arm (spread gate). A quantity that is underpowered in its held-out cell and whose recalibration is inconclusive is listed as underpowered and does not count against the test. Test (c) **fails** if recalibration fails (miscalibrated, or *k* > 10) for any quantity, underpowered or not. Otherwise it **passes** if recalibration succeeds for every quantity not excused as underpowered. If every quantity is excused, test (c) is reported as underpowered, neither passed nor failed.
- **What is reported.** *k* fitted on all plots (or both sources, or all projects), the range across folds, and the coverage on each held-out plot (or source, or project).
- **Bias.** There is no bias correction in the primary analysis, so the primary *k* absorbs any bias. Beside it, a spread-only *k* is reported: fitted after shifting every member by minus the median bias on the training data. The bias-to-spread ratio (section 6) is reported for every quantity.
- **Zero-width quantities** cannot be recalibrated and are not in test (c); they are listed with their point error.

**(d) Relabelling.** Arm M, primary *k* (which includes bias), fitted on all Weiser plots.

- **DBH** is relabelled **guessed** if, after recalibration, the median over Weiser trees of the 90% band's half-width in log units, (log upper − log lower) / 2, exceeds ln 3 (about 1.10). Reason: such a band runs from below a third to above three times its central value, which says little more than a growth-form default. For comparison, the allometry residual alone gives a half-width of 1.645 × 0.45 = 0.74.
- **Trunk position** is relabelled **guessed** if, after recalibration, the median over Weiser trees of (90% disc radius ÷ truth overall crown radius) exceeds 1. Reason: the stem could then lie outside its own crown.
- A relabelling takes effect in `evidence.json` from the next Arborama release, with a changelog entry citing this study.
- Any other quantity with *k* > 3 is reported and flagged for review; its label does not change automatically. Reason: a threefold widening is a large miss, but no other label is tied to a decision rule here.
- If only the Munich stratum meets a relabelling threshold, a note about leaf-off flights is added, with no label change.

**(e) Simulation against real flights.** For each quantity and band level, the gap between virtual and real coverage is reported with a 95% interval:

- the primary virtual cell (F1) against the Weiser decisive cell, as independent samples: the Newcombe (1998) hybrid score interval for a difference of proportions, built from each side's Wilson interval with its effective sample size;
- for Munich, the paired comparison on given segments (section 7.3), as the mean paired difference with an interval from 2,000 resamples of projects (seed `20261220`); the own-crown-stage version is secondary.

This gap measures how much cleaner simulation is than a real flight.

## 9. Frozen-analysis rule

1. **From commit.** The thresholds, decision rules, power rule, primary cells, band rule, inflation rule, truth definitions, truth-error rule, leaf area index ranges, LeafGen port validation test, matching rule and exclusion rules in sections 3 and 5–8 are frozen when this document is committed and tagged.
2. **Development and confirmation.** Before the 0.2.0 tag, Arborama, the LeafGen port and the scoring code are built and tested on the development trees (and on synthetic data) only. Confirmatory trees are not built by Arborama until the tag is final.
3. **Version under test.** Every verdict, virtual and real, uses Arborama 0.2.0 as tagged. Real-track truth tables are extracted and hashed before any Arborama output is joined to them.
4. **Bugs.** A bug is a crash, a unit error, or code that does not match a written definition in section 3. A bug found after the tag is fixed in a 0.2.x release and all tracks are re-run. The 0.2.0 results stay the pre-registered results; the fixed results are reported beside them as a deviation, with the diff and the results it changes. No other change to Arborama is made during the study.
5. **Simulation settings.** HELIOS++ version, presets, scanner files, survey-noise figures, the LeafGen implementation (port or Octave fallback) with its version and settings, and the operating-characteristics results are filed in A0 and frozen before any confirmatory tree is simulated. After that they do not change.
6. **Real-track operational details.** Until the first real-track result (the first coverage figure computed on the Weiser, Munich or Christchurch track), only real-track operational details may change: the sampled Bavarian tiles, the Weiser altitude subset and the chosen Auckland block. Each change is a dated entry in section 11, with its reason, committed before the run it affects.
7. **After the first real-track result,** nothing that affects scoring changes. Any later analysis is reported as a deviation beside the pre-registered result and never replaces it.
8. **Target dates** in section 10 may slip. A slip is logged, but it does not change the analysis.

## 10. What gets released, and when

**Compute.** Every simulation, build and scoring run is done on one dedicated instance of the Nectar Research Cloud, supported by the Australian Research Data Commons (ARDC). The instance size, operating system image and the locked software environment are recorded in A0. Where the study runs is operational and does not change the analysis.

**Code (MIT).** The following go in the Arborama repository and its Zenodo record:

- the scoring package;
- the HELIOS++ scene and survey generators, which call HELIOS++ as an external program and do not bundle it;
- the thinning and matching scripts;
- the operating-characteristics simulation;
- the seeds.

**Code (GPL-3.0).** The LeafGen port, with its validation test, results and reference outputs, is released as its own package with its own Zenodo record, crediting the LeafGen authors. It is never bundled with Arborama's MIT code.

**Data record A (CC BY 4.0).**

- Virtual-track truth and prediction tables, derived from the Wytham and TreeML data.
- The generated LeafGen leaf meshes.
- The HELIOS++ configuration files and seeds needed to regenerate every simulated cloud, plus the simulated LAZ files if they fit the record.
- Munich tables. TreeML is CC0 and the Bavarian data CC BY 4.0, so the Bavarian credit line given in section 4 is required.
- Christchurch tables: the filtered snapshot rows used, with the council and Environment Canterbury credits.
- All aggregate results from the virtual, Munich and Christchurch tracks.
- From the Weiser track, only pooled summary statistics: coverage, CRPS and *k* per quantity, with intervals. No per-tree or per-plot values. These are credited to Weiser et al. (2022), with a link to record B and to the CC BY-SA 4.0 licence.

**Data record B (CC BY-SA 4.0, as Weiser et al. require).**

- Everything finer from the Weiser track: per-tree and per-plot tables that carry Weiser reference values or results, held-out plot coverages, and thinned or clipped Weiser point clouds.
- Records A and B link to each other.
- No terms beyond the licence are added to either record. Any "benchmark rules" are guidance only.

**What is not released.** No data held under restricted terms is used or released.

**Target timeline (2026–27).**

| Target | Step |
|---|---|
| by 23 Dec 2026 | This pre-registration committed and tagged `calibration-prereg-1` |
| by 8 Jan 2027 | LeafGen port written and run through its validation test on development trees (Octave fallback if it fails) |
| by 15 Jan 2027 | Arborama 0.2.0 tagged (arm M, new quantities, separate surfaces, 32 members, type-6 bands, DBH height); spread gate run; amendment A0 filed (including the operating characteristics and the frozen simulation settings); data pinned; Munich gates G1 and G2 run |
| week of 18 Jan 2027 | Virtual track simulated, built and scored; amendment A1 filed |
| week of 25 Jan 2027 | Weiser track (the first real-track result; from here nothing that affects scoring changes) |
| week of 1 Feb 2027 | Munich and Christchurch tracks |
| week of 8 Feb 2027 | Recalibration, relabelling decisions, one-block shade breakdown |
| by 19 Feb 2027 | Zenodo records A and B, scoring code, LeafGen port, report |

## 11. Amendments

Each entry gives the date, what changed, why, and which runs it affects. Entries are added before the run they affect.

| # | Date | Change | Reason |
|---|---|---|---|
| D1–D2 | 23 December 2026 | Readings of sections 3, 5, 6, 7 and 8 where the text is silent or open, listed in `A0_DECISIONS.md`. They affect every scored run | The scoring code and the independent checks of it raised them. Settled after development results, before any confirmatory run |
| D3–D4 | 23 December 2026 | LeafGen port validation: the target check pools the ten port runs, with the run-by-run result published beside it; the run of record uses Octave seeds 301–310 and Python seeds 401–410, named here first. They affect the choice of LeafGen implementation for F1 and F2 | The text does not say whether the runs are pooled, and earlier seeds had been seen |
| D5 | 23 December 2026 | True crown projection: a 0.25 m cell counts when any wood or leaf reaches it, on every track | The text does not say when a cell counts. The effect (about 0.13 m on the radius) is stated in the results |
| D6 | 23 December 2026 | **Method change.** F2 places each 0.5 m voxel's leaf area as small leaves at random inside it, instead of using the HELIOS++ voxel loader. It affects every F2 run | In HELIOS++ 2.2.2 a ray skips every second voxel, so half the layers of a crown return nothing |
| D7 | 23 December 2026 | LINZ-mid uses a circular scan near 20° off nadir from about 2,020 m. It affects every LINZ-mid and LINZ-mid-6 run | Measured from the Auckland 2024 tiles |
| D8 | 23 December 2026 | Each leaf card of the model shadows its own opaque area (fix before the 0.2.0 tag). It affects one-day shadow | The code did not match section 3 |
| T1 | 23 December 2026 | **Truth change.** Weiser height is the top of the tree's ground-scan cloud above the ground at its stem, not a height published by the authors. Drone height stays secondary and is reported beside it. It affects the Weiser height scores | The authors publish no ground-scan height for these trees |
| T2 | 23 December 2026 | Ground points in the Weiser airborne clouds, thinned and at full density, come from the SMRF filter in PDAL 2.6.0 at its published defaults, written out in `A0_DECISIONS.md`. It affects every Weiser run | The clouds carry one class for every point, and Arborama needs ground points |
| T5 | 23 December 2026 | **Definition change.** On TreeML models the stem is the first branch, not every cylinder of branch order 0 (section 3). It affects crown base and stem removal for TreeML trees, on the virtual and Munich tracks. Crown base moves by 0.16 m at most on the 230 drawn models without leaves; the other Munich trees are not measured yet | These models also give order 0 to loose pieces that join nothing |
| T3, T4, T6–T11, T13 | 23 December 2026 | Readings of sections 3 and 7 on the truth tables, listed in `A0_DECISIONS.md`. They affect the runs of the track each one names | The published files raised them. Settled from the sources alone, before any Arborama output for these trees |
| T12 | 23 December 2026 | **Scored set.** The "Survey Accurate" Christchurch trees are those with the status "Current" (36) or "Defects Liability" (48) and a date within two years: 84 of the 247 in the text. The 48 are scored and enter the matching. The random sample of 2,000 and every other record stay "Current" only. It affects every Christchurch quantity | Section 7.4 filters to "Current" but its count of "every live tree" includes 79 "Defects Liability" trees, and it leaves out the date filter |
| Note on earlier entries | 23 December 2026, later the same day | The entries D1 to T13 stand as filed. This note says more plainly what some of them are. **D3, D6, T1, T5 and T12 depart from section 9, rule 1**, which froze the truth definitions, the exclusion rules and the LeafGen port's test. **D3** decides the result: the port passes the target check pooled and fails it run by run, and development runs had shown that before the reading was chosen. **D6** also departs from section 7.1, and F2 is a primary cell. **D8:** section 3 says both "discs of their opaque area" and "as in `shade_area`", which stamps at least five raster cells a card. The study follows the first. It was chosen after development results, and lowers the model's shadow on the development trees by 12 to 26%. **T1:** ground scans can miss treetops, which would make the model look too tall. In the reason for **T3 to T13**, "these trees" means confirmatory trees: five Wytham development trees had been simulated, built and scored | Independent readers found the earlier entries less open than they should be |
| T14 | 23 December 2026 | **Scored set change, a departure from section 9, rule 1.** A Munich tree is scored for DBH only where TreeML's published value is a number and lies within a factor of 1.25 of the diameter of the tree's own model at 1.3 m. 350 of the 3,705 scored trees are left out for DBH alone and stay in for everything else. The rule favours trees that are easy to measure from the ground. The result on the DBH as registered, without the 8 trees that have no value, is reported beside it. It affects DBH in Munich | 332 published values are more than 1.25 times the model's, up to over 3 km, and 7 are too small by as much. 8 are missing, and 3 models have no stem at 1.3 m. No Arborama result was looked at |
| T15 | 23 December 2026 | In Christchurch the intervals of section 6 take the 1 km squares of the NZTM grid as clusters. It affects the width of every Christchurch interval | Section 6 names plots and projects as clusters. Christchurch has neither, and trees near each other may share an assessor and a date |
| T16 | 23 December 2026 | Munich heights are compared as registered, the truth above TreeML's tree base and the model above the airborne ground. Height and crown base compared as elevations are reported beside it. It affects height and crown base in Munich | The two grounds differ: the airborne one is 0.14 m lower in the median of the 3,705 scored trees and more than 0.5 m lower at 517, so a model tends to look taller than it is. Leafless development trees, first scored just after this was decided, came out about 0.8 m too low, which this gap partly hides. Five development trees with leaves, scored before the decision, had also come out about 0.4 m too low (median) |
| T17 | 23 December 2026 | The block of section 7.5 is drawn at random with seed `20261220` from Stats NZ meshblocks on the isthmus inside the 2024 flight, by the rule in `A0_DECISIONS.md`. It is meshblock 4002327. If Arborama finds fewer than 20 crowns there, the next in the drawn order is taken, before the first real-track result. The rule was written before the draw and not changed after it, but was committed only after it, for the reason given there. It affects the shade breakdown | The text leaves the block to be named in A0. A draw keeps anyone from choosing it |
| A0 | (to be filed before any confirmatory simulation) | Preset numbers, scanner files and survey-noise figures with their sources; the LeafGen port's validation result, or the switch to the Octave fallback, with the LeafGen and Octave versions and the F1 settings; envelope class thresholds copied from the 0.2.0 code; the spread-gate result for both arms; the Weiser ALS subset, the tree counts per plot, the definition of the TLS stem position and the ground rule; Bavarian tile flight dates, hashes and Last-Modified dates; the TreeML model-file count; the AHN licence; the Christchurch 2024–25 credit line; the Auckland block; the counted cells per tree for the virtual track and, from truth tables extracted and hashed now (truth only, before any Arborama output exists for those trees), for the Weiser and Munich tracks, with the Munich trees passing gate G2 per project; the operating-characteristics results; the Nectar instance size, image and software lock file; Arborama 0.2.0 tag, commit and version DOI | Operational details that this document fixes in kind but not in number |
| A0, filed | 23 December 2026 | Filed as [A0.md](A0.md) with everything the row above lists, except the Christchurch 2024–25 credit line. The presets are frozen. Arborama 0.2.0 is tag `v0.2.0`, commit `375d8ec`, doi:10.5281/zenodo.25555888. The Bavaria-like beam divergence is an assumption, 0.25 mrad at 1/e² | Section 9, rule 5. The survey office had not yet named the scanner |
| T18 | 23 December 2026 | The stand scene of section 7.1 is flown and scored with the settings in `A0_DECISIONS.md`. It affects that scene only, which is secondary and enters no verdict or test | A0 left these settings out by mistake. They are filed before any confirmatory tree is simulated, as section 9, rule 5 requires. Development trees had been flown |
| T19 | 24 December 2026 | **The stand scene of section 7.1 is not flown, a departure from section 7.1.** The settings of T18 are not used. The report lists the scene as registered and not run. It is secondary and enters no verdict or test. Two things are lost: the check, on simulated trees with exact truth, of finding each crown in a closed wood, and H4's secondary comparison of the Weiser track with this scene. The Weiser track still finds crowns in a real wood. No other run or score changes | By the memory measured on three single-tree flights, the scene needs about 600 to 800 GB whole and about 250 to 350 GB for each of the four blocks of T18. The study's server has 62 GB. This was found on 24 December, after T18 was filed: its memory need should have been worked out before. Smaller blocks on a larger server could have been flown, with a change to T18, and were not chosen because the scene is secondary. By then the batch run had built and scored LINZ-mid F1 in both arms and LINZ-mid F2 in arm G, which belong to the primary cells. By our record no confirmatory score had been opened |
| A1 | (to be filed after A0 and before any Arborama output is joined to real-track truth; the truth tables themselves are extracted and hashed in A0) | Truth-error σ values (section 7), including the Wytham-derived Munich values | Computed from truth-only comparisons |
| A1, filed | 24 December 2026 | Filed as [A1.md](A1.md): the truth errors of the Weiser, Munich and Christchurch tracks. They affect every primary coverage figure on those tracks whose σ is not 0. **Filed later than the row above asks, read strictly:** simulated output for TreeML trees had already been scored against wood volumes that also serve as Munich truth. The σ values could not respond to it, because their hash was published in A0 before any confirmatory flight | Section 7. The values come from truth sources alone and are those of `truth_errors.json`, whose hash is in A0 |
| T20 | 24 December 2026 | The tree's segment in a thinned cloud is every return of that cloud that is also in the authors' own cloud of the tree (same place and GPS time). Returns that the filter of T2 calls ground are ground and not the tree's. The ground model is made from those and from the cloud's other ground returns in the segment's box widened by 10 m. Some segments are very thin: down to 3 returns at LINZ-low | Section 7.2 judges the Weiser trunk position on "the authors' per-tree ALS clouds". Those are at full density, and the study thins |
| T21 | 24 December 2026 | The mask is made from the same ground-scan cloud on both sides, in 0.25 m cells. "Dilated by 0.5 m" adds every cell whose centre is within 0.5 m of the centre of a cell with a point. On the simulated side the cloud is first turned to the project's axes about the authors' stem, which is put at the model's foot. The two points differ by 0.09 m in the median of the 230 trees and by 0.41 m at most. The two masks' cell counts differ by 4 in the median and by 22 at most, under 5% | Section 7.3 puts "the same mask, placed the same way relative to the tree" on the flown and the simulated cloud. The simulated tree stands on its project's own axes, about 1.9 degrees from grid north |
| T22 | 24 December 2026 | It is run on the three cells the verdicts need: LINZ-mid F1, LINZ-mid F2 and Weiser at LINZ-mid. On Weiser a tree needs three or more strips in at least 3 of the 5 replicates (257 of the 258 have them). A replicate without a crown counts as a missing crown, not as too few strips. Trees left out for want of strips are counted and are not trees Arborama lost | Section 5 has a strip variant "on trees covered by three or more strips" but names no cell |
| T23 | 24 December 2026 | The comparison uses the primary coverage, as section 7 says, with the truth error drawn on the flown side only. That can raise flown coverage of DBH, wood volume and crown base, which works against H4. The gap without the truth error is reported beside it. A quantity is compared if arm M passed the spread gate for it (A0: all do), even if a single tree has no width | H4 compares coverage on flown and simulated trees, but only the flown side has a truth error |
| T20–T23, when entered | 24 December 2026, 20:30 in Auckland | Approved by Tim Welch. They fill gaps in the text and change no truth, threshold or test. T20 affects the Weiser runs on the authors' segments, T21 and T23 the Munich paired comparison, and T22 the strip variant. None of these had been run | By our record no confirmatory score had been opened, and Arborama had not been run on any real airborne cloud of the Weiser, Munich or Christchurch tracks. The batch run had built and scored the confirmatory trees under LINZ-mid with F1, F2 and W and under LINZ-mid-6 with F1 and F2, in both arms |

## Appendix A. Literature search record (20 December 2026)

Run on 20 December 2026 to support the sentence in section 1. Records were screened by title; abstracts were read where a title could bear on calibrated uncertainty for reconstructed trees. Counts include duplicates across queries.

| # | Database | Query string | Hits | Screened |
|---|---|---|---|---|
| S1 | OpenAlex, title and abstract | `("calibration" OR "calibrated" OR "coverage") AND ("uncertainty" OR "ensemble" OR "prediction interval") AND ("quantitative structure model" OR "QSM" OR "tree reconstruction" OR "tree model reconstruction" OR "3D tree model")` | 15 | 15 |
| S2 | OpenAlex, title and abstract | `("probability integral transform" OR "rank histogram" OR "continuous ranked probability score" OR "CRPS" OR "interval coverage" OR "coverage probability") AND ("lidar" OR "laser scanning") AND ("tree" OR "crown" OR "forest")` | 25 | 25 |
| S3 | OpenAlex, title and abstract | `("airborne laser scanning" OR "airborne lidar" OR "ALS") AND ("individual tree" OR "single tree" OR "tree crown") AND ("uncertainty quantification" OR "prediction interval" OR "credible interval" OR "ensemble spread" OR "calibrated uncertainty" OR "uncertainty calibration")` | 2 | 2 |
| S4 | OpenAlex, title and abstract | `("tree" OR "trees") AND ("lidar" OR "laser scanning") AND ("uncertainty") AND ("calibration" OR "calibrated" OR "coverage") AND ("reconstruction" OR "structure model" OR "crown shape" OR "crown envelope")` | 18 | 18 |
| S5 | arXiv, abstract field | `(abs:tree OR abs:trees OR abs:forest) AND (abs:lidar OR abs:"laser scanning") AND (abs:uncertainty) AND (abs:calibration OR abs:calibrated OR abs:coverage)` | 15 | 15 |
| S6 | arXiv, abstract field | `(abs:"tree reconstruction" OR abs:"tree model" OR abs:"tree models" OR abs:"quantitative structure model") AND (abs:uncertainty OR abs:ensemble)` | 100 | 100 (almost all were decision-tree models in machine learning; narrowed in S7) |
| S7 | arXiv, abstract field | `(abs:"tree reconstruction" OR abs:"tree model" OR abs:"tree models" OR abs:"quantitative structure model" OR abs:"tree crown") AND (abs:lidar OR abs:"point cloud" OR abs:"laser scanning") AND (abs:uncertainty OR abs:ensemble OR abs:calibration)` | 4 | 4 |
| S8 | Crossref, bibliographic relevance search | `calibration coverage uncertainty ensemble tree reconstruction lidar crown` | 1,232,154 | first 100 by relevance |

**Totals.** 279 records screened by title. Abstracts read for 8: Parkan and Tuia (2018); Mukhopadhyay et al. (2024); Young and Keshav (2026); a 2026 study of probabilistic stand volume from drone LiDAR with NGBoost (doi:10.1186/s13021-026-00499-1); a 2023 study of tree-level biomass uncertainty from height (doi:10.1109/JSTARS.2023.3271186); a 2026 Bayesian model of tree-size distributions (arXiv:2611.00938); and, already known before the search and found again, Verhoeven et al. (2026) and Bermudez et al. (2026).

**Result.** None of the 279 records tests whether stated uncertainty bands on a reconstructed tree's structure cover the truth at their stated rates. The closest are listed in section 1.

**Limits.** Google Scholar, Scopus and Web of Science were not searched. Non-English records were screened by their English titles only.

## References

- Bermudez et al. (2026). Self-supervised tree-level biomass estimation in urban environments from airborne LiDAR and optical observations. arXiv:2606.26194.
- Brown, L. A., Morris, H., Morrone, R., Sinclair, M., Williams, O., Hunt, M., Bandopadhyay, S., Guo, X., Akcay, H. and Dash, J. (2024). Near-infrared digital hemispherical photography enables correction of plant area index for woody material during leaf-on conditions. *Ecological Informatics* 79: 102441. doi:10.1016/j.ecoinf.2023.102441.
- Calders, K. et al. (2022). Laser scanning reveals potential underestimation of biomass carbon in temperate forest. *Ecological Solutions and Evidence* 3(4): e12197. doi:10.1002/2688-8319.12197.
- Calders, K., Verbeeck, H., Burt, A., Origo, N., Nightingale, J., Malhi, Y., Wilkes, P., Raumonen, P., Bunce, R. G. H. and Disney, M. (2022). Terrestrial laser scanning data Wytham Woods: individual trees and quantitative structure models (QSMs). Version 1.0. Zenodo. doi:10.5281/zenodo.7307956.
- Demol, M., Verbeeck, H., Gielen, B., Armston, J., Burt, A., Disney, M., Duncanson, L., Hackenberg, J., Kükenbrink, D., Lau, A., Ploton, P., Sewdien, A., Stovall, A., Takoudjou, S. M., Volkova, L., Weston, C., Wortel, V. and Calders, K. (2022). Estimating forest above-ground biomass with terrestrial laser scanning: current status and future directions. *Methods in Ecology and Evolution* 13(8): 1628–1639. doi:10.1111/2041-210X.13906.
- Ferro, C. A. T. (2014). Fair scores for ensemble forecasts. *Quarterly Journal of the Royal Meteorological Society* 140: 1917–1923.
- Gneiting, T., Balabdaoui, F. and Raftery, A. E. (2007). Probabilistic forecasts, calibration and sharpness. *Journal of the Royal Statistical Society B* 69: 243–268.
- Gneiting, T. and Raftery, A. E. (2007). Strictly proper scoring rules, prediction, and estimation. *Journal of the American Statistical Association* 102: 359–378.
- Gneiting, T., Stanberry, L. I., Grimit, E. P., Held, L. and Johnson, N. A. (2008). Assessing probabilistic forecasts of multivariate quantities, with an application to ensemble predictions of surface winds. *Test* 17: 211–235.
- Hamill, T. M. (2001). Interpretation of rank histograms for verifying ensemble forecasts. *Monthly Weather Review* 129: 550–560.
- Hyndman, R. J. and Fan, Y. (1996). Sample quantiles in statistical packages. *The American Statistician* 50: 361–365.
- Jucker, T. et al. (2017). Allometric equations for integrating remote sensing imagery into forest monitoring programmes. *Global Change Biology* 23: 177–190. doi:10.1111/gcb.13388.
- Kish, L. (1965). *Survey Sampling*. New York: Wiley.
- Mönkkönen, P. (2025). InverseTampere/leafgen: Version 1.0.0. Zenodo. doi:10.5281/zenodo.15518679. GPL-3.0.
- Mönkkönen, P., Van den Broeck, W., Ali-Löytty, S., Calders, K. and Raumonen, P. (2025). LeafGen: Leaf generation in 3D tree models. *Methods in Ecology and Evolution* 16(8): 1733–1748. doi:10.1111/2041-210X.70080.
- Moser-Reischl, A., Rötzer, T., Pauleit, S. and Pretzsch, H. (2021). Urban tree growth characteristics of four common species in South Germany. *Arboriculture & Urban Forestry* 47(4): 150–169. doi:10.48044/jauf.2021.015.
- Moser-Reischl, A., Franceschi, E., Rahman, M. A., Rodrigues-Leite, J., Pretzsch, H., Pauleit, S. and Rötzer, T. (2025). Spatial and temporal dynamics of the leaf area index (LAI) of selected tree species in urban environments. *Urban Forestry & Urban Greening* 107: 128795. doi:10.1016/j.ufug.2025.128795.
- Mukhopadhyay, R., Ekström, M., Lindberg, E., Persson, H. J., Saarela, S. and Nilsson, M. (2024). Computation of prediction intervals for forest aboveground biomass predictions using generalized linear models in a large-extent boreal forest region. *Forestry* 99(4): cpae006. doi:10.1093/forestry/cpae006.
- Newcombe, R. G. (1998). Interval estimation for the difference between independent proportions: comparison of eleven methods. *Statistics in Medicine* 17: 873–890.
- Parhizgar, L., Pattnaik, N., Yazdi, H., Qiguan, S., Pauleit, S., Rahman, M. A., Ludwig, F., Pretzsch, H. and Rötzer, T. (2025). Branch biomass allometries for urban tree species based on terrestrial laser scanning (TLS) data. *Trees* 39: 57. doi:10.1007/s00468-025-02637-7.
- Parkan, M. and Tuia, D. (2018). Estimating uncertainty of point-cloud based single-tree segmentation with ensemble based filtering. *Remote Sensing* 10(2): 335. doi:10.3390/rs10020335.
- Rahman, M. A., Moser, A., Anderson, M., Zhang, C., Rötzer, T. and Pauleit, S. (2019). Comparing the infiltration potentials of soils beneath the canopies of two contrasting urban tree species. *Urban Forestry & Urban Greening* 38: 22–32. doi:10.1016/j.ufug.2018.11.002.
- Raumonen, P. and Åkerblom, M. (2022). InverseTampere/TreeQSM: Version 2.4.1. Zenodo. doi:10.5281/zenodo.6539580.
- Schäfer, J., Weiser, H., Winiwarter, L., Höfle, B., Schmidtlein, S. and Fassnacht, F. E. (2023). Generating synthetic laser scanning data of forests by combining forest inventory information, a tree point cloud database and an open-source laser scanning simulator. *Forestry* 96(5): 653–671. doi:10.1093/forestry/cpad006.
- Schäfer, J. et al. (2023). Data to reproduce the ALS simulations. KIT. doi:10.35097/1337. CC BY 4.0.
- Verhoeven, V. B., Casella, E., Åkerblom, M. and Raumonen, P. (2026). A method for propagating uncertainty of LiDAR measurements to QSM-derived tree metrics. *Remote Sensing* 18(12): 2005. doi:10.3390/rs18122005.
- Weiser, H. et al. (2022). Individual tree point clouds and tree measurements from multi-platform laser scanning in German forests. *Earth System Science Data* 14: 2989–3012. doi:10.5194/essd-14-2989-2022.
- Weiser, H. et al. (2022). Terrestrial, UAV-borne, and airborne laser scanning point clouds of central European forest plots, Germany, with extracted individual trees and manual forest inventory measurements. Version 2. PANGAEA. doi:10.1594/PANGAEA.942856.
- Wilkes, P., Disney, M., Vicari, M. B., Calders, K. and Burt, A. (2018). Estimating urban above ground biomass with multi-scale LiDAR. *Carbon Balance and Management* 13: 10. doi:10.1186/s13021-018-0098-0.
- Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference. *Journal of the American Statistical Association* 22: 209–212.
- Winiwarter, L. et al. (2022). Virtual laser scanning with HELIOS++. *Remote Sensing of Environment* 269: 112772.
- Yazdi, H., Shu, Q., Rötzer, T., Petzold, F. and Ludwig, F. (2024). A multilayered urban tree dataset of point clouds, quantitative structure and graph models. *Scientific Data* 11: 28. doi:10.1038/s41597-023-02873-x. Data: doi:10.6084/m9.figshare.c.6788358.
- Young, R. and Keshav, S. (2026). Interpolation of GEDI biomass estimates with calibrated uncertainty quantification. arXiv:2601.16834.

---
