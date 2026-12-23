# Amendment A0 (draft, not filed)

Prepared 23 December 2026 for section 11 of the [pre-registration](PREREGISTRATION.md). **A draft until every line under "Still open" is closed and
0.2.0 is tagged.** No confirmatory tree may be simulated, built or scored before it is filed. Decisions behind it: [A0_DECISIONS.md](A0_DECISIONS.md).
Truth tables: [TRUTH_TABLES.md](TRUTH_TABLES.md).

## Still open

| # | Item | Needed |
|---|---|---|
| 1 | Arborama 0.2.0: tag, commit, version DOI | The tag. A0 is filed straight after it |
| 2 | Bavaria-like: the assumed beam divergence | Tim Welch's yes to freezing it now, by the rule under "Beam divergence in Munich" |
| 3 | Christchurch 2024–25: point cloud, vegetation classes, credit line | A LINZ Data Service login. This track is indicative, enters no test and holds up nothing else |

## The Auckland block

Stats NZ meshblock 4002327 (2026), 2.67 hectares, drawn at random (T17).

## Presets

From `study/helios/presets.json`, where each has its basis and sources. HELIOS++ 2.2.2. Divergence is the full angle at 1/e². One sigma throughout.

| Preset | Height (m) | Speed (m/s) | Pulses (kHz) | Lines or turns (Hz) | Half angle | Strips apart (m) | Returns/m² | Optics | Divergence (mrad) | Pulse (ns) | Max returns |
|---|---|---|---|---|---|---|---|---|---|---|---|
| LINZ-mid | 2,020 | 100 | 1,020 | 149 | 20° | 300 | 15 | conic | 0.23 | 4 | 7 |
| LINZ-mid-6 | from LINZ-mid by pulse | | | | | | 6 | | | | |
| LINZ-low | 2,400 | 55 | 291 | 90 | 29° | 800 | 6 | oscillating | 0.354 | 3.5 | 5 |
| AHN4-like | 1,400 | 185 | 2,197 | 354 | 29° | 480 | 23 | rotating | 0.25 | 3 | 7 |
| 3DEP-like | 2,440 | 98 | 1,534 | 225 | 30° | 860 | 16.7 | rotating | 0.23 | 3 | 6 |
| Bavaria-like | 910 | 210 | 999 | 208 | 26° | 250 | 16 | rotating | 0.25 (assumed) | 3 (assumed) | 7 |

| Preset | Platform, horizontal (m) | Platform, vertical (m) | Range (m) | Between strips (m) |
|---|---|---|---|---|
| LINZ-mid | 0.1939 | 0.0249 | 0.0249 | 0.08 |
| LINZ-low | 0.5102 | 0.0297 | 0.0297 | 0.08 |
| AHN4-like | 0.05 | 0.0354 | 0.0354 | 0.071 |
| 3DEP-like | 0.3 | 0.0707 | 0.0707 | 0.08 |
| Bavaria-like | 0.1531 | 0.0541 | 0.0541 | 0.05 |

Bavaria-like counts first returns, as registered. The scanners are written by `study/helios/scene.py` as custom scanner files.

## Beam divergence in Munich

No source found names the scanner of the flights of 25 and 27 February 2022. The survey office is to be asked. **Assumption: 0.25 mrad at 1/e², with a pulse of 3 ns.**

- **Why it is frozen now.** Section 9, rule 5 wants every preset frozen before any confirmatory tree is simulated, and allows no change after that. Waiting for the answer would hold up the whole
  virtual track, though the preset serves only the 230 TreeML trees flown without leaves, for H4 and the Munich part of test (e).
- **If the office answers later.** The result at 0.25 mrad stays the registered one. If the true figure differs, the 230 flights are repeated with it and the comparison is reported beside, as a deviation.
  If the answer comes before the preset is frozen, the true figure is used.
- **Basis.** The tiles show straight, parallel scan lines all in one sense, as a rotating mirror makes, at about 1 MHz and up to 7 returns a pulse. The
  scanner of that kind sold before the flight whose data sheet is at hand, the RIEGL VQ-1560 II, gives at most 0.25 mrad at 1/e². Its two channels cross
  their lines, and the tiles show one direction only, so it is the nearest match and not an identification. Other current scanners give 0.23 (Leica TerrainMapper-2, Optech
  Galaxy T2000, RIEGL VQ-1560 III-S). The Optech Galaxy PRIME gives 0.25 mrad at 1/e, which is about 0.35 at 1/e².
- **The pulse length is assumed.** 3 ns is the value the AHN4-like and 3DEP-like presets use. The VQ-1560 II's data sheet does not state one.
- **Chosen on 23 December 2026 before any score that depends on it was seen.** At that point the number of returns from the simulated clouds had been seen: the median
  development tree without leaves gives 1,009 returns at 0.15 mrad, 1,363 at 0.25 and 1,659 at 0.40.
- **Range.** The 30 TreeML development trees are flown and built at 0.15, 0.25 and 0.40 mrad with the same random draws. All three are reported here.

**Effect of the divergence, development trees only.** Arm M, 32 members, no leaves, Arborama's own crown stage (H4's primary comparison uses given segments), 0.2.0 candidate (source hash `0b3ca9ebe4304d93`). Share of trees whose truth lies in the 90% band,
and mean absolute error of the ensemble's median:

| Quantity | 0.15 mrad | 0.25 mrad | 0.40 mrad |
|---|---|---|---|
| Trees scored | 29 | 30 | 30 |
| Height | 0%, 0.78 m | 3%, 0.88 m | 3%, 0.82 m |
| Crown base | 34%, 0.58 m | 30%, 0.51 m | 30%, 0.48 m |
| Overall crown radius | 76%, 0.36 m | 70%, 0.46 m | 67%, 0.57 m |
| **Trunk position** | **72%**, 1.07 m | **50%**, 1.12 m | **37%**, 1.14 m |
| DBH | 100%, 7.0 cm | 100%, 7.2 cm | 100%, 7.1 cm |
| Wood volume over 5 cm | 76%, 2.11 m³ | 72%, 2.14 m³ (29 trees) | 73%, 2.05 m³ |
| Envelope cells, mean share | 52%, 0.93 m | 52%, 0.91 m | 50%, 0.95 m |

- **Trunk position coverage and crown radius error show an effect.** On the 29 trees scored in all three, the crown radius error grows from 0.36 to 0.59 m. Munich does not score crown
  radius. Height errors on those trees are 0.78, 0.66 and 0.66 m; the 30th tree, lost at 0.15 mrad, raises the other two columns. On the same trees, trunk position coverage falls by 34 points from 0.15 to 0.40 mrad (95% interval 14 to 55 points). At 0.25 mrad it
  is 21 points lower than at 0.15 (3 to 38) and 14 points higher than at 0.40 (−7 to 34). For every other quantity the shares in the band differ by 10 points at most,
  within what 29 trees can show.
- **What follows.** With an assumed divergence, the Munich paired comparison (H4) states this range beside its result, and its trunk position result is read with it.
- **The assumption was not changed** after these figures. Thirty trees do not estimate coverage.

## Foliage

F1 uses leafgen-py, which passed its run of record on 23 December 2026 on pooled leaves and failed the same check run by run (Octave 10.3.0, LeafGen
v1.0.0). LeafGen needed three kinds of syntax change to run in Octave, none to the method; they are listed in leafgen-py's README and patch. Settings: oversampling factor 8, spherical inclination, the published example's other targets, leaf area index as drawn in `study/truth/draw.json`, seeds
from 30001 (Wytham) and 40001 (TreeML) in drawn order. F2 is the same leaf area as scattered small leaves in 0.5 m voxels (D6).

## Base points (section 7)

- **Munich.** Yazdi et al. (2024) take a tree's location as the centre of a circle fitted to the lowest 30 cm of its cloud, so it is a base point. Its altitude is the cloud's lowest point (42 trees read:
  median difference 0.000 m, largest 0.16 m). Tree height is the vertical distance from the lowest to the highest point.
- **Christchurch.** The council publishes no definition. The positions are taken as base points, a stated assumption.

## Envelope classes, from the 0.2.0 code

A band-sector is *measured* when the sector has 3 or more returns in a band of 20 or more returns. It is *blended* when the band has fewer than 20 returns or the
sector is filled from its neighbours, and *profile* when the growth-form profile fills it (`arborama.trees.procedural.Envelope`).

## Spread gate

Source hash `0b3ca9ebe4304d93`, circular LINZ-mid preset, five development trees, 32 members an arm. Arm M has a positive spread on all nine quantities. Arm G has one on
five. All 320 members were built. The gate is repeated if the package's source changes before the tag.

## Trees and truth

| Track | Counts |
|---|---|
| Virtual | 460 drawn: 400 confirmatory, 60 development. Counted envelope cells with leaves: 400 trees, 71,639 cells, median 176 a tree |
| Weiser | 258 trees: BR01 15, BR02 42, BR03 41, BR04 9, BR05 35, BR06 29, BR07 15, BR08 13, KA09 15, KA10 11, KA11 16, SP02 17. Counted cells: 258 trees, 72,799 cells, median 286 a tree. The published files hold one airborne cloud a plot, so there is no altitude subset to choose (T4). Stem position: the mean of a slice through the bottom of the stem (T3). Ground: no terrain model is published, so the 1st percentile of the plot scans within 2 m |
| Munich | 3,705 trees pass gate G2 and have a model, 3,355 of them scored for DBH (T14). Counted cells: 765,704, median 205 a tree. TreeML holds 3,746 models. Gate G1 passed: 0.007 m east, −0.011 m north |
| Christchurch | 2,083 trees, 125,597 stems in the matching |

Munich trees by project: 2023-01-09_17_2_18 168, 2023-01-09_5_1_37 338, 2023-01-09_tum_campus 65, 2023-01-10_11 49, 2023-01-10_38 20, 2023-01-10_46_13 159, 2023-01-10_47 27, 2023-01-10_7_6 199, 2023-01-11_51 165, 2023-01-12_27 40, 2023-01-12_28 26, 2023-01-12_29 168, 2023-01-12_30 49, 2023-01-12_35_34 213, 2023-01-12_48 20, 2023-01-12_55_53_54 110, 2023-01-12_56 6, 2023-01-12_57 27, 2023-01-12_58 13, 2023-01-12_59 37, 2023-01-12_65_64 313, 2023-01-13_19 64, 2023-01-13_20 90, 2023-01-13_4 32, 2023-01-13_40 20, 2023-01-13_41 140, 2023-01-13_42 24, 2023-01-13_52 81, 2023-01-13_61 8, 2023-01-13_70 117, 2023-01-13_74 174, 2023-01-16_12 35, 2023-01-16_16 64, 2023-01-16_21 76, 2023-01-16_22 27, 2023-01-16_23 64, 2023-01-16_24 38, 2023-01-16_3 38, 2023-01-16_43 75, 2023-01-16_44 326.

## Operating characteristics

`study/calib_study/power.py` on these counts, 10,000 studies a setting, for bands that are honest. They assume that every scored tree is matched to a crown.

| | Called calibrated |
|---|---|
| Scalar quantity, primary virtual cell F1 | 83.4% |
| Scalar quantity, primary virtual cell F2 | 83.7% |
| Scalar quantity, Weiser | 83.1% |
| Envelope, virtual F1 | 100.0% |
| Envelope, Weiser | 100.0% |
| Scalar quantity, all three required cells | 58.2% |
| Wood volume, shadow: both virtual cells | 69.8% |

No quantity is underpowered in any cell.

## Licences and software

- AHN4: CC0 1.0, as PDOK's own feed for the AHN states (`service.pdok.nl/rws/ahn/atom/index.xml`, read 23 December 2026).
- Simulations run on one Nectar instance: r3.xlarge, 16 virtual CPUs (AMD EPYC-Milan), 64 GB, Ubuntu 24.04.5, HELIOS++ 2.2.2 (release build, conda-forge), Python 3.12.15,
  NumPy 2.5.5, SciPy 1.18.1. HELIOS++ 2.2.2 has an environment of its own with Python 3.13.18. Both are locked in `study/env/`.
- Christchurch 2020–21 was flown with a Leica ALS60 (survey report). It sets no scan angle, as registered.
- Ground filter for Weiser: PDAL 2.6.0, `filters.smrf`, settings in T2.

## Hashes of the truth tables

| File | sha256 |
|---|---|
| `christchurch/christchurch.json` | `5924f57180258acf94eb142c6c0fda3345da188a263f2c8480ef94defe180c5e` |
| `christchurch/christchurch_stems.csv` | `038af9cb1ed07246c2712fc78d9c502c2aa3abec6d1aadc8c0671c080fb1f8a1` |
| `counts.json` | `0f298385c63e40c9f277740c9303447adacaf843c481e8f80b412d6bb268fb7a` |
| `doubtful.csv` | `14983f88d34e6ac9a3f2564541b4df28d2d8d2e3b6d6c9fc72268cddb8d63597` |
| `munich/g1.json` | `e3828c67bf8730658e6c8202e58d905102dc94fd85922ac43e3f67d464fd4668` |
| `munich/munich_cells.json` | `f2497640fd077baf12b7fac96aa09d183fe7343575db1ea973de11127d6d2718` |
| `munich/munich_low_returns.npz` | `684e00effebb399b21d225600688a677c56092c4cf52f00f83eb63d699c4f456` |
| `munich/munich_tiles.json` | `050bfa0524b88e044a01796a5dabfd0a2e146e7edca5e955152517bfd8b88c6c` |
| `munich/munich_truth.csv` | `3b2733e6b04287c871bc2d53f74766ce3efec3a34c225a58379ce832401149e6` |
| `oc.json` | `7a2b3357a235232b5a18d7fe0ec948aa43706a2e59a79a9976cfb63ab6765596` |
| `truth_errors.json` | `00b7b6ac6394e8ea369af8f3b896f8c140281f0e522b1450b802efa9ff0bdb58` |
| `virtual/virtual_cells_leaf_on.json` | `2820a356b395837491fcb1daf269bd70ba323c57bf70bff0b9fc40aecb3253ea` |
| `virtual/virtual_cells_wood.json` | `9da814b6a0736975cdefc7efa1500b29eeae3f5bf54bd00c939b2868308b23e6` |
| `virtual/virtual_truth_leaf_on.csv` | `0e7980431a1a7d5a11efcef21dc2296d8d18e6ba5b01b1aac843fd9b7029aee3` |
| `virtual/virtual_truth_wood.csv` | `113a2271fa9f3885fdb75f8e32d2bcf6977d0f9d71eec8b63f2397432ebd5aff` |
| `weiser/ground_check.json` | `97bb0e491c3265914e441ac4f7dfb71164e8dd80750cb21a037eb7567d258eeb` |
| `weiser/weiser_cells.json` | `fff04fed228b6efac44a0df23409159b0c1034171a496d80223648be0e284ea5` |
| `weiser/weiser_stems.csv` | `de96b05a5ef8a58f6d8d62d2ee653c7f21e1d458d677550f8453ef0f053a5562` |
| `weiser/weiser_truth.csv` | `fa0c40e4f40e01c085d4b25480126a5a8313df1384dd0870bca346c22330ffb6` |
| `wytham_spread.csv` | `144dd80eb540b20401f2fe760172b2bc99907396d64af8b9178956ff8236bf92` |

## Bavarian tiles

Flight dates are UTC, from every point's GPS time. The laser tiles match the survey's published sha256.

| Laser tile | Flown | Last-Modified | sha256 |
|---|---|---|---|
| 687_5336 | 2022-02-27 | 10 Mar 2023 | `b4a54d6da8c1ac78411930b3afe2c5f02abc2122d567e2e3aa9ca130d52ea525` |
| 688_5332 | 2022-02-25 | 10 Mar 2023 | `9120466082f96500c7e6a8df21373486d9328499881bb76191d200e102516898` |
| 688_5334 | 2022-02-25, 2022-02-27 | 10 Mar 2023 | `40beb45e19835a53328b360d9fe723c5cfd26620975a69dbb59729bbdf4abbb8` |
| 688_5335 | 2022-02-27 | 10 Mar 2023 | `b491592cc1f8f044f0b71cea31398c59da1db68a5bcd4549da99b2899e708066` |
| 688_5336 | 2022-02-27 | 10 Mar 2023 | `d2e75c6232f8d8a0895b5033d48c34667b88feec2445d871a6449c12a4aa7d8c` |
| 689_5332 | 2022-02-25 | 10 Mar 2023 | `861b794580901f7cffeee43923749b53de9cb82aa11f3d664cfe9387690ebf95` |
| 689_5333 | 2022-02-25 | 10 Mar 2023 | `e919e0d023241fa12c2c7b3e08ab3eaf8b78e2e279f6c48707fa82da7dac677d` |
| 689_5334 | 2022-02-25, 2022-02-27 | 10 Mar 2023 | `07b7001d76f4552614e79db6f3bbe831b560c0f83e161f3b6a3ca045744ce5dc` |
| 689_5335 | 2022-02-27 | 10 Mar 2023 | `3f841e14fdbc3e9921117a09bb97ddcda7a0a9db5ab71684ffbad9a00598c8ec` |
| 689_5336 | 2022-02-27 | 10 Mar 2023 | `41089ff22b243fe44272d1e6557b462b97cf4440a1f129f90387cf3ddf536928` |
| 689_5337 | 2022-02-27 | 10 Mar 2023 | `1eb9963cd6f5feb872c109a5459b276be4cdf03695d983051cf06db135f52c9d` |
| 690_5332 | 2022-02-25 | 10 Mar 2023 | `043c972b3d34156d43a2c7fc7c5b1d91475e442fb13ae1b08ff28e0ec5e23f3c` |
| 690_5333 | 2022-02-25 | 10 Mar 2023 | `bece7581ad4e4f73b21eb5b311ec89c3c18d8e1e3317a7e28375f49e5dc9af79` |
| 690_5334 | 2022-02-25, 2022-02-27 | 10 Mar 2023 | `ba1a7670929a0ed17821ffd19e86eba4257d1409ba886261bf23eb805002cfc3` |
| 690_5335 | 2022-02-27 | 10 Mar 2023 | `01602b7385aaf7324f89da6183df3dbdeffa237f85bf57dc27208b554b4fc0b3` |
| 690_5336 | 2022-02-27 | 10 Mar 2023 | `98ab7ad7f4c5108ebf41bc62186b336c6cd8a70b82fceec57136a56c0188b566` |
| 690_5337 | 2022-02-27 | 10 Mar 2023 | `89fd73e672adc46760c2b04baf37dba1e6ce11153db8c78fc36925d68a5d9a58` |
| 690_5339 | 2022-02-27 | 10 Mar 2023 | `8c5fa869dfe621d31f1d66a3ed859da6c6aca24e0312663134e139a40de82a5c` |
| 691_5331 | 2022-02-25 | 10 Mar 2023 | `3c01bdce30c7772f171c203a287a733dd51de073d8ed7af1790f14b6afbf7318` |
| 691_5332 | 2022-02-25 | 10 Mar 2023 | `71858b5030c5550049fce5d05ee6d31f0d8124e6c8aa64eed3e137f6e1470857` |
| 691_5333 | 2022-02-25 | 10 Mar 2023 | `b9e7a7f834eab7af9d870918f835d49d2c24024ae2e9361216c8805d6480cc27` |
| 691_5334 | 2022-02-25, 2022-02-27 | 10 Mar 2023 | `efd9df935ca148965d3a60f888a3b060fa61867c0da5eba1aaf65c9cfa74dd28` |
| 691_5335 | 2022-02-27 | 10 Mar 2023 | `9e14119bb0af7d5a300aa3a2a19074219b4d6d290923b4b90277c317e8b33720` |
| 691_5336 | 2022-02-27 | 10 Mar 2023 | `63c64002fc55d8b99a49749b5a2e36d802186186a950c89779463274e3cb950d` |
| 691_5337 | 2022-02-27 | 10 Mar 2023 | `d81c947ab139bb8138c4e4f0f7f0c0f4cadec20077f72a4e3830ca1cd7600879` |
| 691_5339 | 2022-02-27 | 10 Mar 2023 | `fd6ff062f1ff532b94c2ff3168956c1800871432bb144c041893f1ac1f6cc5a0` |
| 692_5334 | 2022-02-25, 2022-02-27 | 10 Mar 2023 | `84751fc5ad7f8a5f8b8c2c29f46513cbda6590fdb942445af66942b4b6bcffb9` |
| 692_5335 | 2022-02-27 | 10 Mar 2023 | `01172d035d9c94fe64c1ef91a33bbcced2de25181c28b2e6cf09321cba21312b` |
| 692_5336 | 2022-02-27 | 10 Mar 2023 | `798fdf9a08b344734cc200bc05a23c5451cde00cfce6cbc4648dfa31d4c00b1a` |
| 692_5337 | 2022-02-27 | 10 Mar 2023 | `a063fd9c9d2427cfb87655390a935375cd217986349c337524f0ef660616a522` |
| 692_5338 | 2022-02-27 | 10 Mar 2023 | `5bc87d68fe99569067403f28e44cac7b5c169b63e8b64bf5e44d41a1fce34370` |
| 693_5333 | 2022-02-25 | 10 Mar 2023 | `14b7d70b0360db6f08eee5823f4f86110d459be679eb0dd8c6c7433496d3b99c` |
| 693_5334 | 2022-02-25, 2022-02-27 | 10 Mar 2023 | `a85590ba951dfd91da1e3b9337c12c5b1b928afb9e33e7aec668d6c5f670ab3a` |
| 693_5335 | 2022-02-27 | 10 Mar 2023 | `8c121771a109fd3ea05c73221a43aa0c8242e3112092d995744cec9d70ea495c` |
| 693_5336 | 2022-02-27 | 10 Mar 2023 | `e1bdc44bac128e203fc9ed908db427358f0de1ca4023a0fae94f2e50ba7114b9` |
| 694_5334 | 2022-02-25, 2022-02-27 | 10 Mar 2023 | `e20961d9d3b8a70fc4d0c24ded18e88b9b9e2a07adf1dc1e7b8109bbc392ea9a` |
| 694_5335 | 2022-02-27 | 10 Mar 2023 | `e256f17049f4160af934d9ba634e2f5ddcb1702aef4ccf493611db1475d9ed34` |
