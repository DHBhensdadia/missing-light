# Train on a second computer

Use `missing-light training` to take one [classification experiment](classification.md) to a trusted CPU worker. The worker fits the model and predicts on blind measurements. You keep the test file, verify the model and predictions locally, then inspect the labelled results. No service, accelerator or network connection is needed after setup.

## Prepare at home

Use the same source revision and locked packages on both machines. From the checkout after [setup](../README.md), activate the environment. Create a private work directory **outside** the repository. This example creates a simulated population. Replace both inputs with your own preassigned samples when appropriate.

```sh
. .venv/bin/activate
python examples/signal_classes.py ../signals
mkdir ../experiment
missing-light training prepare ../signals/development.json ../signals/test.json --out ../experiment/request
```

Record the experiment ID. Keep an unchanged copy of the request and the exact test file at home. Copy **only the request directory** into a private local work directory on the second computer. Install the software separately from a trusted checkout. The names below assume this directory is called `experiment` beside that checkout.

- The development file includes training and calibration measurements, identifiers, labels, provenance, seed, deployment proportions, score floor and review budget. Use audited groups for stars, neighbours, aliases and synthetic relatives. Development and test identifiers, declared systems and exact feature vectors must be disjoint. Undeclared relationships can still leak.
- The blind file contains test measurements in original order, including nulls for missed detections. Test labels, source descriptions, groups and identifiers stay home. Measurements can still be identifying. Share only data permitted on the worker.
- The manifest binds the original file digests, normalized blind rows, ordered recipe, software and NumPy version. Even reformatting the original labelled file changes its identity. Preserve original bytes during transfer. Checksums detect damage and accidental substitutions. They cannot establish the honesty of a worker.

## Pilot and resume on Linux

With [uv](https://docs.astral.sh/uv/getting-started/installation/) available, run these commands from the matching checkout. The initial sync can use the internet. The subsequent commands use the local environment directly.

```sh
sh scripts/train-worker.sh setup ../experiment
sh scripts/train-worker.sh pilot ../experiment
sh scripts/train-worker.sh run ../experiment
sh scripts/train-worker.sh status ../experiment
sh scripts/train-worker.sh export ../experiment
```

The pilot saves three trees, starts a fresh process for a fourth and verifies progress. On a new simulated run expect 4 of 216 committed. Starting another pilot adds up to four more trees. To pause, use Ctrl+C. After restarting the terminal, check status and repeat run. A terminal disconnect can terminate a process. For unattended work use the machine's approved session manager or scheduler. Keep the worker database on persistent local disk with one writer. Transfer only the complete `return` directory after export.

Read each process peak alongside free disk. Linux can report host available memory and a tighter visible cgroup v2 limit and usage. Shared memory limits, filesystem quotas and load can change. Missing figures mean unavailable. The pilot projects additional serialized tree bytes from the mean observed size and remaining growth time from the fastest and slowest observed tree. These estimates exclude database overhead, synchronization, preprocessing, calibration, export and final scoring. Leave room for the return and evaluation. The pilot can be faster or slower than later methods.

### Other systems and run budgets

Use the CLI directly on any supported system. These commands illustrate alternative paths and options. Provide a fresh destination on export.

```sh
missing-light training run ../experiment/request --store ../experiment/worker.sqlite --steps 3 --seconds 60 --reserve-mib 128
missing-light training status ../experiment/request --store ../experiment/worker.sqlite --json
missing-light training run ../experiment/request --store ../experiment/worker.sqlite
missing-light training export ../experiment/request --store ../experiment/worker.sqlite --out ../experiment/return
```

The budgets apply to one invocation. Steps count new trees. Time and disk are checked before each new tree. An individual step, setup or replay can exceed these limits. Every command accepts `--json`. Exit 0 indicates success, 1 a planned budget pause, 2 a failure and 130 an interrupted run. Status reads the latest committed prefix. It cannot say whether a worker is still running.

## Verify at home

Place the copied return alongside the retained request. Use the original software and exact original test file.

```sh
missing-light training accept ../experiment/request ../experiment/return ../signals/test.json --out ../verified
```

Open `../verified/audit.html` offline. Review the score bands, switch methods, follow a signal to Location and examine the review budget. Check counts of missed, unavailable and abstained cases separately. The simulation contains 400 detections and 12 upstream misses. The 4,944 comparisons cover 412 rows across three questions and four methods. They are repeated decisions on the same sample.

Keep `evaluation.json`, `run.json` and `receipt.json` with the report. The receipt includes request, split, worker return digest, model identity, local runtime, output digests and maximum observed probability difference. Repeating acceptance verifies existing outputs and adds zero results. A conflicting destination is left intact. The fitted `model.json` works directly with `missing-light classify score`. A different model or test set needs its own experiment.

## Reproducibility and limits

For a [recovery copy](snapshots.md) of a worker, keep the original request and installation with the backup. Restore to a new database path and check status before resuming. Keep the database on the worker. Transfer only the approved return bundle.

- Each supported question has three learned methods with 24 depth-two trees each and a fixed rule comparator. Models with too few independent groups stay unavailable. The recipe fixes the final round in advance. There is no search for a best test score. Calibration uses only its assigned sample.
- One SQLite transaction appends each tree and advances its position and checksum together. A restarted worker reconstructs feature medians, seeded draws and logits from the stored prefix. Committed trees are replayed without refitting. A stale writer cannot advance an old prefix. Use the same machine, environment and inputs for resume. Keep a changed experiment or runtime in a fresh store.
- Only a complete prefix can produce a return. The destination reconstructs the model configuration and temperature scaling with the supplied trees, checks every method and row before loading local labels and requires identical decisions and at most 1e-10 absolute difference in raw, calibrated and final probabilities. Tiny differences that flip a decision fail verification. The check does not independently retrain each tree.
- The request uses the existing classifier input limits of 8 MiB per input and 12,000 rows per sample. Each transferred JSON file is also bounded at 8 MiB. The full labelled report can be larger. Large linked families may require a smaller cohort. No forecasts, memory readings or test scores establish production suitability.
- If a transfer fails, recopy the original or export to a fresh directory from the complete store. Never edit a checksum, import a partial folder, or transfer a live database. If a checkpoint is damaged, preserve it and start a new store from the frozen request. An interruption during publication can leave a hidden staging directory. Only the requested final directory is a published result.
