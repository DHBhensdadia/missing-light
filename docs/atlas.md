# Study library and method atlas

These instructions cover the 0.2.0 study library. From an exposure method, use **Open Series A · simulation** for the example or choose a matching report for your own data. The 0.1.0 release opens directly in the original tool index. Its **Try example** still opens the complete inspection reader. Existing HTML files retain their original interface.

For a browser connected to the local analysis engine, [start a private study](workspace.md). The file-only atlas remains separate.

Create an offline workspace from an installed copy of Missing Light. Choose a new filename. The command refuses to overwrite an existing file.

```sh
uv run --offline --no-sync missing-light atlas atlas.html
```

Open the file in a current browser with JavaScript enabled. No server, upload or network connection is required. The file contains a simulated event, the installed command reference, a task index and local report readers. Opening the atlas alone reads no observations.

Keep the generated file and local reports in a [private workspace](privacy.md). Search **privacy** for the review export commands. The atlas can show their usage. The coordinator runs them in a separate terminal.

## Find a scientific task

- Choose **Find methods** to open eight collections. Select a collection and a scientific question to see its methods. **All methods · A–N** opens the original index. A spelling suggestion only changes the query if you choose it.
- Browse by question, use **All tools** or search across groups. Try `RV`, `TTV`, `BLS`, `F06` or “why did we miss a signal”. Enter opens the first match. The arc tracks the current group. It contains no measurement.
- Select a task to check its inputs, interpretation and connected actions. The labels Standard, Conditional and Experimental describe the method. None rates a specific detection or certifies its reliability.
- For a terminal operation, expand **Command reference**. The copy control selects the help command if clipboard access is unavailable. Use your own paths and options in the terminal to run an analysis. The page cannot execute commands.
- Use **Pin** to keep shortcuts. **Display & help** offers paper, night, monochrome, compact spacing, still motion and undo. Reports retain their own display controls.
- **Back** retraces a connection. Select the Missing Light name for the starting page.

## Try a round trip

1. Choose **Try Series A**. Use the arrow keys on a cadence to inspect its exact time, quality and contribution. The graph uses native times. The strip below uses equal spacing to keep closely timed exposures selectable. Open the ledger for exact values. Cadence 105 belongs to the central band in an 11-sample simulation. Compare its individual flux with the 2,500 ppm loss measured across three bands.
2. Check rejected cadence 107 and missing flux at 108. Choose **Full inspection**. Choose **Related tools** to find the actions for this type of report. Choose **Reports** and resume the simulation. The selection stays with that report.
3. Return to **Find methods** and look for a missed signal. Open M01, follow I09 to the last successful step of a trial, then A08 to check the original gaps. **Back** returns to I09. With a [recovery report](recovery.md) open, use **Go to** to inspect the trial in place. An untested cell cannot establish a non-detection.
4. Open a [host comparison](challenge.md) with **Open report**. Search for H08. A high relative weight can coexist with an omitted alternative. Read the actual decision and warning before identifying a host.

## Resume work

The optical illustration is separate from the evidence. Drag to orbit, or use **Rotate**, **Cutaway** and **Pause**. The cutaway shows idealized rays at a single equivalent plane. Reduced motion keeps operation manual. Without WebGL the library uses a line drawing. Neither representation models the selected observation.

- **Save bookmark** in Series A records the simulation fingerprint, selected row, open disclosures and display settings. In **Display & help**, save just the display settings if preferred.
- For a local report, return to the library and reveal **Open studies**. **Save bookmark** records a SHA-256 digest of the original bytes, the reader, display settings and the last requested method section or inspection row where applicable. This requires browser support for Web Crypto. The bookmark excludes filenames, fluxes and edits. Treat it as private because the digest can identify a report. Use **Hide filenames** to collapse the list.
- Choose **Restore bookmark** and select the downloaded JSON. For a local report, locate the original HTML. Moving or renaming is fine. Even a line-ending change requires opening a fresh revision. The check establishes byte equality with the bookmarked file. It cannot verify authorship. A restored report opens separately, leaving any existing draft in the original tab.
- Save drafts and report-specific selections separately. Use the original standalone reader for an investigation bookmark. Confirm downloads completed before closing. Bookmarks cannot restore an installation, rebuild a database or recover edits. See [database recovery](snapshots.md) for backups.

## Work with private reports

Open only trusted HTML reports produced by your installation. The reader checks the entire surrounding template and extracts an inert data record. It uses the installed layout and scripts inside an isolated frame. This format check cannot authenticate the scientific inputs or their author. Verify a shared [case](folio.md) separately.

While a report is opening, use **Cancel** or Escape to keep the current view. Navigation or another selection supersedes the unfinished request. A cancelled read cannot replace a later view. Browser parsing and drawing may finish their current step before processing cancellation. Search for **backup** to find the [database recovery commands](snapshots.md). Save drafts separately.

Each report is a snapshot of a local file. Reports with the same name get separate session numbers. If the source changes, open it again and compare the target, revision and evidence before continuing. Re-render an incompatible report from the original inputs or open the original separately. Do not edit a verified case bundle in place. Some controls require a particular result or mode. A missing action leaves the existing selection alone.

Up to six reports of 32 MiB each can be open at once. Use a standalone window for larger reports, original [investigation bookmarks](linked.md) or browser features restricted inside frames, such as printing or downloads. The atlas keeps live views, searches, settings and pins only in this open tab. **Save private drafts and return files before refreshing, closing a report or leaving the page.** Check that any requested download completed. Keep every original file and resulting download private.

## Check a locally generated workspace

For the optional browser regression check, use Node with `playwright-core` available and set `CHROME_PATH` to the Chrome executable. Run `node tests/atlas-browser.cjs atlas.html` from the checkout after generating a fresh atlas. This uses a temporary browser profile, disables WebGL to exercise the outline fallback and uses simulation data only. The browser check is separate from the Python tests.
