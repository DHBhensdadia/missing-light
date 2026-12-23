# Survey evidence offline

Run `missing-light survey --help` for five entry points. Each accepts `--json` for the full record. Use trusted local inputs and keep generated reports private. The commands never fetch archive files. An unsupported comparison or missing optional evidence is a recorded result. An invalid request or unreadable input exits with code 2.

## Try the synthetic survey

After [setup](../README.md), run from the checkout. Activate the environment or prefix each command with `uv run --offline --no-sync`. Choose a fresh directory. All target identifiers and measurements in this exercise are simulated.

```sh
python examples/survey_trial.py ../trial
missing-light survey inventory ../trial/targets.csv ../trial/files.txt --sector 1 --cadence 120 --processing 0001 --local ../trial/early.fits --release 1 --parent ../trial/parent.csv --other-cadence-targets ../trial/fast.csv
missing-light survey flux ../trial/early.fits --epoch 0.5 --period-days 1 --duration-hours 1.44 --threshold-ppm 9000 --html ../trial/compare.html
missing-light survey seasons ../trial/early.json ../trial/late.json --reference-jd 2457000 --epoch 0.5 --period-days 0.997 --period-days 1 --period-days 1.003 --duration-hours 1.44
missing-light survey profile examples/stellar.json --tic 17 --solution photometry --json
missing-light survey validation ../trial/tess2019255032927-s0001-s0001-0000000000000017-00001_dvr.xml --tic 17 --tce 1
```

Expect one of two requested targets in the selected archive list. The first dip clears the cut only in SAP. The next window is excluded. The one-day trial wins across the two seasons. Select `spectrum` to see why the density calculation becomes unavailable. The validation command returns only a withheld status until you explicitly use `--reveal` outside blind work.

## Reconcile a sector and audit selection

Start with a [TESS target list](https://tess.mit.edu/public/target_lists/target_lists.html) and the corresponding [MAST listing](https://archive.stsci.edu/tess/bulk_downloads.html). Record sector, cadence and catalogue version with your files. The sector and cadence of a target CSV are supplied by the caller. Verify those against the original list. Inputs are UTF-8, up to 8 MiB per table or index.

- Target CSVs require TICID, Camera and CCD. Lines beginning with # are ignored. Matching repeats collapse by TIC. Conflicting detector assignments or covariates are rejected. Optional columns are Tmag, Radius in solar units, RA and Dec in degrees.
- Use one official light-curve filename per line, or the MAST seven-field curl listing as inert text. The parser never runs the script. Choose the processing code from the filename, retaining leading zeroes. The report distinguishes listed files, repeated lines, unique TICs, reprocessed targets and out-of-scope lines. Missing from this index does not imply an unobserved star.
- Supply `--local` with individual uncompressed SPOC light curves or directories containing only such .fits files. Only immediate children are examined. Choose the header's DATA_REL with `--release`. Each file is checked separately for structure, integrity, identity, cadence, sector and detector agreement. Review the per-HDU status in JSON. An absent checksum gives weaker assurance. Archive processing codes and FITS releases are separate selections. Local presence is an inventory check. Use [ingestion](ingestion.md) to establish scientific usability.
- Supply `--parent` with a separately defined eligible population, one TICID per star and optional covariates as above. The audit retains the parent IDs, unknown cells and targets outside the parent. Tmag boundaries are 10 and 13, radius boundaries 1 and 2. Sky strata use 90-degree RA quadrants and hemispheres, with the equator assigned north. Fractions use every parent star in the stratum, including an explicit missing stratum. These are descriptive counts. An eligible parent must share the intended sky footprint and epoch. A target list alone cannot establish occurrence rates.
- Use `--other-cadence-targets` for the same sector's other target list, 20 or 120 seconds. Compare selection fractions and overlap within the same parent. Archive availability refers only to the main cadence.

## Inspect corrections at a common time

`survey flux` reads both SAP_FLUX and PDCSAP_FLUX from a single [SPOC product](https://heasarc.gsfc.nasa.gov/docs/tess/data-products.html) through the existing importer. Epoch is BTJD, the offset from BJD 2457000 in TDB. Supply a positive duration D and a period longer than 4D. The limit is 256 predicted centres in the data span. Nominal measurement support is ten per band unless `--minimum` changes it.

The join requires matching cadences, times and flags. A missing value in either series removes that pair from both estimates. The [same median window rule](linked.md) gives each series its own baseline. Loss change equals corrected loss minus SAP loss. A cut is inclusive and descriptive. A difference can reflect detrending, [crowding correction](https://heasarc.gsfc.nasa.gov/docs/tess/UnderstandingCrowdingv2.html), noise or missing evidence. These series share photons.

Open the new HTML file in a current browser. Choose a cycle or select its table row. Compare the circles and crosses or isolate one series. Click a point or use the exposure slider and arrow keys to read the native values. Cycle selection preserves each window's last exposure while the page is open. The lower ticks retain exclusions. Unsupported comparisons have no paired trace. Method & source lists processing, crowding, flux fraction and any integrity notices. Use Display to change contrast. Escape returns from the dialog.

## Compare seasons

Supply two to 32 [prepared tables](investigations.md) for the same target, flux column and unit. Each observation name identifies one season. Fragments of one season must use the same reduction and release. The command shifts exact decimal offsets to the requested TDB reference. It collapses duplicates only when observation, cadence, physical time, flux and quality agree. Conflicts, equal midpoints with different keys and overlapping usable spans of different seasons require reconciliation before fitting. Midpoints cannot establish overlap of finite exposure intervals on their own.

Repeated epochs and periods form a Cartesian grid. Up to 256 trials, 200,000 input rows and five million sample evaluations are supported. A box includes points within half a duration of the nearest predicted centre. In each season estimate separate means inside and outside, signed loss and residual RMS. Each trial uses the same finite, quality-zero observations. Require at least three samples in each group per season by default. A season without support leaves that trial unranked.

For each season and model, let `s` be the residual RMS, `σ` the greater of s and one millionth of the season mean, and `n` the number of eligible samples. The Gaussian cost up to an additive constant is `n (2 log σ + (s/σ)²)`. Sum the flat-minus-box cost across seasons. The floor regularizes exactly flat simulations. Scores reward brightening as well as dimming, so inspect the signs. Ties retain every best index. No improvement and insufficient support are explicit outcomes. This fixed-duration comparison cannot provide a false-alarm rate, timing uncertainty or a physical fit. Correlated noise and sparse seasonal coverage can favour aliases.

## Keep stellar solutions separate

Use [stellar.json](../examples/stellar.json) as a schema. Supply a numeric TIC and uniquely named solutions with source references. Each estimate has a value and nonnegative lower and upper error magnitudes. Use null for an unknown error and omit unknown estimates. Mass, radius, density and luminosity use solar units. Temperature uses kelvin. Convert log quantities and signed catalogue error columns before use.

Reported values are never overwritten. The derived block uses the same solution's mass divided by radius cubed and radius squared times the fourth power of temperature relative to [5772 K](https://arxiv.org/abs/1510.07674). Limits use the extreme input bounds under those monotone relations. Missing bounds stay missing. These envelopes ignore covariance. Disjoint reported intervals flag disagreements for review without assigning significance.

## Inspect pipeline evidence only after unblinding

The default validation path returns before inspecting the filename or reading the file. Use `--reveal` only in a separate review step. The ordinal identifies a threshold-crossing event within a particular [SPOC validation run](https://spacetelescope.github.io/mast_notebooks/notebooks/TESS/beginner_astroquery_dv/beginner_astroquery_dv.html). It is neither a TOI suffix nor a cross-release identity.

Keep the original DVR XML basename, which encodes the timestamp, sector span, TIC and processing code. The reader accepts the 2018 TESS DV namespace and checks target identity, candidate count, ordinal and fit association. It separates the search ephemeris from the all-transits fit. Preserve pipeline sentinel values and check convergence before interpreting parameters. The filename supplies the sector span and processing identity. Do not rename files across runs.

Matching sibling DVS and DVR PDFs are located by exact name. The DVS includes the two-digit candidate number. PDF checks only establish file presence, header, end marker and digest. Read the original report to evaluate plots or conclusions. Missing reports, fits and unmatched candidates remain distinct. No automatic host or planet verdict is assigned.
