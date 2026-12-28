# Rehearse a local upgrade and rollback

Use this procedure for a single investigator on a trusted local filesystem. It switches the program used for **new commands**. A switch leaves running jobs, databases, exports and open browser tabs alone. Keep study files outside the installation. For a first installation, follow the [0.2.0 guide](release.md). The [scientific limits](candidate.md#what-the-checks-establish) still apply.

Save drafts, close the workspace tab and stop its launcher before switching. Back up the entire private workspace outside the installation. Keep the previous build to replay its cases and finish earlier jobs. Version 0.1.0 can still open its own reports and cases after rollback. It has no `desk` command. Preserve newer workspace directories unchanged for your return to 0.2.0.

## Prepare two builds

Use the management scripts from the newer trusted checkout or extracted source archive. Keep them and a supported CPython interpreter at a stable location. Each build needs the [accepted source archive, wheel and acceptance.json](candidate.md#test-the-committed-build) from a single run. For an upgrade to 0.2.0, use the verified 0.1.0 bundle as the fallback. A development checkout without those records is insufficient.

Record the SHA-256 of each acceptance.json **at acceptance time** and keep those records independently. Verify that the commit, version and intended audience match before installation. A checksum supplied alongside an unknown package cannot authenticate its publisher. Never install an untrusted bundle or use a directory writable by other users.

The examples use a POSIX shell and Python 3.14. Run them from the newer project directory. Replace OLD and NEW with the respective 64-character receipt digests and use your own paths.

```sh
old=OLD
new=NEW
python3 -I scripts/rehearse.py ../practice ../previous-check ../candidate-check \
  --previous-sha "$old" --candidate-sha "$new"
```

Choose a **new** directory in an existing private parent. Allow room for both runtime environments, temporary files and copies of any data. Staging uses uv in offline mode by default. If a locked wheel is unavailable locally, add `--online` to the rehearsal or stage command on an authorized network. It can download locked dependencies. Keep the base Python installation available. The two builds share the host and can depend on the same interpreter.

The rehearsal creates a synthetic three-band case with a known 2,500 ppm loss. It saves a verified backup, restores a separate trial copy, selects the candidate, replays the measurement and adds a note. It backs up that newer history, switches back, reads the original and replays the newer work with the previous version on yet another copy. It checks both backups and both preserved databases against their original digests.

On success, inspect `../practice/rehearsal.json`. It records the two builds, case identity, head and entry counts, snapshot receipts, selection history and elapsed seconds including health checks. Expect four original entries, six after replay and the note, and seven on the final recovered copy. The previous build should be selected at generation 3. A failed run leaves a private directory for diagnosis. Check status and history before retrying in a fresh directory.

## Manage an installation

To exercise the controls separately, choose another fresh path. Avoid a shared drive, synchronized directory, symbolic link or checkout. On Windows restrict the parent to your own account first. The operations below emit JSON for monitoring. The launcher preserves the working directory and passes through application output and exit status.

```sh
root=../local-install
python3 -I scripts/deploy.py "$root" stage ../previous-check --expect "$old"
python3 -I scripts/deploy.py "$root" activate "$old" --generation 0
python3 -I scripts/deploy.py "$root" stage ../candidate-check --expect "$new"
python3 -I scripts/deploy.py "$root" status
python3 -I scripts/deploy.py "$root" run --receipt "$new" -- doctor
```

Staging copies the checked archives into temporary storage, reads the project metadata and lockfile, and installs the exact wheel with locked runtime dependencies. It checks the installed version, numerical and time diagnostics, disposable SQLite transactions and regenerated atlas digest. If the atlas differs, reproduce the original Python and dependency environment. Each environment is built directly at a unique fixed path. The registry only lists completed builds. Keep the generated atlas in place and save work elsewhere.

**Before switching a study**, save browser drafts and stop writers. Keep the original software, plans, worker requests, inputs and independent [recovery copies](snapshots.md). Check the active receipt and current generation. Record the case history and head. Run a trial restore into a new path with the candidate pinned explicitly. Replace COPY_HASH with the independently retained SHA-256 printed by snapshot creation for that database.

```sh
python3 -I scripts/deploy.py "$root" run -- case ../study.sqlite check
python3 -I scripts/deploy.py "$root" run -- snapshot create ../study.sqlite --out ../saved.sqlite
python3 -I scripts/deploy.py "$root" run --receipt "$new" -- snapshot restore ../saved.sqlite \
  --expect COPY_HASH --out ../trial.sqlite
python3 -I scripts/deploy.py "$root" run --receipt "$new" -- case ../trial.sqlite check
```

Compare the case ID, history head, entry count and inputs before writing anything. Check an existing result by replaying its run on the trial copy. Replay appends a record. Review the comparison and environment changes. Confirm the original remains intact. Each snapshot covers one store. These builds use the same case schema. An unknown or incompatible format needs the original version and a separate migration plan.

### Switch and monitor

```sh
python3 -I scripts/deploy.py "$root" activate "$new" --generation 1
python3 -I scripts/deploy.py "$root" status
python3 -I scripts/deploy.py "$root" run -- doctor
python3 -I scripts/deploy.py "$root" history
```

Use the **actual generation** from status. The numbers here assume exactly the example sequence. A stale request fails. The registry commits the selected receipt and change history together. Status rechecks the installation files and runs live diagnostics. It reports the selected version, revision, previous receipt, available builds and path to the offline atlas. Check before and after every switch and after a restart. There is no background telemetry.

| Result | Response |
|---|---|
| Status exits 0 and `healthy` is true | Confirm the expected receipt, then open the matching atlas and check a known study. |
| Status exits 1 | No selection or a failed health check. Inspect `reason`. Stop new writes and use a healthy fallback. |
| Management exits 2 | Check the diagnostic, receipt, space, permissions, cache and generation. Check history before repeating a switch. |
| Interrupted | Reopen status and history. Only a committed selection is active. Never infer success from a directory name. |

### Roll back the program

```sh
python3 -I scripts/deploy.py "$root" rollback --generation 2
python3 -I scripts/deploy.py "$root" status
python3 -I scripts/deploy.py "$root" history
```

Rollback verifies the prior installation and selects it without downloads or reinstallation. A broken or missing fallback blocks the switch. Repeating rollback cannot re-enable the withdrawn build. Explicit activation can select a checked build again. Always confirm the selected receipt after an interruption. Keep the original registry and installation directories private. Never move a virtual environment, edit the registry or merge installation directories. A failed staging attempt may leave an unregistered directory. If integrity or registry health is in doubt, preserve the installation for diagnosis and stage the trusted bundles in a fresh private root.

**Recover the data separately.** Preserve any newer work and its own verified snapshot. Continue with the original study only after checking its history. To bring newer observations back, restore to another empty path and check the newer head and evidence with the older software first. If that fails, retain both histories and use the matching build to inspect the newer data. Do not overwrite, automatically combine or silently discard either history.

Finish old [search jobs](jobs.md) and [training requests](training.md) with their matching version using `run --receipt "$old" -- …`. Versions contribute to worker fingerprints. A newly selected build cannot adopt prior checkpoints. Keep the matching runtime on the second machine as well. The checks detect accidental drift in trusted local files. They cannot protect against a hostile administrator, establish scientific validity or recover from loss of the entire device.
