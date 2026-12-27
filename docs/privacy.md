# Handling observations and review copies

Use one trusted account on each machine. Keep the checkout, scientific workspace and any files prepared for other people separate. A location inside a public repository, shared lab account, automatically synced folder or shared temporary directory is a poor place for private measurements.

## Before the first import

On Linux or macOS start a session with a restrictive mask and make a fresh directory in a private home folder. Choose another name if the directory already exists.

```sh
umask 077
mkdir -m 700 "$HOME/missing-light-study"
```

Use that directory for inputs, local outputs, terminal redirection and worker files. Missing Light requests owner read and write access (0600) when creating files and owner access (0700) for private bundle directories on POSIX. A stricter mask can reduce these permissions. The application leaves existing permissions unchanged. Inspect older files, enclosing folders, inherited access lists and copies before reuse. On Windows, review **Properties → Security** on the directory and its files. Ordinary file modes cannot establish a private Windows access list. Use a local volume with reliable permissions and locking, preferably encrypted.

These controls depend on the operating system. Anyone using your login, an administrator, or a program with the same access may read your data. The application stores plaintext. It cannot secure a hostile machine or a folder whose contents others can replace. Browser downloads, shell output, example generators, logs, filenames and backups have their own access rules.

## What to keep and what to send

| Material | Handling |
|---|---|
| Raw FITS, CSV, observation mappings and plans | Keep originals, source rights, observation time standard and processing history together. A personal observing site, target, proposal or observer may be identifiable in metadata. |
| Local cases, survey watch, blind keys, instructor and review databases | Keep under the responsible account. Never exchange live SQLite files. A coordinator can read assignments and private answers. Give each reviewer only their own form. |
| [Search](jobs.md) and [training](training.md) | Send just the prepared request to an authorized worker. Search tables contain observations. Withholding labels or identifiers does not anonymize features. Bring back only the exported result directory. Check it locally before relying on it. Keep evaluation labels at home. |
| Reports, teaching rounds, [folios](folio.md), checkpoints and model weights | Treat as sensitive. A report can embed all its measurements, even when only a small part is visible. Share a teaching window only with its intended participant. |
| [Review snapshots](review.md#check-what-will-leave-the-workspace) | Confirm reuse rights and inspect the permitted payload. Team and public scopes govern inclusion in a **local file**. Nothing is published automatically. A recognizable signal or free text may still identify someone. |
| Drafts, downloaded answers and terminal logs | Store privately. Save a needed draft explicitly before closing the tab. Check Downloads, shell history, screen recordings and backup copies before giving up a machine. |

For a transfer, agree on the recipient and channel independently. Use an approved encrypted transfer mechanism. Compare receipts against a trusted record kept separately. A checksum travelling with a file can detect an accidental change but cannot identify its sender. Review the actual contents and reuse terms even when the software accepts them.

## Opening files

- Use a trusted local path and a regular file. Copy a linked input to a private location after checking its origin. Use an ordinary directory for an exchanged request or return. Keep all enclosing folders under your control.
- A local study plan can name other files, including absolute paths. Inspect those references before running it. Never run scripts or installation commands supplied with a returned data bundle. Use your own installation.
- The ordinary JSON reader allows 8 MiB. Native observation import allows up to 96 MiB and expects uncompressed FITS or mapped CSV. Individual products have additional checks. File size and format validation cannot guarantee safe processing of arbitrary documents. For an unexpected file, ask the source to regenerate it.
- Prefer the [atlas](atlas.md) for compatible reports. It checks the installed layout and opens each report in an isolated frame. A matching layout cannot verify scientific provenance. Avoid opening unknown HTML directly. Only open trusted standalone reports. A reload discards the atlas session.

## Changing versions and retaining evidence

Keep the original revision and lockfile with the run record. Search and training requests bind to their implementation. Finish existing work with its original build on both machines, or prepare a new request and use a new store. Changes to file handling can change engine fingerprints and invalidate checkpoint reuse. A case replay can also record a parser change. Preserve the original run when comparing results. Do not rewrite old fingerprints to force a match.

Use [verified recovery copies](snapshots.md) for individual databases. Before an upgrade, close the application and all workers, back up the complete study including database companion files, and protect the copy as carefully as the original. Test recovery in a separate private directory. Check case history and replay, verify saved folios and compare the original receipts. If a save was interrupted, check the ledger and file before transfer. A file write and database commit are separate operations. Use a fresh output path if needed.

Agree on retention before collection. Keep enough evidence for reproducibility, then remove unnecessary exports, drafts, worker copies and backups according to the applicable agreement. There is no automatic expiry or remote revocation. If a copy goes to the wrong person, stop distribution, record the affected files and audience, contact the responsible coordinator and arrange containment with the recipient. Follow the data provider's incident procedure. Keep private observations and identifying details out of public issue reports.

## Installation checks for maintainers

Use the [locked setup](../README.md#check-your-installation). Inspect proposed changes to package sources, hashes, build tools and pinned workflow actions. The offline tests check the registry and distribution metadata recorded in the lock. As a separate online maintenance step, run `uv audit --locked` after dependency updates and before releases. This sends package information to an advisory service. Run it from the checkout, away from private data. Review any findings and rerun scientific checks after changes. A clean result is limited to the packages and advisories covered at that time.
