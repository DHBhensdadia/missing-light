# Which signals could share a cause?

Use `missing-light signals` to compare a **supplied** set of candidate clocks with local observations and dated catalogue entries. Keep the raw files and report together. Neither a simultaneous quality warning nor a clock match identifies the star that dimmed.

## Inspect a field

With the installed environment active, use a new directory and a new HTML path.

```sh
python examples/shared_signals.py field-demo
missing-light signals field-demo/field.json --html field-demo/review.html --json > field-demo/report.json
```

The example generates 12 simulated light curves and two catalogue entries. Open the HTML offline.

1. Under **Exposure time**, inspect the first detector. All six sky groups contribute to a simultaneous warning. Change detectors at the same bin and compare coverage. The row for all warnings counts a group once even if several traces or diagnostics respond.
2. Under **Period**, inspect the concentration at 1.5 days. Four of six groups with clocks on the first CCD contribute and none of five on the second. The permutation rank for the first detector is about 0.065 with the default example, so the visual contrast alone merits caution.
3. Select **primary** at cycle 1 in the visit comparison. Use **Show on detector** to see the timing of a simulated pointing excursion during a genuine dip. Compare the control windows, neighbouring light curves and flagged exposures. Cycle 3 has a gap.
4. Select **Clocks**. The fainter copy was supplied with twice the original period. The two trains align across the field study. Two measured coincidences support a provisional pair. A distant star shares the clock and a detector row but stays separate. Inspect the nearby binary reference and the deliberately mistimed planet.
5. Use the family links to return to a pair, or switch back to the preserved time or period selection. **Method & source** lists evidence fingerprints, release notes, trial settings and the motion preference. Night, Paper and Mono affect presentation only.

The signed depth is a screening measurement. For individual candidate interpretation and multiple baseline checks, see [transit vetting](vetting.md). For clock identity and claim history, see [reference evaluation](references.md).

## Build a study

All paths are relative to the study JSON unless absolute. The generated `field.json` is a working schema example. The following smaller study runs without observations. It can compare clocks but cannot establish a family from measured visits.

```json
{
  "start_jd": "2457000",
  "end_jd": "2457012",
  "bin_minutes": 60,
  "radius_arcsec": 40,
  "series": [],
  "positions": [{"target": "Field A", "ra": 359.998, "dec": 7}],
  "signals": [{
    "id": "primary", "target": "Field A", "epoch": "2457000.75",
    "period_days": 2, "hours": 2, "epoch_error_min": 1,
    "period_error_s": 4, "correlation": -0.25
  }],
  "known": [{
    "id": "near-eb", "target": "Field B", "epoch": "2457000.753",
    "period_days": 4, "hours": 2, "epoch_error_min": 1,
    "period_error_s": 4, "correlation": -0.25,
    "ra": 0.003, "dec": 7, "kind": "binary",
    "source": "Synthetic comparison", "captured": "2025-05-01"
  }]
}
```

- Use full BJD TDB decimal strings for the epoch and the half-open observing interval. Convert catalogue dates explicitly. A column labelled BJD alone does not establish its time scale. Use coordinates in ICRS degrees at a common epoch. The same target must have a consistent position within two arcseconds. Supply extra positions only for candidates without observations.
- Use unique signal identifiers. Multiple signals per target are allowed. Supply the candidate period in days and total duration in hours, one-standard-error timing inputs in minutes and seconds, and their correlation in [−1,1]. Zero errors declare a fixed clock. Record that assumption separately if the catalogue lacks uncertainties. Each reference adds its position, source citation, capture date and kind (`planet`, `binary`, `candidate` or `other`). No live catalogue is queried.
- Use one observation per target per sector, including comparison stars. Supply clocks from comparable searches. An object without a clock contributes exposure evidence only. Period comparisons count a candidate wherever its target is represented. Separate studies by sector if the clock lists differ between sectors.

### Native TESS SPOC light curves

Replace a positions-only entry with a series such as `{"fits":"target_lc.fits","column":"PDCSAP_FLUX"}`. Use `TIC:123` for the corresponding TIC identifier. Both SAP_FLUX and PDCSAP_FLUX are supported. The reader checks the SPOC TDB clock, release metadata and raw FITS checksums, and reports verification disagreements. It uses SAP_BKG, POS_CORR1/2 and quality flags. Approximate detector coordinates are median unflagged moment centroids. These vary with crowding. They cannot establish readout coupling. Review the [sector notes](https://heasarc.gsfc.nasa.gov/docs/tess/data_release_notes.html) and any anomalous header checks.

### Prepared data

A series can instead use an [imported table](ingestion.md) and optional local telemetry.

```json
{
  "table": "table.json", "sector": 7, "camera": 1, "ccd": 2,
  "ra": 32.5, "dec": -8.2, "pixel": [148.2, 716.3],
  "telemetry": "channels.json"
}
```

Use null for an unknown pixel position or a missing telemetry file. Pixel order is column, row. In the telemetry file supply `observation_sha256` for the exact table bytes and `rows` containing arrays in this order.

| Entry | Meaning |
|---|---|
| 1 | Matching integer cadence, unique within the table |
| 2 | Background in consistent linear units, or null |
| 3 and 4 | Column and row pointing corrections in pixels, or null |
| 5 | Barycentric correction in seconds to subtract from the reported time, or null |

Use corrections for every timed sample in the study or none. For a sector with no corrections, the map labels its bins as a barycentric proxy. Direction-dependent timing offsets can move events across a bin boundary. The detector clock is an acquisition-time approximation obtained by subtracting the correction. All transit predictions use the original barycentric times. Prepared quality values stay numeric. TESS flag names are applied only to native products, with raw values retained. Missing channels and constant diagnostics with no robust scale cannot exclude an artifact.

## How comparisons work

**Simultaneous warnings.** Within a sector, camera and CCD, neighbouring targets connected inside the selected great-circle radius share one vote. This conservative suppression of duplicate votes has no bearing on the family assignment. Rows with a valid timestamp count as coverage even if flux is missing. A time bin is active for a group if any covered row has a nonzero quality value, background excess of at least 6 robust scales, pointing step of at least 6, absolute flux step of at least 8 or clean dimming of at least 5. Use the median and 1.4826 times the median absolute deviation over the study series. Pointing combines both standardized first differences in quadrature. Steps spanning gaps longer than three median intervals are excluded. These thresholds are exploratory. Intrinsic variation, finite sampling and spacecraft motion can all contribute.

Rotate each group's full hit pattern over its own covered bins, independently. Compare the detector's largest simultaneous count with the maximum in each replay. Gaps retain their original coverage. Rotation compresses gaps and assumes exchangeability over the available positions. The inspector shows other CCDs in the same sector separately. On dense charts adjacent display columns show maxima and the cursor retains the individual bin.

**Period concentrations.** Count a sky group once within a factor of 1.005 of each supplied candidate period. Compare fractions among groups with clocks on the selected detector and all other represented detectors in its sector. Randomly reassign entire group vectors, holding detector sizes fixed. The reference maximum spans the full supplied period grid and all compared detectors within that sector. Without a comparison population there is no permutation rank. This contrast describes the supplied candidate sample. It cannot estimate occurrence rates or undo selection effects.

**Visits.** Evaluate a full-duration central window against a line through two sideband medians at distances of 0.75 to 1.75 durations. Use finite unflagged flux, at least three rows in each region and coverage reaching both sides of the centre. The score divides median loss by a robust sideband scale times 1.2533 times the square root of the sum of inverse centre and sideband sample counts. This approximation ignores temporal dependence and unequal sideband leverage. Keep an unsupported score missing. Compare windows three durations earlier and later, skipping controls whose baselines intersect declared events. A shared instrument warning requires a trigger, at least one measured quiet control and the same diagnostic in a common time bin on another sky group of that CCD. For quality flags at least one bit must match. Dim flux alone does not count as an instrument trigger. All visits remain visible.

**Clock matches.** Test the nearest integer ratio from one to six. Let the timing allowance be 5% of the shorter duration. The period mismatch must fit within three combined period errors plus that allowance divided by the number of long-period intervals (at least one). Fix the cycle mapping at the first long-period centre. At cycle n use variance σ₀² + 2nρσ₀σₚ + n²σₚ² in common units, adding the two clocks' variances under independence. Each residual must fit the allowance plus three propagated errors. Limits wider than half the shorter duration are inadequate. A first prediction already outside half a duration can stop the comparison early. Require two aligned centres in the study. Transit timing variations and aliases outside this family need separate work.

**Possible families.** Require distinct targets, great-circle proximity, compatible clocks and two distinct matching cycles with measured dip scores of at least 3 in both apertures, free of quality, pointing and background triggers. A flux step alone is allowed. Known catalogue entries are comparison evidence only. Row or column alignment within one pixel on the same detector is recorded separately. Each component needs every direct link and one signal per target. Chains remain unresolved. A family identifies neither the parent nor the contaminating mechanism.

**Chance controls.** Shift each target by a random fraction of a cycle between −½ and +½, sharing that fraction across its signals. Recheck proximity, timing, common cycle labels and grouping. The shifts hold measured cycle labels fixed and move them with the ephemeris. They do not remeasure flux or rerun discovery. The output distinguishes compatible nearby clocks, direct links and complete groups. For all replay families the tail rank is (1 + number at least as large) divided by (1 + trials). A rank is conditional on that procedure. The example yields one accidental family in 199 shifts.

## Reproduction and limits

The default seed is 9049, with the next seed for clock shifts. Use `--trials` from 39 through 999, default 199. JSON format `signals/1` preserves inputs by fingerprint, detector tracks, coverage, exposure triggers, visit controls, all pair comparisons and replay counts. Days are relative to the study start unless explicitly given as full dates. Time bin indices in JSON start at zero. The inspector numbers them from one. Use new output paths and keep reports private.

Up to 48 series, 400,000 total input rows, 64 extra positions, 80 clocks, 512 cycles per clock, 4,096 visits and 8,192 time bins are supported. Use 0.1–3,660 days, 2–1,440 minute bins and a 1–3,600 arcsecond radius. Large replays may require narrower cohorts. No GPU, browser service or remote connection is required.

The comparison draws on [Kepler ephemeris matching](https://arxiv.org/abs/1401.1240), [TESS period pileups](https://arxiv.org/abs/2301.01900), [TESS source localization](https://arxiv.org/abs/2204.06020), the [TESS catalogue of eclipsing binaries](https://archive.stsci.edu/hlsp/tess-ebs), [TOI column definitions](https://exoplanetarchive.ipac.caltech.edu/docs/API_TOI_columns.html) and [TESS quality flags](https://lightkurve.github.io/lightkurve/_modules/lightkurve/utils.html). This tool uses its own screening thresholds and controls.
