# Missing Light 0.2.0

Investigate a dip in stellar brightness, test competing explanations and keep the original exposures available for review. Two ways to begin are included.

- **Try the example offline.** Open the verified `atlas.html` locally with JavaScript enabled. Select **Try Series A**. Inspect cadence 105 and the loss of 2,500 ppm. Move to 107 and 108 to distinguish a flagged reading from an absent measurement. Open **Full inspection** for the exact samples. The [atlas](atlas.md) includes 179 methods and 30 report readers.
- **Work with your observations.** Install the verified package and open the [local workspace](workspace.md). Try a simulated night before importing your data. Keep the terminal, private address, reports and working directory on your own computer.

## Scope of this release

- Import TESS light curves and personal observations. Inspect quality flags, coverage gaps and possible source confusion before interpreting a signal.
- Record a reproducible investigation, compare search and fit results, and test recovery on controlled signals. Move a [search](jobs.md) or [training run](training.md) to another machine using matching builds.
- Review alternatives, retain decisions and export selected evidence. Keep private inputs, working databases and reports in a [separate local workspace](privacy.md).
- New since 0.1.0 are the local workspace, study library, linked exposure view and portable bookmarks. Detector-only pixel studies retain detector coordinates without assigning a sky position. The command line remains available. Third-party versions in the lock are unchanged.

This is exploratory scientific software. Correlated noise can produce frequent alerts. Search amplitudes and single-event intervals can misrepresent uncertainty. Retrospective ranking does not establish how an instrument will perform on new targets. Check [known limitations](candidate.md#what-the-checks-establish) and the [controlled experiment](scientific-checks.md) before using these measurements. Independent evidence is needed to identify the host or confirm a planet. Do not use these results for automatic target rejection or telescope allocation. Interfaces may change before 1.0.

## Install the verified build

Use a trusted account on a local filesystem. Keep these five files together in a dedicated directory called `transfer`. Leave the directory contents unchanged.

| File | Purpose |
|---|---|
| `missing_light-0.2.0-py3-none-any.whl` | Installable Python package with local report resources |
| `missing_light-0.2.0.tar.gz` | Packaged source, lockfile, examples, documentation and checks |
| `atlas.html` | Offline atlas created by the accepted wheel |
| `acceptance.json` | Revision, build environment, dependency versions, control results, tested tools and file digests |
| `SHA256SUMS` | SHA-256 list for the four files above |

Use the exact Python archives. A Git snapshot has different contents. The receipt also records the hash of a private test report. That report stays with the builder.

Obtain the full 40-character commit and 64-character receipt SHA-256 from a trusted release record, independently of the downloaded files. Compare the revision with the commit behind `v0.2.0`. A checksum file alone cannot authenticate its publisher. Use a trusted checkout of that revision to run the checks below. If you only have the repository, [install from source](../README.md#check-your-installation) or build your own bundle below.

The examples use a POSIX shell, [uv](https://docs.astral.sh/uv/getting-started/installation/) on PATH and CPython 3.12–3.14. Run them from the verified checkout in a private parent directory. Keep that checkout and the base Python installation available. Substitute the independently recorded values.

```sh
commit='FULL_RELEASE_COMMIT'
receipt='SHA256_OF_ACCEPTANCE_JSON'
python3 -I scripts/release.py verify ../transfer --commit "$commit" --expect "$receipt"
```

Stop if verification fails. Check the names, build identity and origin. Save other files elsewhere and recover the entire matching set together.

**First installation.** Use an unused path for the installation. Initial dependency setup may require network access. Omit `--online` for offline staging with a populated cache. Run each command only after the previous one succeeds.

```sh
root=../my-install
python3 -I scripts/deploy.py "$root" stage ../transfer --expect "$receipt" --online
python3 -I scripts/deploy.py "$root" activate "$receipt" --generation 0
python3 -I scripts/deploy.py "$root" status
python3 -I scripts/deploy.py "$root" run -- doctor
```

Expect a healthy selection, version 0.2.0, generation 1 and passing NumPy, Astropy and SQLite checks. Open the atlas at the path printed by status. To follow a terminal example, replace the initial `missing-light` with `python3 -I scripts/deploy.py "$root" run --`. Use paths outside the checkout and installation for studies. The file-only atlas needs no server.

**Start a private session.** From the same directory with the same `root`, choose a new private folder under an existing parent. This example assumes a trusted home directory.

```sh
python3 -I scripts/deploy.py "$root" run -- desk "$HOME/missing-light-workspace"
```

Select **Open workspace** in the browser and follow the [first observation](workspace.md#follow-a-single-measurement). Save your work before stopping the terminal with Ctrl+C. Restart with the same directory to reopen saved work. Never share the private link or expose the local port.

**Upgrading or recovering.** Preserve the previous build, requests and any unsaved work. Finish existing jobs with the exact software that created them, including candidate versions. Create [verified backups](snapshots.md) and test restoration before switching. Follow the [upgrade and rollback procedure](deployment.md) with the actual generation from status. Rollback needs a previously selected healthy version. It changes future commands only. Verify newer work on separate copies before using it with older software.

## Prepare a transfer from a clean checkout

Run [the complete acceptance check](candidate.md#test-the-committed-build) at the intended final commit, using a new private directory named `../candidate-check`. Record the resulting receipt digest separately. For example, use `shasum -a 256 ../candidate-check/acceptance.json` on macOS or `sha256sum` on Linux. Set `receipt` to that digest. A fresh local build has its own receipt because the report includes run-specific details.

```sh
commit=$(git rev-parse HEAD)
python3 -I scripts/release.py prepare ../candidate-check ../transfer --commit "$commit" --expect "$receipt"
python3 -I scripts/release.py verify ../transfer --commit "$commit" --expect "$receipt"
```

The preparation step checks the clean Git revision, acceptance inventory, lock and original report hash. It copies only the selected files into a new directory and checks them again. Review the contents and provenance before sharing. Never upload the entire acceptance directory. The transfer excludes Python, dependencies, private test reports and observations. It requires no package registry upload.
