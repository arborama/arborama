# A0 development input annex, 21 December 2026

Recorded before the five-tree HELIOS++ run. This annex covers a development
proxy only. Section 5 requires a spread check before the complete A0
filing. Keep the confirmation set closed. Verify the source sensor, beam,
relative specification and scanner choice before accepting a final preset.

* Wytham optimised run 1 in order 927e, 416a, 1390b, 1179, 727. First
  matched Python seed 101, direct F1, factor eight, validated settings
  and credits in DEVELOPMENT.md. Translate the first cylinder foot to
  (0,0,0). Use capped 16-sided cylinders and two-sided leaf triangles on
  a 60 m square ground plane. Classify by object. Use a constant synthetic
  colour image solely for the crown stage and an arbitrary metric grid
  at Wytham latitude for solar geometry. Use the nearest seed and count
  split and missing crowns. Arborama 7c61f2a, defaults, 32 members per arm,
  own segmentation, pulse resampling for M, paired seed 20261220.
* HELIOS++ 2.2.2, separate executable, SR22 linear path mount. Three
  parallel 90 m active passes, positive X, laser altitude 2500 m,
  166 m/s, 300 lines/s, 1.5 MHz, ±20 degrees, beam sample quality 3,
  bin 0.25 ns, window 1.5 ns. One uniform cross-track phase per tree
  with PCG64 seed 20261221 in [-285,285] m plus [-570,0,570] m. This
  stratifies the usable swath with edge clearance for the entire plot.
  HELIOS seed 20261221 plus zero-based index. Target about 15 all returns
  per square metre across three passes. Record actual density.
* Open Auckland 2024 Part 1 tiles CL2_BA32_2024_1000_4506, 4304, 4209,
  4504 (.laz) were checked locally. Angles reach 19.998 degrees either
  way. First returns on source 2487 in 4304 have median spacing about
  0.656 microseconds and at most seven returns per pulse. Gaps and GPS
  rounding limit inference. This motivates a custom 1.5 MHz scanner.
  Divergence 0.25 mrad and pulse length 4 ns are engineering assumptions
  from the bundled VQ-780i example. Flight geometry is synthetic. Neither
  sensor identity nor actual beam width follows from these files.
  The registration supplies the density target including Christchurch.
* [Auckland survey report](https://object.cloud.sdsc.edu/v1/AUTH_opentopography/www/metadata/NZ24_Auckland_metadata.pdf)
  gives post-adjustment vertical 0.069 m and expected horizontal 0.38 m
  at 95%. Apply independent Gaussian errors after tracing, with zero
  attitude noise. Per-pulse platform x and y SD each 0.38/1.96 m,
  z and per-return range SD each 0.069/1.96/sqrt(2) m. One constant
  Gaussian displacement per strip with SD 0.08 m on each axis per
  section 7.1, using the interswath RMSDz limit in Table 2 of the
  [NZ base specification](https://www.linz.govt.nz/sites/default/files/pgf_version_new_zealand_national_aerial_lidar_base_specification.pdf)
  as a fallback pending confirmation of the contract. PCG64 noise seed
  20261221 + 100 + zero-based tree index. Preserve return grouping in
  LAS 1.4 point format 6 with unique synthetic GPS week times.

Scanner SHA-256 for `linz_mid.xml` is `7fe1590713237ca117c5fdb186f5240c39706258e2c3883ef0e0999912a91ba3`.

```xml
<?xml version="1.0"?>
<document>
  <scanner id="linz_dev" name="LINZ-mid development proxy" optics="rotating"
    accuracy_m="0" beamDivergence_rad="0.00025" pulseFreqs_Hz="1500000"
    pulseLength_ns="4" rangeMin_m="100" scanAngleMax_deg="20"
    scanAngleEffectiveMax_deg="20" scanFreqMin_Hz="20" scanFreqMax_Hz="300" maxNOR="7"/>
</document>
```

## Addendum before the second run, 21 December 2026 NZDT

[Woolpert's Auckland Part 1 report, p. 5](https://object.cloud.sdsc.edu/v1/AUTH_opentopography/www/metadata/NZ24_Auckland_metadata.pdf#page=5)
identifies TerrainMapper2 unit 527 on all seven listed flights.
[Leica's TerrainMapper-2 specifications, p. 2](https://leica-geosystems.com/-/media/files/leicageosystems/products/datasheets/leica%20terrainmapper-2-ds.ashx?hash=734AAE55A85FF67D2A43AB1F38FFEF4C&la=en#page=2)
give nominal 0.23 mrad divergence at 1/e², up to 2 MHz depending on
height, up to 300 scan lines/s and an oblique pattern. The sensor is
now identified. The report does not certify the exact pulse rate,
beam shape, scan trajectory or strip error used by this proxy.

Repeat the same five development flights with only the divergence
changed from 0.25 to 0.23 mrad. Use the same source archive, trees,
mesh, scanner settings otherwise, noise and ensemble seeds, and both
32-member primary arms. Recheck the spread gate and the same four
reference diagnostics. The whole-strip secondary is retained on the
initial configuration only. This comparison was planned after the
initial results. Keep both sets. An oblique survey is still approximated
by rotating scan lines. No held-out cases or A0 freeze are involved.

Sensitivity scanner SHA-256 is `80c806959b6677aa3f895b44a38dce7a7fc5829f008719499308154b560d426d`.

```xml
<?xml version="1.0"?>
<document>
  <scanner id="linz_dev" name="LINZ-mid development proxy" optics="rotating"
    accuracy_m="0" beamDivergence_rad="0.00023" pulseFreqs_Hz="1500000"
    pulseLength_ns="4" rangeMin_m="100" scanAngleMax_deg="20"
    scanAngleEffectiveMax_deg="20" scanFreqMin_Hz="20" scanFreqMax_Hz="300" maxNOR="7"/>
</document>
```
