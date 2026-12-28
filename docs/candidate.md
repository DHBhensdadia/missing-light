# Verify a Missing Light build

**[0.2.0](release.md)** supports local investigation and controlled experiments. Keep it alongside the software that created your existing work. The locked third-party versions match 0.1.0. The workspace creates its own local records. Keep them together when [rehearsing an upgrade](deployment.md).

## Before switching versions

1. Finish search and training jobs with their original build. Keep that environment, request and return files together. The version contributes to both worker identities. A request made with 0.1.0 or a prerelease requires its original build or a newly prepared experiment. Never edit a fingerprint to reuse a checkpoint.
2. Back up a [private study](privacy.md), including external observations, plans, receipts and any unsaved drafts. Use [verified copies](snapshots.md) for individual databases. Try the candidate on a separate copy. Check its history and repeat a known measurement. Inspect environment differences even if the measurement agrees.
3. Regenerate the [atlas](atlas.md) for the current version. Keep old HTML and original manifests for exact comparisons. Use the old build for an older layout or workflow when required.

## Test the committed build

Use a clean, trusted Git checkout with Git, uv and CPython 3.12–3.14. The example uses a POSIX shell. Choose a new directory in a private parent outside the repository. Allow space for temporary environments and test output. The command runs code from this commit. Initial setup may need package downloads.

```sh
uv sync --locked
uv run --locked python scripts/accept_candidate.py ../candidate-check
```

With an already populated cache, set `UV_OFFLINE=1` before running the check. This prevents uv downloads. The application tests use synthetic and bundled inputs. Run `uv audit --locked` separately with network access to review current advisories for the locked packages.

The check exports HEAD and builds a source archive and a wheel from it. It compares the archive with the committed source, checks the wheel inventory, metadata and each RECORD entry, and exercises the installed command in a fresh runtime. A second environment adds locked test dependencies. The runner moves the extracted package source aside, checks the installed import location and runs the full test suite using the wheel. Skips, test failures, missing evidence, mismatched versions or incomplete archives stop the check. Correct the problem and use a fresh output path.

On success, inspect these files.

| File | What to check |
|---|---|
| `acceptance.json` | Commit and Git tree, Python, uv and backend requirement, lock digest, dependency versions, artifact SHA-256 values, control results and the tests and interpretation limits for each tool. |
| `*.tar.gz` | Source, lockfile, documentation, examples, test suite and support scripts. The Git history and CI configuration stay in the repository. |
| `*.whl` | Installable runtime with offline report resources. The wheel alone does not include the example library or dependency wheels. |
| `atlas.html` | Open locally. Search for a missed signal, follow a lost trial to a coverage gap and return. Verify that the selected tool and focus survive. |
| `tests.xml` | The individual installed tests, including parameterized runs. Keep this local because test reports can identify the machine. |

Keep the receipt separately with the trusted revision and compare the exact file digests before moving a candidate. Checksums detect changes against that receipt. They cannot establish publisher identity. Test timings, host details and build tools can vary between runs.

### Repeat the installation from the two archives

Compare the file hashes first. Unpack the trusted source archive in a fresh private directory and enter its top-level folder. In this example the matching wheel is one directory above. Run from the extracted directory.

```sh
uv sync --locked --no-dev --no-install-project
uv pip install --python .venv/bin/python --no-deps --no-index ../missing_light-0.2.0-py3-none-any.whl
uv pip check --python .venv/bin/python
.venv/bin/missing-light doctor
.venv/bin/missing-light atlas ../my-atlas.html
```

On Windows the executables are under `.venv\Scripts`. Use the environment's installed command directly. An ordinary project sync can replace the wheel with an editable installation. For the runtime walkthrough, run `python scripts/verify_wheel.py --wheel ../missing_light-0.2.0-py3-none-any.whl` with a supported interpreter and uv available.

## What the checks establish

The independent measurement control supplies two reference levels, 198 and 202, so the reference is 200. The three central levels 197, 200 and 202 should give 15,000, 0 and −10,000 ppm respectively. Each window contains three valid samples per band. The check also verifies inclusive time boundaries, an adjacent out-of-window point, a flag and a missing flux. Requiring four valid points per band must withhold the measurement. The original input is removed after the revision is saved.

The [evidence map](../scripts/acceptance.json) assigns the 179 tools to 76 standard, 87 conditional and 16 experimental capabilities. Look up the ID in the receipt for the command, interpretation boundary and named tests that ran. Several tools can rely on the same test. These are software checks. A scientific claim needs separate evidence about the observing population, noise and selection.

| Decision | Evidence still needed |
|---|---|
| Treat a search peak as calibrated significance or its amplitude as physical depth | Independent noise families and selection-aware interval calibration. The [controlled search](scientific-checks.md) shows frequent alerts under correlated noise and poor coverage of peak depth. |
| Infer precise parameters from a single event | Independent coverage under distribution changes and missing data. In a development challenge only 92 of 112 joint intervals covered at a nominal 90% target. Keep [event estimates](events.md) exploratory. |
| Use scores to discard candidates or allocate real telescope time | Prospective labels, independent follow-up and measured sensitivity for the relevant instrument. [Replays](replay.md) and [forecast comparisons](follow.md) depend on the available outcomes and assumed sensitivity. |
| Confirm a planet or identify the host | Rule out alternative sources and physical explanations with independent evidence. A [plausible omitted source](challenge.md) can prevent attribution. |

Use a trusted local filesystem. There is no automatic migration, shared service or protection against a failed disk. A clean installation and automated browser checks cannot establish expert usability, physical lab capacity or scientific readiness for autonomous decisions.
