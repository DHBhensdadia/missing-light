# Trace a repeating signal

Generate a private, read-only HTML snapshot from one [case revision](investigations.md). Open it in a current browser with JavaScript and Canvas enabled. No server is needed. The snapshot contains the timed rows, case question, selection reasons, signal hypotheses and latest run judgements for this revision. Keep the file and its bookmarks private.

## Try a missing event

After setup, run the following from the checkout with fresh filenames. The [simulated table](../examples/repeating.json) has two measured windows and a gap. The supplied two-day period is a hypothesis.

```sh
uv run --offline --no-sync missing-light case ../demo.sqlite init --question "Which windows have support?" --by observer
uv run --offline --no-sync missing-light case ../demo.sqlite revise --input examples/repeating.json --reason "Original table" --by observer
uv run --offline --no-sync missing-light investigate ../demo.sqlite --revision 2 --epoch 1 --period-days 2 --duration-hours 1.2 --minimum 3 --simulated --output ../example.html
```

1. Open the new file. Choose **Compare**. Cycles 0 and 2 have losses of 2,500 and 4,500 ppm on the same vertical scale. Cycle 1 has no samples. Choose **Cycle 0** to select its closest eligible exposure.
2. Select **Folded**, then **Zoom to sample**. The highlighted cadence is 105. **Table** gives its exact time of 1.000000000000000001 offset days. Select **Event & residual** to see how the sample compares with the box level. Its residual is zero. The recorded digits test precision retention.
3. Enter cadence 107 and press Enter. Flag 8 excludes this reading. Cadence 108 has missing flux. The lower ticks retain their times without affecting the flux scale. Use the range control with arrow keys, Home or End to step in time order. The plot selects near a mark. Use the table or lookup for overlaps.
4. Choose **Bookmark** and save the new address in your browser. Reopen that bookmark to recover the selected cadence, view, page, zoom setting and display preferences. Opening the file by itself restores the default view. Repeat the bookmark step to update a saved position. Moving the file can break the link. A different snapshot rejects the old position.
5. Use **Explore** to find related views and **Source & method** to check the evidence. Escape closes dialogs. **Display** offers light, dark and monochrome surfaces and still mode. System reduced motion takes priority.

## Read the comparison

Use the epoch as a predicted midpoint in TDB days relative to the table's reference JD. The fold uses the nearest centre, with exact half-period ties assigned to the later cycle. Phase runs from −0.5 inclusive to +0.5 exclusive. Plot coordinates and displayed phases are rounded. Original offset text and cadence IDs survive independently of the plotting precision.

Compare includes every centre between the earliest and latest timed samples, even with no eligible exposures. The input must contain at least one timed sample. Reports allow up to 256 predicted centres. Use a shorter prepared span for larger comparisons. Require a positive duration D and a period longer than 4D to prevent the same sample from supporting adjacent windows. The default minimum is ten per band. Mark simulated inputs explicitly with `--simulated`.

The [window measurement](investigations.md) requires finite flux, zero quality and no manual mask. Average the two side medians over [−2D, −D] and [D, 2D] for baseline B. The median over [−0.3D, 0.3D] estimates the core C. All intervals include both ends. Positive loss means a dip, in ppm of B. An unsupported or nonpositive baseline has no reported loss.

- **Timeline and Folded** show the input column in its own units. Pipeline processing may already have changed the flux.
- **Event & residual** uses the estimated levels C inside ±D/2 and B elsewhere in the window. Residuals equal one million times (observed − fitted) / B. The supplied boundaries are fixed. This diagnostic cannot establish physical contacts, significance or the responsible star.
- **Compare** shows one million times (flux / B − 1) for supported events. For each of 64 bins across ±2D, average samples within each event, then average contributing events equally. Bins include their left edge and the final bin includes +2D. Empty bins have no mark. Inspect fold bins for counts and links to contributing samples. A bin mean and a median-based loss answer different questions.

## Compare the teaching profiles

**Profile exercise** presents two annotated examples independently of the case. Predict from depth, reveal the contact times and compare a short and a long ingress. The curves reconstruct symmetric trapezoids from the stated durations and depths. The squares are analytic averages over simulated 30-minute exposures. No measured samples from the illustrations are available. The second example carries the presenter's false-positive label. The shapes alone cannot validate that interpretation.

The export reads one revision without writing a run. Later edits require a fresh export. Review labels belong to their own recorded windows. Use `case replay` for a recorded measurement. Invalid parameters, inaccessible evidence and existing output paths return exit code 2. A valid report with unsupported windows returns 0.
