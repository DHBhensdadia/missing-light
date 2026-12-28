# Missing Light

Tools for investigating dips in stellar brightness and identifying which star in a crowded field dimmed. The initial focus is TESS photometry. The local tools keep a record of selections and judgements, measure loss in supplied windows and replay those measurements against the original evidence. Start with a local TESS SPOC light curve, mapped personal observations or a prepared table.

**[Missing Light 0.2.0](docs/release.md)** · Local exploratory research with Python 3.12–3.14. [Open the tool atlas](docs/atlas.md) to explore a simulated dip, or [verify and install a release](docs/release.md#install-the-verified-build). Review the [scientific limits](docs/candidate.md#what-the-checks-establish) before interpreting a signal.

Version 0.2.0 includes a [local observation workspace](docs/workspace.md) for importing light curves, comparing reductions, [testing competing transit periods](docs/workspace.md#compare-possible-periods), [tracing a dip to its possible sources](docs/workspace.md#trace-the-source-of-a-dip) and resuming seasonal runs. Try a simulated night or a pair of dips across an observing gap. Open [Validate](docs/workspace.md#measure-sensitivity-and-survey-support) to replay a search under noise, compare frozen predictions and trace missed signals into the limits of a survey.

Upgrading from 0.1.0 or a candidate build? Keep the original installation for unfinished search and training jobs. [Stage alongside it and rehearse rollback](docs/deployment.md) before switching.

[Plan and reconcile observations](docs/workspace.md#plan-and-reconcile-observations) to check a full visit against twilight, record what came back and compare joint, timing and orbital models.

[Review a campaign](docs/workspace.md#review-a-campaign) to check calibration, revisit a dated prediction or collect independent judgements within a fixed budget. [Communicate a measurement](docs/workspace.md#communicate-a-measurement) covers verified handoffs, practice cases and observation updates.

Before working with observations, set up a [private workspace](docs/privacy.md). The guide covers older jobs, files that can travel to a worker, review permissions and recovery copies.

[Back up a local database](docs/snapshots.md) before an upgrade or long run. Verify the recovery copy against a separate receipt and restore it to a fresh path.

## Check your installation

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run these commands from the checkout. CI uses uv 0.14.0. The default is Python 3.14, with support for 3.12 through 3.14. Initial setup needs access to Python and package downloads unless they are already cached.

```sh
uv sync --locked
uv run --locked missing-light doctor
```

The diagnostic uses synthetic samples and a disposable SQLite file. It reads no observations and needs no credentials, network connection or GPU. To run without syncing or downloading anything after setup, use `uv run --offline --no-sync missing-light doctor`.

| Check | What must work |
|---|---|
| NumPy | Recover the expected 2,500 ppm loss after excluding flagged and missing samples. |
| Astropy | Preserve a one-microsecond separation between two TDB instants near Julian date 2,457,000. |
| SQLite | Commit one row, roll back another and recover only the committed row after reopening the file. |

Passing verifies these operations in the current environment. It cannot establish the accuracy of a telescope clock, data quality or write access to a different directory.

Use `missing-light doctor --json` in the activated environment for automation. Report format 1 includes the package and Python versions, an overall `passed` flag and an ordered list of checks with component, version, outcome, detail and remedy. The command exits with 0 on success, 1 for failed checks and 2 for invalid arguments. Usage errors go to standard error. The module entry point is `python -m missing_light`.

If a library fails, check the active interpreter and run `uv sync --locked` again. For a damaged installation use `uv sync --locked --reinstall`. If SQLite fails, check available temporary storage, permissions and Python's sqlite3 support. Rerun the diagnostic after repairs.

## Find a tool or reopen a report

Create the [offline tool atlas](docs/atlas.md) in a new file.

```sh
uv run --locked missing-light atlas atlas.html
```

Open `atlas.html` in a browser. From the study library, choose **Try Series A**, **Find methods** or **Open report** for a trusted Missing Light HTML report. The file opens offline with sample data. Start the [local engine](docs/workspace.md#start-and-stop) to work with your observations. You can switch between reports and the tool index without reloading an observation. Save any drafts before closing or refreshing the tab.

## Audit observations

Use the [import guide](docs/ingestion.md) to check competing star identities, inspect clock corrections and explain gaps before creating a case. Try this synthetic night from the checkout.

```sh
uv run --offline --no-sync missing-light ingest read examples/night.csv --map examples/night.json --exclude "3=cloud" --row 1 --timeline
```

Three of six slots remain usable. Two missing values and a quality flag affect the same slot.

## Compare survey evidence

Use the [offline survey walkthrough](docs/survey.md) to reconcile a target list with archive files, audit selection, overlay SAP and PDCSAP, compare seasons and stellar solutions, or review a particular pipeline signal. Start with `missing-light survey --help`. The walkthrough generates local synthetic inputs.

[Review a survey release](docs/survey-review.md) with `missing-light survey assess`. Set a review budget, measure the cost of a fast pass and compare changed claims with fixed controls. Use `missing-light survey watch` to reconcile saved sector listings and revised dispositions after an interruption.

[Collect independent signal reviews](docs/review.md) with `missing-light review`. Reserve a random sample alongside priority cases, prepare separate offline forms, compare paired judgements and attach a second fit without replacing anyone’s notes.

## Share a measurement or prepare a lesson

[Build a three-page report](docs/folio.md) with `missing-light folio`. Trace a plotted point to its exposure, move the case and replay every revision. Export VOTables for analysis or teach decisions about missing evidence with previously inspected examples.

## Resume a survey or run it on a second computer

Use [search jobs](docs/jobs.md) to estimate a seasonal grid, pause between targets and recover a disconnected worker's results. Start with `missing-light jobs --help`. The guide includes a synthetic interruption and return exercise.

## Find periodic dips and inspect missed events

Run `missing-light periodic --help` or follow the [two-visit example](docs/periodic.md). Compare rival periods against the original timestamps, trace a folded bin back to individual samples and inspect the limits of a search that came up empty.

## Separate overlapping transits and test a prediction

Follow the [transit template walkthrough](docs/templates.md) to compare finite exposures with an instantaneous model, search for another signal and test the earlier fit against a withheld visit. Run `missing-light templates --help` for the local command.

## Inspect a lone dip or compare possible periods

[Find individual dips without a period](docs/events.md) with `missing-light events`. Compare learned proposals with box templates, inspect joint parameter estimates and check their timing against independent answers.

Use [sparse transit evidence](docs/sparse.md) to check a partial event against detector artifacts, inspect missing transits for each possible cycle count, or test timing offsets against a regular clock. Run `missing-light sparse --help` for options.

## Measure the transit

Use the [measurement walkthrough](docs/contacts.md) to refit individual contacts, compare possible explanations for large residuals, check dilution and propagate timing uncertainties. Run `missing-light measure --help` for a supplied or search-selected clock.

## Plan a follow-up visit

[Compare nights and sites](docs/night.md) with `missing-light night`. Check when the predicted time becomes uncertain, whether both baselines fit and how the planned exposure compares with past noise. Start with a supplied ephemeris or a [verified signal report](docs/folio.md).

## Choose a test and check what came back

[Compare follow-up observations](docs/follow.md) with `missing-light follow`. Rank visits by information per hour, preview a quiet return, revisit archival photometry and check observer clocks. Freeze a prediction before recording evidence. Replay competing diagnostic orders to see which candidates they lose.

## Combine independent observations

[Fit an orbit across instruments](docs/joint.md) with `missing-light joint`. Compare cycle counts over a long gap, check passband differences, test which companions could evade imaging and fit measured stellar velocities. Inspect the reasons for withholding a mass or density.

[Investigate changing transits](docs/dynamics.md) with `missing-light dynamics`. Measure timing, duration and depth changes, compare interacting planets on later events and search for crossings of moving stars in an eclipsing binary.

[Check search recovery and false alerts](docs/scientific-checks.md) with a reproducible paired experiment. Keep observations separate from answers and compare period matches, missed events and uncertainty against known signals.

[Estimate planet occurrence and compare observing seasons](docs/population.md) with `missing-light population`. Inspect the effective number of stars behind each period and radius bin, test an apparent radius gap against uneven recovery and replay alternative observing calendars on the same simulated stars.

[Study orbital light and unusual dips](docs/light.md) with `missing-light light`. Challenge phase modulation with stellar rotation, compare both eclipses across cycles and check tail, ring or extra-dip shapes against spots, detector effects and changes in the baseline.

## Interpret a transit under different stellar assumptions

Use the [physical transit walkthrough](docs/physical.md) to compare full and grazing crossings, trace a residual back to its exposure and see how host choice affects companion size, orbital speed and irradiation. Run `missing-light physical --help` for the offline fit.

## Check uncertainty and search reliability

Use the [reliability walkthrough](docs/reliability.md) to replay a periodic search on noise, examine competing geometries and score frozen predictions against a separate answer file. Start with `missing-light reliability --help`.

## Compare pixel exposures and blended light

Follow the [aperture study](docs/pixels.md) to locate a dip in a sequence of TESS images, change the extraction mask and inspect which stars could supply the missing flux. Try `missing-light pixels --help` for the local study options.

## Locate an eclipse in a crowded field

Use [source localization](docs/localize.md) to compare a free position with catalogue stars, separate periodic variations from an eclipse, and test resolved ground observations. Run `missing-light localize --help` for options.

## Predict what another aperture should see

Use [signal classification](docs/classification.md) to train on independent systems, calibrate scores and compare shape, location and reliability at a fixed review budget. Run `missing-light classify --help` for the local commands.

For [portable training](docs/training.md), freeze the split at home, resume a fit on a second computer and verify its predictions before opening private test labels. See `missing-light training --help`.

[Replay dated evidence](docs/replay.md) with `missing-light replay`. Freeze model calls before opening later outcomes, inspect comparable transits and test whether extra observations improve decisions on the same systems.

Compare [transit windows and full orbits](docs/orbital.md) on the same held-out stars. Run `missing-light views --help` for diagnostic ablations, Kepler transfer and masked pretraining.

Use the [stellar recovery map](docs/recovery.md) to inject eclipses into a blended field, follow a missed signal through the search and estimate the alert burden from grouped null surveys. Run `missing-light recovery --help` to begin.

Use [host predictions](docs/challenge.md) to freeze rival eclipse scenarios, test a later independent visit and inspect how the conclusion changes with calibration or a missing background source. Run `missing-light challenge --help` for the local workflow.

## Check a field for shared signals

Use the [shared signal walkthrough](docs/signals.md) to compare exposure warnings across detectors, check possible clock aliases against a dated catalogue and see whether repeated dips might be copies. Run `missing-light signals --help` for the offline study options.

## Test competing explanations

Open the [transit vetting guide](docs/vetting.md) to compare eclipses, rotation, a planet crossing active regions and an isolated disturbance. Run `missing-light vet --help` for options. The offline report shows which observations could change the interpretation.

## Compare transit searches on matched controls

Use [controlled trials](docs/trials.md) to inject an exposure-integrated signal, compare equally deep alternatives and measure recovery under a shared review cap. Start with `missing-light trials --help`. The example generates two artificial noise backgrounds.

## Check what baseline removal changes

Use [baseline inspection and paired audits](docs/baseline.md) to overlay a local trend on the input, check individual flags and see how much injected depth survives each operation. Run `missing-light baseline --help` to compare median, biweight and cubic fits in physical time.

## Separate stellar variability from a possible transit

Use the [variability walkthrough](docs/variability.md) to compare joint and sequential searches, check comparison stars for shared eclipses, inspect Gaussian baseline uncertainty and explore noise, rotation and flare recovery on the original measurements. Start with `missing-light variability --help`.

## Inspect an event offline

Build a self-contained, read-only [event inspector](docs/inspection.md). Open the new file in a current browser to follow a selected observation between a plot, a labelled table and the measurement it supports.

```sh
uv run --offline --no-sync missing-light inspect examples/window.json --center 1 --duration-hours 1.2 --minimum 3 --simulated --output ../sample-event.html
```

## Investigate a light curve

Follow the [worked investigation](docs/investigations.md) to annotate a sample, change the mask and finish a measurement planned before the change. The [synthetic table](examples/window.json) gives 2,500 ppm loss on the first selection. Removing one central sample leaves too little evidence for the second. The case can replay both outcomes offline.

```sh
uv run --offline --no-sync missing-light case demo.sqlite --help
```

For a periodic signal, [trace an exposure across views](docs/linked.md) with `missing-light investigate`. Compare aligned events, inspect fitted residuals, bookmark a selection and try the two teaching profiles in one private HTML file. The example includes a missing event.

## Compare reference labels

Use the [reference evaluation walkthrough](docs/references.md) to import dated TOI rows, trace conflicting host claims, audit group separation and compare the same periodic alerts under two label rules. A [synthetic trial](examples/reference_trial.py) exercises the complete workflow offline. These tools evaluate prepared alerts. They do not train a classifier or perform a blind search.

## Development

Keep packaging metadata in `pyproject.toml` and commit changes to `uv.lock` alongside dependency changes. Use `uv lock` to update the lock deliberately. Run the following checks before opening a pull request.

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest -q
uv run --locked python scripts/verify_wheel.py
```

Tests use synthetic inputs and block Python socket access by default. The package check builds a wheel from the source distribution, verifies an incomplete installation fails as expected and tests both entry points with only locked runtime dependencies. It also creates, measures and replays a case across process restarts. It runs outside the checkout in a temporary environment. CI repeats these checks on Linux, macOS and Windows.

Automatic checks use Intel macOS runners. To repeat the suite with Apple silicon, open **Actions → Verify → Run workflow** and select the branch. Both paths run the same tests. Manual runs have a separate result and cannot replace a pull request check.

## Local data

Keep observations, workspace databases, credentials, trained models and generated results out of Git. Prefer a separate workspace for scientific work. Local `data/raw/`, `data/processed/`, `runs/`, `checkpoints/`, `artifacts/` and `exports/` are ignored. Inspect staged files before publishing.
