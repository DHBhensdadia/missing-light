# Revisit a measurement

A case keeps one question, the prepared observations, selections, measurements and judgements together. Each entry gets a number in that case. Use the case ID from `show 1` with the entry number when citing evidence elsewhere. A **run** always means the plan entry, even after it finishes.

## A disputed sample

From a synced checkout, run these commands in a shell. Prefix each command with `uv run --offline --no-sync` if the environment is inactive. Use a fresh filename for this exercise. The IDs below assume no other writes. The [synthetic table](../examples/window.json) includes a flagged point and a missing flux. It has just three usable points per band, so the example lowers the usual minimum of ten.

```sh
missing-light case demo.sqlite init --question "Does the dip survive a stricter mask?" --by observer
missing-light case demo.sqlite revise --input examples/window.json --reason "Original table" --by observer
missing-light case demo.sqlite plan --revision 2 --center 1 --duration-hours 1.2 --minimum 3 --seed 17 --by observer
missing-light case demo.sqlite note --revision 2 --run 3 --cadence 105 --text "Check the central sample" --by observer
missing-light case demo.sqlite revise --base 2 --exclude "105=Suspect sample" --reason "Sensitivity check" --by observer
missing-light case demo.sqlite execute 3 --by worker
missing-light case demo.sqlite plan --revision 5 --center 1 --duration-hours 1.2 --minimum 3 --seed 17 --by observer
missing-light case demo.sqlite execute 7 --by worker
missing-light case demo.sqlite review 3 --field label --value provisional --reason "Only three central points" --by observer
missing-light case demo.sqlite review 3 --field label --value uncertain --reason "Insufficient support under the stricter mask" --supersedes 9 --by observer
missing-light case demo.sqlite replay 3 --by worker
missing-light case demo.sqlite compare 2 5
missing-light case demo.sqlite history
missing-light case demo.sqlite show 2 --cadence 105
missing-light case demo.sqlite show 11 --json
missing-light case demo.sqlite check
```

| Look at | What to expect |
|---|---|
| Run 3, result 6 | It finishes after the new revision. It still uses revision 2, with counts 3/3/3 and 2,500 ppm loss. Counts are ordered before, center, after. |
| Run 7, result 8 | Counts 3/2/3. The revised window has insufficient support. A blank loss here cannot rule out a dip. |
| Reviews 9 and 10 | The second label points to the first. Each retains its author and reason. Neither changes the measured loss. |
| Replay 11 | A fresh computation matches result 6. Inspect `data.comparison.fields` for measured differences and limits. |
| Sample 105 | Revision 2 has note 4 at offset `1.000000000000000001`. Revision 5 records the exclusion. The extra digits exercise storage precision and imply no instrument accuracy. |

`history` lists entries in commit order. `show ID` gives full details. `compare A B` places the plans, outcomes and latest judgements beside changes in evidence. Check for different parameters before attributing an effect to a mask. Add `--json` to any action for complete structured output. Exit 0 means the operation succeeded, including a faithfully reproduced unsupported window. A recorded replay mismatch exits 1. Invalid requests or inaccessible files exit 2. Use `missing-light case demo.sqlite plan --help` for options.

## Follow a different explanation

Supply a parent revision with `--base` after the first selection. Branch from any older selection. Repeat `--exclude "CADENCE=reason"` or `--restore CADENCE` as needed. Restoring removes only the manual exclusion. Quality and missing data still apply. A new input fingerprint starts with empty exclusions and hypotheses. Even a whitespace change in a table changes its fingerprint. A note stays on its original revision and can target a sample, a run, or both on that revision.

Use `revise --signals FILE` with a JSON list to replace the proposed grouping. For example, the following list describes a hypothetical pair of signals in a longer series.

```json
[
  {"name":"A","period_days":"4","host":"target","events":[1200,5200]},
  {"name":"B","period_days":"4","host":null,"events":[3200,7200]}
]
```

Each event uses a representative cadence from that table, at most once per revision. To propose a single signal of period two days for all four events, branch from the same parent and supply one group. An empty list clears assignments. Names are unique within the revision. The supplied periods and hosts are hypotheses. They do not change a window automatically. Reviews on a completed run cover `host`, `label` or `fit` interpretation. To change one, supply the latest review ID for that run and field with `--supersedes`.

## Prepare a table

Use the exact fields of [window.json](../examples/window.json). Supply one UTF-8 JSON object per product, up to 8 MiB and 40,000 samples. Fields are required. Duplicate keys, invented defaults, nonfinite values and unknown fields are rejected.

| Field | Meaning |
|---|---|
| `target`, `observation`, `product`, `release`, `release_notes` | Printable identifiers and release information or a reference to the notes. Use a distinct product for each reduction. |
| `source_sha256` | Lowercase SHA-256 of the original file, or null for generated data. This is a supplied assertion. The case independently hashes and embeds the prepared table. |
| `time_scale`, `reference_jd` | Use TDB and the reference Julian date as decimal text. All times and centers are **offset days** on this same clock. The package performs no time conversion or barycentric correction. |
| `flux_column`, `flux_unit` | A single linear brightness series and its unit. Use a positive baseline. Magnitudes and zero-centered residuals are unsuitable. |
| `samples` | Array in fixed input order. Each row has unique nonnegative integer `row` and `cadence`, decimal text `time` or null, finite numeric `flux` or null, and nonnegative integer `quality`. Preserve original row numbering. |

Use ordinary decimal text with at most nine integer and eighteen fractional digits, without exponents. Fluxes use binary64. Integers are bounded by 2⁶³ − 1. Prepare and validate mission files separately. Keep the original files and preparation procedure for independent work.

## What a replay establishes

For supplied duration D in hours, version `window-loss/v1` compares decimal offsets relative to the specified center. Boundaries are inclusive. The three bands are [−2D, −D], [−0.30D, 0.30D] and [D, 2D]. Require quality zero, time and flux present, and no manual exclusion. The output records the exact cadence lists. Exclusion counts cover the full product and may overlap. The default minimum is ten per band.

Average the two side medians to obtain B. For central median C, loss in parts per million is `1,000,000 × (1 − C/B)`. Brightening gives a negative loss. Missing support and nonpositive B have separate outcomes with no loss value. No search, host inference or physical fit is performed.

Within each band, resample with replacement at the same size in table order using NumPy PCG64 and the specified seed. Report the sample standard deviation across draws (128 by default, 2–512 allowed). A nonpositive resampled baseline makes the spread unavailable. This spread tests repeatability. Correlated noise, gaps and detrending can invalidate independent-sample uncertainty estimates. Do not interpret this number as detection significance.

`execute` returns the existing original on a repeated request. `replay` recomputes from the embedded table and original selection with the installed method. It compares status, support and membership exactly. For each numerical measurement require

```text
abs(replay − original) <= atol_ppm + rtol × abs(original)
```

Defaults are 0.000001 ppm absolute and 10⁻¹² relative. Set `--atol-ppm` and `--rtol` at planning time. These limits concern numerical repeatability only. Method, parser fingerprints and runtime details help investigate differences. A matching result can still have environment changes. Case files contain data only. Retain the software revision and lockfile to reconstruct an older environment.

## Storage and recovery

Use a trusted local SQLite file on a local filesystem. Keep personal data outside Git. Allow all operations to finish before moving or copying the case. Run `check` before and after copying. Comparing its JSON head and case ID helps confirm the same history. The command checks SQLite consistency, the ordered history and all referenced input hashes. Checksums can reveal accidental corruption. They cannot authenticate authors or protect against deliberate rewriting. The file is unencrypted.

After an interruption inspect `history`. If a plan has no result, execute its ID again. A late result always follows its plan. Concurrent workers returning identical results record just one. Investigate conflicting returns with `replay`. Keep backups. Avoid concurrent edits on separate copies and network drives. Case schema 1 is local and developmental. Keep a compatible installation to read it. History verification reads the journal on each operation, so prefer bounded investigations over survey-sized collections.
