# Audit a night of observations

After [setup](../README.md), activate the environment or prefix commands with `uv run --offline --no-sync`. Work from the checkout with trusted local files. Only the examples use synthetic data. Use fresh output directories outside Git for your observations.

## Which star is it?

```sh
missing-light ingest resolve examples/stars.json --name "Variable A" --epoch 2010 --radius 2
missing-light ingest resolve examples/stars.json --position 0.001 0 --epoch 2010 --radius 2 --json
```

Both commands request review and exit 1. In the [example field](../examples/stars.json), Star A moved 7.2 arcseconds in ten years, crossing zero right ascension. Star B is only 0.72 arcseconds from the predicted location, with unknown motion. The alias identifies A. A position alone leaves both candidates. Neither establishes which star dimmed.

Use a dated local catalogue with unique IDs and alias lists. TIC spellings such as `TIC:12` and `TIC 0012` match. Use ICRS degrees, Julian years (1800–2200), a search radius in arcseconds and both motion components in milliarcseconds per year or both null. The RA component includes cos(dec). The resolver projects constant tangential motion at unit distance, omitting radial velocity, uncertainties and parallax. Review no match, competing positions, unknown motion between epochs or motion of at least half the search radius. The observer supplies the target in the mapping after review.

## What survived?

```sh
missing-light ingest read examples/night.csv --map examples/night.json --exclude "3=cloud" --row 1 --timeline --save ../night-review
missing-light case ../night.sqlite init --by observer --question "Which measurements can we use?"
missing-light case ../night.sqlite revise --by observer --input ../night-review/table.json --reason "Exclude cloud"
```

The [CSV](../examples/night.csv) contains five rows. The [map](../examples/night.json) declares six nominal slots between the first and last cadence. Row IDs start at zero after the header.

| Cadence | Original row | Result |
|---|---|---|
| 10–11 | 0–1 | Usable. Row 1 has magnitude 10.02 and relative flux about 0.98175. |
| 12 | — | No recorded row. The cause is unknown. |
| 13 | 2 | Missing time, missing flux and a quality flag together cost one slot. |
| 14 | 3 | Excluded because of cloud. |
| 15 | 4 | Usable. |

Three lost slots × 864 seconds give 2,592 nominal seconds of loss. The 50% slot duty describes sampling support. Photon collection also depends on exposure, dead time and shutter behavior. A slot outside the recorded range cannot enter the denominator.

A saved directory holds the original bytes, the personal mapping if applicable and `audit.json` with fingerprints, raw fields, conversions, row IDs, decisions and overlapping causes. A completed write ends with the audit. Only ready selections include `table.json` for [case revisions](investigations.md). Retain the audit alongside the case for uncertainties and the complete history. The table omits explicit exclusions and retains flagged or missing measurements, which are ineligible for measurement.

To undo the exclusion, reread the original without any repairs. Four slots now qualify. The first directory stays intact.

```sh
missing-light ingest read ../night-review/source.csv --map ../night-review/mapping.json --save ../night-original
```

Use `--sort` to order the projection by cadence, or by midpoint with missing times last if cadence is absent. Without cadence numbers the ledger covers only stored rows and uses their original indices. Inspect interval changes beyond the greater of 1 ms and 1% of expected separation. Repeated `--exclude ROW=REASON` options use original row IDs even after sorting. For documented exclusions supply `--events FILE` with a JSON list such as `[{"first":12,"last":13,"reason":"tracking failure","source":"observatory log 7"}]`. Bounds are inclusive cadence numbers inside the observed span. Do not sum per-cause counts.

## Map personal data

Copy the example map. Use exact, distinct headings for time and flux. Optional channels are `cadence`, `quality`, `error`, `normalization` and `exposure`. Use nonnegative integer cadences and flags. Any nonzero flag excludes a sample. Without a flag column zero is assumed. Provide either a per-row exposure in seconds or one `exposure_s`. Both exposure and nominal `cadence_s` must be positive. Empty, NA, null and NaN numeric measurements mean missing. Use plain decimal day values with up to 18 fractional digits.

- Linear photometry uses `"kind":"flux"` and the actual unit, for example `"unit":"relative"`. Omit `reference_mag`. Separate different filters and baselines using normalization labels.
- With `"kind":"magnitude"` and `"unit":"mag"`, supply a fixed reference magnitude. Relative flux is 10 raised to −0.4 times the magnitude difference. The first-order standard error is 0.4 ln(10) times flux times the magnitude error. This assumes small errors and ignores reference uncertainty.
- For a FITS binary table add `"extension":"PHOTOMETRY"` with its actual unique name. Use scalar columns. Declared units must agree with the file. Vector cells, integer null sentinels and additional time offsets are unsupported. Check the instrument documentation before declaring any clock.

### Clock choices

| Clock | Interpretation |
|---|---|
| `BJD_TDB` | Full barycentric Julian date. |
| `BTJD_TDB` | BJD_TDB minus 2457000 days. |
| `JD_UTC`, `MJD_UTC` | Terrestrial observatory UTC. Supply site and direction. MJD is JD minus 2400000.5. |
| `unknown` | Retain readings and withhold the analysis table. |

Use `stamp` of `start`, `middle` or `end`. The shift to midpoint uses half the exposure with the appropriate sign. For UTC, add a mapping field like `"site":{"lon":70,"lat":20,"height_m":100,"ra":344.6,"dec":39.65}` with east longitude and latitude in degrees, ellipsoidal height in metres and ICRS target degrees at observation. Astropy uses local Earth orientation data, its built-in ephemeris and a fixed distant source. Corrections can fail outside available coverage. Barycentric inputs reject a site. A missing site for UTC blocks export. The output stores midpoint BTJD_TDB with the reference stated separately. Decimal precision does not establish clock accuracy.

## Check a TESS product

```sh
missing-light ingest check lightcurve.fits --json
missing-light ingest read lightcurve.fits --pixels target-pixel.fits --flux SAP_FLUX --row 0 --save ../sector-sap
```

Omit `--map` for supported TESS SPOC light curves. The default flux is PDCSAP_FLUX. The optional pixel companion must agree on target, sector, camera, CCD, release, processing version and cadence duration. Rows join by cadence number. Both missing times can agree. Inspect mismatches in `fits.pixels.issues`. This checks correspondence without extracting photometry from the images. TIME is already corrected. TIMECORR stays in the audit and TIMEDEL supplies the nominal bin width.

The [FITS checksum convention](https://fits.gsfc.nasa.gov/registry/checksum/checksum.pdf) covers the original padded header and data. The report separates this check, DATASUM when present, and Astropy's results. A raw failure blocks export. A library disagreement with valid raw bytes, a data-only check or absent checks warrant review against a trusted archive copy. None proves authenticity.

## Automation and limits

- Add `--json` for machine output. `read` exits 0 when a table can be prepared, including with advisories. It exits 1 for blockers such as unresolved clocks, duplicate or reversed observations, invalid errors on measured flux, invalid exposures, mixed normalization, no usable measurements or inconsistent pixel rows. A blocked audit can still be saved.
- `check` exits 1 for any HDU without a verified result. `resolve` exits 1 when review is needed. Invalid requests and unreadable or unsupported inputs exit 2. Always inspect notices.
- Use up to 40,000 rows per observation, 8 MiB per CSV, input JSON or prepared table, and 96 MiB per uncompressed FITS file. Keep private files and observatory coordinates out of version control.
