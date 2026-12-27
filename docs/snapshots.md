# Back up and restore a local database

Use `missing-light snapshot` to preserve a committed point in **one** investigation, review campaign, search worker, training worker, survey watch or practice database. In the [atlas](atlas.md), search for **backup** to find these commands beside run replay.

A snapshot is a private SQLite file. It can contain observations, excluded data, reviewer notes, labels, earlier page contents and model checkpoints. Keep it on trusted storage with restricted access. Use [export](review.md) for an approved disclosure. Never send a database as a review copy or worker return.

## Preserve a recovery point

1. Keep the original software revision, lockfile, input files, requests, mappings, external tables, plans, receipts and any drafts you need. Save browser drafts explicitly. Close or pause the relevant writers when several files must agree. Check that databases are healthy with the original installation before upgrading.
2. Choose a trusted, local destination with enough room for a new file. Use a new name every time. For example, after the [investigation walkthrough](investigations.md), run the following in its private workspace.

```sh
missing-light snapshot create demo.sqlite --out before-update.sqlite
```

3. Keep the printed **SHA-256** separately from the file, together with the store kind, date, scientific context and software revision. Protect a second copy on separate storage. A digest saved beside a damaged or replaced copy may be lost with it. A checksum alone cannot authenticate a sender.
4. Verify the saved copy before relying on it. Replace `CHECKSUM` with the complete value you retained. Keep the backup closed. Opening it as a working database can change its contents.

```sh
missing-light snapshot verify before-update.sqlite --expect CHECKSUM
missing-light snapshot restore before-update.sqlite --expect CHECKSUM --out recovered.sqlite
missing-light case recovered.sqlite check
missing-light case recovered.sqlite history
```

Compare the recovered history, inputs and head with your original records. To test the measurement in the walkthrough, run `missing-light case recovered.sqlite replay 3 --by observer`. Replay appends to the recovered copy. The backup and original remain separate. Use the run number for your own case.

For automation add `--json`. Successful commands return `store`, `records`, `bytes` and `sha256`. Exit 0 means success, 2 indicates a usage or storage problem, and 130 indicates a handled keyboard interruption. If interrupted before recording a checksum, keep that file separate and create a fresh recovery point while the original is available.

## What travels with the database

| Store | Records counted and checked | Before continuing |
|---|---|---|
| Investigation | History entries, chain and referenced observation snapshots | Run `case ... check`, review changes and replay a known result. |
| Search | Completed target results and their stored digests | Keep the original request directory. Check [jobs status](jobs.md) against the restored store. |
| Training | Consecutive committed steps and chain tip | Keep the exact request, runtime and revision. Check [training status](training.md), then resume. |
| Review | Recorded contributions and campaign checksum | Keep the release, plan and issued files. Check each exchange against the recovered ledger. |
| Survey watch | Batch sequence and current stream format | Retain the feed and referenced documents. Replay the same feed on the recovered copy to identify gaps. |
| Practice | Sealed answers and their lesson checks | Restore as `instructor.db` in a fresh private directory. Resubmit the identical saved round to regenerate its page. |

All copies undergo SQLite integrity, foreign key, store identity and layout checks. Verification compares the entire file against your saved checksum. Restore checks the staged bytes before publishing. These checks cannot establish scientific validity or replace the original job dependencies. A snapshot cannot upgrade an incompatible schema or restore omitted external files. Use the matching release, retain both copies, and rehearse an upgrade on the recovered copy.

## Storage pressure and interruptions

- Creation uses SQLite's online backup API. Committed changes still in a write-ahead log are included. An uncommitted step is excluded. A long copy may delay another writer. If busy, pause workers and retry. Avoid copying a live database with ordinary file commands.
- Creation and restoration check available space and request a 64 MiB margin by default. Use `--reserve-mib` to set another non-negative margin. Another process can still consume space. Keep additional room for the operating system, journals and later work.
- Never separate an active store from its `-wal`, `-shm` or `-journal` files. Verification and restoration require a standalone recovery copy. If companion files already exist for the chosen destination, choose a fresh name. After a crash, let the original application recover its transaction before attempting another backup.
- New private file writes are staged and synced before publication. On POSIX this requires hard links on the destination volume. On Windows, a rename within the volume refuses an existing file. Use a dedicated local filesystem, a single writer per bundle and a trusted parent directory. The command-line tools also stage whole directories for observation imports, trial preparation, and search requests and returns.
- An abrupt process exit may leave private `.ml-stage-*` material. Never use a staging folder as the final result. Preserve it during diagnosis. Check the intended output and last committed record before retrying. Never remove a live job's files. Multiple outputs, database commits and filesystem publication are separate operations. A power failure or failing disk needs a separate tested backup.
- After an interrupted review export, run `missing-light review verify work.db case.json`. This checks the exact snapshot against the issuance recorded in that campaign. If it fails, keep the file private. Inspect the original campaign and permissions, [preview the current copy](review.md#check-what-will-leave-the-workspace) and issue a fresh file when appropriate. Restoring an older ledger can omit more recent contributions or issuances.
