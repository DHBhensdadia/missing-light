# From a measured signal to a reproducible report

Start with [prepared visits](contacts.md) and a proposed clock. One case follows a single signal on one target. It keeps the prepared inputs, model fits and revision history together. The browser reads an offline copy of the result. A recipient can recompute the measurement with the command line.

**Keep the directory private.** It includes original table contents, identifiers, the investigator's name and notes. Use trusted inputs and a new, private working directory outside version control. Verify a transferred case before opening its HTML. Retain the manifest digest independently of the case and record the software revision with it.

## Try a simulated signal

Run these commands from a [configured checkout](../README.md). Choose a fresh location for the examples.

```sh
project="$PWD"
mkdir ../folio-study
cd ../folio-study
uv run --project "$project" --locked python "$project/examples/contact_trial.py" visits
uv run --project "$project" --locked python "$project/examples/folio_trial.py" visits lesson-input
uv run --project "$project" --locked missing-light folio build lesson-input/train.json recurring \
  --kind simulation --signal demo.1 --clock 2457001 2.004 2.633 --origin fixed \
  --host-fraction 0.8 0.01 --author Observer --reason "Reference fit"
uv run --project "$project" --locked missing-light folio verify recurring
```

Continue in this shell for the remaining examples. Every command under `folio` accepts `--json` for a machine-readable receipt. For a transfer, copy the whole case to the second machine and add `--expect SHA256` to `verify`, using the **sha256** from the build receipt. The **latest** value identifies the last revision record alone.

The clock arguments are the trial epoch in JD TDB, period in days and total duration in hours. Record whether that clock was fixed in advance, searched or of unknown origin. Supply `--kind observation` only for observations. The operator declares the origin and a marked synthetic table cannot be passed off as an observation. Supply a host fraction and its standard error only where the [flux conventions](contacts.md) permit it. The host scenario leaves the input measurement visible.

## Read and print the result

Open `recurring/v01/report.html` locally. Under **Measurement**, switch crossings, move the exposure slider and change **Compare fit**. Inspect the flux, prediction and residual together. **Clock & coverage** includes failed windows. **Methods & files** leads to the tables and fit. The example should yield five supported crossings and a pooled input loss near 14,611 ppm.

Select **Print three pages**. Use Chrome, portrait A4 at 100%, browser headers and footers off, background graphics on. Check the preview and save the PDF **outside** the case. The first supported crossing in cycle order always prints. If none qualifies, the report uses the first prediction and withholds unsupported estimates. Changing the selected crossing or comparison on screen leaves the printed selection fixed.

1. Match the plotted cycle and contact duration to the same cycle in `events.xml`. The series depth combines the supported input depths using inverse variance and enlarges errors for excess scatter. The reported S/N depends on the supplied clock, noise model and selected windows.
2. Check dispositions for the whole series and the first four predicted crossings. The local comparison lists up to three low χ² fits on the same samples. A more flexible model can win by construction. Two times can define a period with no remaining residual degrees of freedom.
3. Read the assumptions and omitted tests. The fit digest in each footer links back to `fit.json`. A high conditional S/N alone cannot identify the host or establish a planet probability.

## Preserve a revision

Compare an intact single dip with the same dip after removing much of the preceding baseline. The example generator supplied the mask in the second specification.

```sh
uv run --project "$project" --locked missing-light folio build visits/triangle.json initial \
  --kind simulation --signal demo.2 --clock 2457001 2.004 3 --origin fixed \
  --author Observer --reason "Single event with both flanks"
uv run --project "$project" --locked missing-light folio build lesson-input/triangle.json sparse \
  --kind simulation --signal demo.2 --clock 2457001 2.004 3 --origin fixed \
  --author Observer --reason "Exclude the early baseline" --parent initial
uv run --project "$project" --locked missing-light folio verify sparse
```

Compare the reports under `sparse/v01` and `sparse/v02`. Each build requires a new destination. A revision preserves the target, signal ID and origin, verifies and copies all earlier versions, then adds the new measurement. Keep the original directory intact. Added files, missing files and symbolic links invalidate the case.

In `folio/1`, each version contains byte copies of its prepared tables and a `spec.json` with relative input names. The root `manifest.json` records the original specification digest, request, software versions, file digests and parent record digest. The fit records the normalized data, exclusions, exposure averages, contacts, covariance, alternative models and clock. Replay begins at the prepared tables. Keep original archive products separately.

Use the same software build and dependencies for replay. Verification reruns each fit, checks exact text and integers, allows floating-point differences within absolute or relative tolerance 1e-10 and regenerates the derived files from the recorded fit for byte comparison. A changed renderer can fail that final check. A checksum cannot authenticate the author. Limits include 12 revisions, 16 visits per revision, 8 MiB per input and 64 MiB per output file.

## Exchange tables

Read the VOTable 1.4 TABLEDATA files with an astronomy table reader. Try this in the study directory with Astropy installed.

```python
from astropy.io.votable import parse_single_table

table = parse_single_table("recurring/v01/events.xml", verify="exception")
print([(field.name, field.unit) for field in table.fields])
print(table.array[["cycle", "status", "depth_ppm", "duration"]])
```

- `exposures.xml` preserves every input row, native cadence, quality bits, explicit mask and retained status. Join by source digest and row. Keep integer IDs as integers. Read native flux with its row's `flux_unit`. For exact times add `ref_jd_tdb` and `offset_text` using decimal arithmetic. The numeric offset is in days. Verify barycentric corrections at the data source.
- `events.xml` includes gaps. Empty estimates are missing. Durations are hours, timing errors are days, and a unit scale of `10**-6` denotes parts per million. Join on signal, target and cycle within a revision.
- Export a separate [survey release](survey-review.md) to cross-match by the investigator's stable signal ID. Check the target and release digest before combining releases. The table contains private catalogue keys and measurements. It omits individual review notes and truth labels.

```sh
uv run --project "$project" --locked python "$project/examples/release_trial.py" field
uv run --project "$project" --locked missing-light folio survey field/current.json field.xml
```

## Teach the decision to defer

Use one new lesson directory per participant. The instructor keeps the cases, the [reference snapshot](references.md), its complete table directory and `course/instructor.db` private. Teaching requires a known, quarantined observation matching the target and prepared bytes in **every** case revision. Use one to sixteen distinct targets. Retain the audited snapshot and connected groups when constructing evaluations. The check can only recognize identities and relationships recorded in the supplied collection.

```sh
uv run --project "$project" --locked missing-light folio teach lesson-input/reference.json lesson-input/tables course recurring sparse
```

1. Give the participant only `course/window.html`. Each shuffled case starts with exposures around its first predicted crossing. Choose an action and a reason, then add a short observation. Keep the tab open until the answers have downloaded. Save the returned JSON as `first.json`.
2. Run the first command below. Give the participant only `times.html` and save the second return as `second.json`.
3. Run the second command to reveal identities, expected decisions and a reason for each outcome. Keep feedback within the authorized group.

```sh
uv run --project "$project" --locked missing-light folio advance course first.json times.html
uv run --project "$project" --locked missing-light folio advance course second.json feedback.html
```

Each round seals the answers before releasing further evidence. To recover a lost page, repeat the identical submission with a fresh output path. The instructor controls access. A familiar observation may still be recognizable from its shape.

The first exercise requires five complete exposures on each flank and three inside the trial interval. Check flanks first. The second requires at least three measured centres, χ² no larger than four times the residual degrees of freedom and no absolute standardized residual above four. These are teaching rules for the given cycle assignments. One point requires both the appropriate decision and its justification, including justified deferrals. Discuss the notes separately. Keep practice scores out of scientific validation.
