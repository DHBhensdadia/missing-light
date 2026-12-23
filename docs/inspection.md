# Inspect an event offline

A single HTML file links a time window, its measured loss and the samples that contributed. The file includes observation metadata, fingerprints and measurements. Keep it private alongside the input table. It needs JavaScript and a current browser with SVG and native dialog support. No server or network connection is needed.

## Start with the synthetic example

After [setup](../README.md), run this from the checkout. Choose a fresh output filename on each run.

```sh
uv run --offline --no-sync missing-light inspect examples/window.json --center 1 --duration-hours 1.2 --minimum 3 --seed 17 --simulated --output ../event.html
```

Open `event.html` in a browser. The selected cadence is **105**, row **4**. The exact TDB offset is **1.000000000000000001 days**. The selected value of **997.5** contributes to the centre band.

1. Choose **Table** and check the marked row. Select a cadence button to inspect another sample. Paging selects the first row on the new page. The table scrolls horizontally on narrow screens.
2. Enter **107** under **Cadence** and choose **Go**. Quality flag 8 excludes the low reading. Cadence **108** has missing flux. Both appear on the lower exclusion track in **Plot**. Neither stretches the flux scale.
3. Return to **105** and choose **Inspect event**. Each band has three eligible measurements. The before and after medians are both 1,000 and the centre median is 997.5, giving 2,500 ppm loss. Escape returns to the same selection.
4. Open **Source & method** to check the table identity, time origin and seed. **Explore** describes related local commands. The report never runs those commands or changes an investigation.

## Ways to inspect

Use Tab or Shift+Tab to move between controls, Enter or Space for buttons and Escape for dialogs. With the sample slider focused, use arrow keys to step in time order or Home and End for the endpoints. You can also tap the step controls, select a nearby plotted point or choose a table row by its cadence. Use the table or direct lookup to disambiguate overlapping points.

**Display** switches between Night, Paper and Monochrome. A ring, a check mark, written contributions and explicit flags preserve the selection without colour. Still mode suppresses transitions. The system reduced-motion preference takes priority. Display changes and selection last for the open page only.

**Play pitch** is optional. For an eligible point, the lowest and highest flux in this window map to 220 and 880 Hz. Equal flux steps give equal musical intervals. Constant flux uses 440 Hz. Changing samples interrupts the short tone. Excluded points remain silent. Pitches are relative to this window and cannot be compared across reports.

## Use a prepared observation

Substitute an [imported table](ingestion.md) and supply the centre in TDB days relative to its reference JD. Duration is in hours. The default minimum is ten per band and the default seed is zero. Use `--simulated` to label simulated data explicitly. The command returns 0 for a generated report, including an unsupported window, and 2 for invalid input or output errors.

The view spans two durations on each side. The plot places eligible samples at their time and flux, with separate before, centre and after intervals. Eligible points in the spaces between the intervals remain visible but do not enter the estimate. Excluded samples retain their time and reason. An entirely excluded window shows the count and a position marker. Untimed records are counted at source level because their placement is unknown. The initial selection favours the nearest eligible time to the centre, then the nearest excluded time if necessary.

The [window measurement](investigations.md) compares the centre median with the mean of the two outer medians. Event details give the inclusive boundaries in durations. Displayed summary values are rounded. Resampling SD describes variation across within-band resamples and cannot account for correlated noise, calibration errors or host ambiguity. An unavailable estimate cannot rule out a dip.

The report evaluates the supplied table as written. It cannot retrieve masks, annotations or changes from a separate case database. Use a table with the intended exclusions applied, or the case replay command to reproduce a saved revision. The report represents a supplied time window and makes no transit classification.
