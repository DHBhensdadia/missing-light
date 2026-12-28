# Checking a local release

Use a trusted Git checkout containing this guide and a private local installation made with [the deployment tool](../../docs/deployment.md). The published Python archives omit these repository checks. From the checkout root, use a supported CPython (3.12–3.14) and the paths to the five release files and the installation registry directory.

```sh
python3 -I -B .github/maintenance/check_release.py ../transfer ../local-install \
  --commit "$commit" --expect "$receipt"
```

Use `--require-fallback` on an upgraded installation that should retain a previous build. Add `--json` for a short machine-readable result. Set `commit` and `receipt` first, using the full source revision and SHA-256 of `acceptance.json` in the independently trusted [v0.2.0 release record](https://github.com/DHBhensdadia/missing-light/releases/tag/v0.2.0). Both identifiers are required. The installed build is checked against them, even when transfer checksums agree with one another.

Check the trusted tag and separately retained acceptance record before running any software. Git must preserve LF line endings in `uv.lock` and `examples/window.json`. If an older checkout converted them, use a fresh trusted checkout with the current attributes and keep the original for comparison. Keep the checkout, matching lockfile, installation and interpreter intact. The check executes local code. It cannot establish trust in a compromised machine. For a separately accepted build of this same version only, supply both `--commit` and `--expect` from that acceptance. Do not copy values from a failing bundle to make the check pass.

## What a pass means

The command checks the release files, selected version, installation health, atlas bytes and selection history. It runs diagnostics on the previous build when present. A first installation can pass with `fallback` set to `unavailable`. This means there is no immediate rollback target.

In a fresh temporary directory it runs a pinned example with three samples in each band. The expected loss is 2,500 ppm within 0.000001 ppm. Excluding sample 105 leaves two central samples. With a minimum of three the result must withhold the loss. The check verifies a snapshot, restores to a separate file, replays the measurement and checks that the original seven entries, backup and installed selection remain unchanged.

There is no network request, automatic repair, version switch or access to your observations. Allow temporary space and up to 90 seconds per child command. Exit 0 means the checks passed, 1 identifies a failed stage and 2 indicates invalid arguments. Record the date, OS, release, generation, result and fallback status privately. Do not share raw command output or file paths.

## Respond to a failure

Pause new work on the affected installation and preserve the original evidence. For a suspected vulnerability use [private reporting](../SECURITY.md). For other problems follow [support](../SUPPORT.md).

| Stage | First action |
|---|---|
| release | Compare all five files with independently retained hashes and the release tag. Put a fresh download in a different directory. Never bypass verification. |
| installation, atlas, selection | Inspect deployment status and history. Confirm the interpreter, version, receipt, current generation and whether another operator switched builds. Recheck once stable. Preserve the old installation if restaging in a fresh private root. |
| fallback | Check the earlier runtime and its pinned doctor. Do not switch to a damaged or unverified build. |
| measurement, mask, replay | Quarantine affected results. Reproduce with the example on a known good installation. Compare sample identities, units, revisions, masks, seeds and dependency versions. Determine which results need a rerun. |
| snapshot | Check temporary storage and permissions. Verify the independently saved hash of each [backup](../../docs/snapshots.md). Restore only to a new path. Compare history before resuming. |

If a regression requires [rollback](../../docs/deployment.md), confirm the predecessor can read a disposable copy and the generation is current. Preserve verified backups first. Switch only with the operator's agreement. Check the new selection and run that version's own controls. A switch affects future commands. Finish existing workers with their original receipt. Resume studies only after checking their own data and history. A successful synthetic replay alone cannot establish recoverability of a real study.

## Maintenance schedule

These are manual recommendations. No background service or reporting is installed.

- **After installation, an interpreter change, a restore or suspected drift**, run the check. Open the installed atlas offline. Try the example, inspect 105, open Reports and resume. Confirm selection, keyboard focus and the display preferences. Verify each real backup separately.
- **Weekly while maintained**, review issues and private reports separately, failed builds, release availability and upstream advisories. Record the observed window, severity, affected versions and owner of each follow-up. Prioritize possible data loss, exposure and silent scientific changes. Counts of downloads and a quiet issue tracker cannot demonstrate successful use.
- **Monthly and before an update**, verify a fresh transfer and clean install. Run the [candidate protocol](../../docs/candidate.md) including the locked dependency audit on an authorized network. Review changes to the interpreter, build tools, pinned CI actions, licenses and lockfile. A clean audit covers only known entries. Rehearse backup, restore and rollback offline.
- **When retiring a version**, publish the maintenance boundary, replacement, migration and recovery instructions. Retain tags, artifacts, receipts and the original environment until dependent jobs and restored studies are accounted for. Obtain approval before deleting any local installation or data.

## Evaluate the next change

1. Reproduce the problem with a small synthetic case. For scientific changes, predefine reference values, tolerances, independent controls and failure criteria. Keep original and revised results side by side. Revisit calibration before expanding any claim.
2. Run the full suite and [scientific checks](../../docs/scientific-checks.md). The fixed-threshold correlated-noise controls alerted on 20 and 19 of 24 originals. Treat those as evidence of limitations. Investigate every changed result, including apparent improvements. Never accept a lower alert rate without checking recovery, missed coverage and interval calibration on independent data.
3. Review the diff on a topic branch. Require all platform checks, installed-wheel tests, accepted archives, tool coverage and the staged synthetic check. Repeat on merged main. Compare the public artifacts and receipts separately. A new commit gets its own receipt even when package bytes agree.
4. For an approved release, choose a new version, refresh the documented pins and fixtures against independently accepted evidence, rehearse upgrade and rollback, and publish limitations and recovery instructions. Preserve existing tags and downloads. Check every published asset as a recipient and verify the selected runtime again. Document deviations and leave deployment to the operator.
