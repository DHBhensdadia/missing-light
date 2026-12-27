# Pause and resume a survey

Use `missing-light jobs` for a batch of [seasonal comparisons](survey.md#compare-seasons). It runs one target at a time. Each committed result contains the full grid, input provenance, support counts, fitted values, trial ranking and execution metadata. You can close the program, change the next run's budget, or return the results from a disconnected computer.

## Try two simulated targets

After [setup](../README.md), activate the environment in the checkout. Use fresh paths outside the checkout for the private inputs and results. These examples use a POSIX shell.

```sh
. .venv/bin/activate
python examples/survey_trial.py ../trial
missing-light jobs prepare ../trial/jobs.json --out ../request
missing-light jobs estimate ../request
missing-light jobs run ../request --store ../worker.sqlite --targets 1
```

The example schedules 25,920 sample evaluations. The last command intentionally pauses with exit code 1. One of two targets should be verified. Close the terminal if you like. From the checkout, reopen the same environment and continue.

```sh
. .venv/bin/activate
missing-light jobs status ../request --store ../worker.sqlite
missing-light jobs run ../request --store ../worker.sqlite
missing-light jobs status ../request --store ../worker.sqlite --target 'Simulated dip'
missing-light jobs export ../request --store ../worker.sqlite --out ../return
missing-light jobs accept ../request --bundle ../return --store ../home.sqlite
missing-light jobs status ../request --store ../home.sqlite --target 'Simulated flat star' --json
```

The one-day clock should lead for the dip. The constant control finishes with `no_improvement`. Repeat `accept` to check that zero new results appear. Every action accepts `--json`. Human summaries show up to ten targets, with failures and pending work first on a status report. Use `status --target` with the exact name to inspect one target. Its verified count refers to that selection. JSON includes the complete record.

## Prepare a request

Use a trusted local specification. Table paths resolve relative to that file. For example, here is a single simulated comparison with one extra exclusion.

```json
{
  "targets": [
    {
      "tables": ["early-dip.json", "late-dip.json"],
      "exclude": [["TESS sector 1", 100]],
      "grid": {
        "reference": "2457000",
        "epochs": ["0.5"],
        "periods": ["0.997", "1", "1.003"],
        "duration_hours": "1.44",
        "minimum": 3
      }
    }
  ]
}
```

Supply each target once, using consistently resolved target names. Each entry needs 2–32 [prepared tables](investigations.md) spanning at least two distinct seasons. Keep the same target, units and flux column within a task. Specify reference JD, TDB epoch offsets in days, periods in days and duration in hours as plain decimal strings. Minimum support is an integer per band and season. The ordered grid pairs every epoch with every period. Preserve the grid when comparing runs.

Use an empty array for no extra exclusions. Each pair specifies an exact observation name and integer cadence. The join checks duplicates and conflicts before applying exclusions. Flags, missing values and explicitly excluded samples cannot contribute. A scientifically unsupported trial has no score. The seasonal comparison ranks supplied hypotheses. It cannot assess global detection significance.

A new request contains a checksummed manifest and exact copies of prepared input files under their SHA-256 names. Keep it intact. Later edits to source tables have no effect until you prepare a new directory. Keep the old request to review older work. Reuse the same store across requests. An unchanged target can reuse its result even if another target or the request order changes. Changes to table bytes, masks, settings or the scientific implementation change the task key. Checks include the distribution version and the normalized source for the input parser, seasonal solver and planner. Use a matching build on both machines.

## Choose a budget

Run `estimate` on the intended computer. This parses every target, reconciles its seasons and times the first clock. Compute time is estimated as preparation time plus trial count times that sample. The first clock can have atypical support. Load, cache warmth and hardware affect timing. Estimates describe the whole request, including previous work. Check `status` for remaining evaluations.

- Evaluations count usable cadences times supplied clocks, summed per target. This workflow uses prepared photometry and requires zero pixel downloads.
- Request bytes include the manifest and deduplicated files. Projected result bytes extrapolate the first serialized trial. Allow extra space for SQLite pages, rollback journals, receipts and transfer copies. Actual result bytes and compute times appear per target after a run. The run's elapsed time includes verification and writes.
- Each `run` can set `--targets 20`, `--evaluations 5000000`, `--seconds 3600` and `--reserve-mib 1024` together or separately. The worker admits whole targets in order. New attempts, including failed ones, consume budget. It stops before exceeding the target or evaluation cap. Raise a cap if the next target alone exceeds it.
- Time and available disk space are checked before starting each new target. A long target or final verification can overrun the time allowance. The default disk check asks for 64 MiB plus 16 MiB headroom on the store volume. Free space can change. Budget separately for preparing requests and exporting or accepting returns. There is no OS memory or wall-clock enforcement.
- Maximums are 20,000 targets per job, 8 MiB per JSON file or result, 40,000 rows per input table, 200,000 unique exposures per target, 256 clocks and five million usable sample evaluations per target. Split large requests before transfer. The manifest size can be limiting first.

## Carry work to a Linux computer

1. Confirm permission to use the machine and transfer the data. Record the checkout revision with `git rev-parse HEAD`. On the worker use the same revision and [locked setup](../README.md). Set up Python and dependencies before disconnecting. From the checkout run `uv run --offline --no-sync missing-light doctor`. Record available memory and local free space with `free -h` and `df -h .` if available. Rehearse the small example first.
2. Copy the complete request folder. Keep the original at home. Check that the request identifier printed by `estimate` matches the one printed by `prepare`. Run and resume against a private **local** SQLite file. Avoid network shares or synchronized database folders. Keep the database and any journal files together. The worker needs no access to the original paths or home database.
3. Export all targets into a new folder and copy that folder back once the command succeeds. The receipt is written last. Accept against the original request on the home computer. This checks the request identity, file set in the receipt, digests, provenance, grid, counts and ranking before committing the batch. A repeated identical result preserves its original timing. A late return belongs to its own request. Missing files, conflicting fits or mismatched requests abort the entire import.
4. Keep the worker copy until the home report verifies. Checksums detect accidental damage. They cannot authenticate a sender or establish the scientific truth of a result. Use trusted workers, private storage and trusted transfer channels. No database or executable is exchanged.

## Recover from an interruption

After Ctrl+C or an unexpected stop, run `status`, then repeat `run` with the same request and store. A process interrupted before commit may redo the active target. The unique task key prevents double counting. Separate workers may duplicate effort. Use one worker per store. Numeric differences across systems can cause a conflict. Inspect separate stores and reconcile the build and inputs before combining results.

A missing or altered table needs the exact original bytes restored. Retry to clear a recorded processing failure. For a damaged store, preserve the files for diagnosis and restore a verified backup or use a fresh store. For [verified backups](snapshots.md) keep the request alongside the separately protected store. The CLI stages preparations and exports. If interrupted, inspect the destination and receipt before retrying. Ignore private staging remnants.

Exit 0 means the command succeeded. A status query can succeed while targets are pending. Exit 1 indicates a budget pause or failed target, 2 a request, storage or usage error and 130 a handled keyboard interruption. A verified `unsupported` or `no_improvement` is a completed computation. Neither establishes the absence of a planet.
