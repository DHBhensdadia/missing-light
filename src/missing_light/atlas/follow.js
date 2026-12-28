// Distinguish a retrospective search from one predeclared visit.
function followDesk(s, p, r, meta) {
  const {
    block,
    draw,
    field,
    pick,
    small,
    section,
    fmt,
    pct,
    facts,
    table,
    more,
    group,
    submit,
    read,
    collect,
    upload,
    download,
    perform,
    compare,
    detailed,
    plot,
    scale,
    span,
  } = s;
  function trace(host, data, id) {
    if (!data?.times.length) {
      small(host, "No usable exposures.");
      return;
    }
    plot(
      host,
      "Individual exposures",
      data.times.map((x, i) => ({
        x,
        y: data.ppm[i],
        cadence: data.cadences[i],
      })),
      id,
      "Minutes from prediction · ppm",
      (q) =>
        "Cadence " +
        q.cadence +
        " · " +
        fmt(q.x, 2) +
        " min · " +
        fmt(q.y, 1) +
        " ppm",
    );
  }
  if (r.mode === "archive") {
    small(
      p,
      "Retrospective search · shifts share exposures. No change to the campaign.",
    );
    pick(
      p,
      "searchVisit",
      "Earlier interval",
      r.searches.map((v) => ({ ...v, label: v.id + " · " + v.status })),
      (out, q) => {
        const box = section(out, q.status);
        small(
          box,
          q.trials +
            " shifts tested · " +
            q.data.excluded +
            " masked or rejected",
        );
        trace(box, q.data, "earlierFrame");
        if (q.best)
          facts(box, [
            ["Strongest shift", fmt(q.best.shift_min) + " min"],
            [
              "Depth",
              fmt(q.best.depth_ppm, 1) +
                " ± " +
                fmt(q.best.error_ppm, 1) +
                " ppm",
            ],
            ["Trial bound", q.bound?.toPrecision(4)],
          ]);
      },
    );
    return;
  }
  const names = r.plan.scenarios.map((q) => q.name),
    latest = r.modes[0];
  const history = section(
    p,
    r.history.length ? "Returned evidence" : "Forecast frozen",
  );
  small(
    history,
    "Charged " +
      fmt(r.spent) +
      " / " +
      r.plan.cost.budget_h +
      " h · " +
      r.history.length +
      " returns. A missing visit supplies no vote.",
  );
  function weights(out, from, to) {
    const g = draw(
      out,
      "Hypothesis weights before and after this observation",
      names.length * 50 + 39,
    );
    for (let i = 0; i < names.length; i++) {
      const y = 27 + i * 50;
      g.text(
        8,
        y + 4,
        names[i].length > 21 ? names[i].slice(0, 20) + "…" : names[i],
      );
      g.box(218, y - 13, 465 * from[i], 7, "wingBand");
      g.box(218, y + 2, 465 * to[i], 10, "eventBand");
      g.text(807, y + 4, pct(to[i]), "end");
    }
    g.text(
      218,
      names.length * 50 + 24,
      "Prior above  /  conditional weight below",
    );
  }
  if (!r.history.length) {
    small(
      history,
      "No observations recorded. Keep the receipt independently before collecting evidence.",
      "condition",
    );
    table(
      history,
      "Frozen alternatives",
      ["Hypothesis", "Prior"],
      names.map((n, i) => [n, pct(r.initial.weights[i])]),
    );
  } else
    pick(
      history,
      "returnedVisit",
      "Evidence in reverse order",
      r.history
        .toReversed()
        .map((q) => ({ ...q, label: q.id + " · " + q.status })),
      (out, q) => {
        small(
          out,
          q.status + " · " + q.note,
          q.status === "Detected" ? "condition" : "caution",
        );
        if (!q.likelihood)
          small(out, "Insufficient evidence. Weights unchanged.");
        if (q.status === "Weak absence")
          small(
            out,
            "Low sensitivity. No exclusion is supported. Any small shift below is conditional on the supplied noise model.",
            "caution",
          );
        weights(out, q.before, q.after);
        if (q.measured)
          small(
            out,
            q.measured.frames +
              " frames · " +
              (q.measured.usable
                ? "Depth error " + fmt(q.measured.error_ppm, 1) + " ppm"
                : "Incomplete measurement"),
          );
        if (q.data) trace(out, q.data, "returnedFrame");
      },
    );
  const key = block(history, "receipt");
  small(key, "Current forecast SHA-256");
  key.append(
    node("code", r.forecast),
    submit(
      "Save forecast and receipt",
      () => download("forecast-copy", {}, meta),
      "saveForecast",
    ),
  );
  if (r.history.length)
    compare(
      key,
      "Inspect original forecast",
      "initialForecast",
      meta,
      "original",
      () => ({}),
      (out, o) => {
        small(out, "Original SHA-256 · " + o.forecast);
        detailed(out, "follow", o, "Inspect frozen report");
      },
    );
  const entry = section(
    p,
    meta.example ? "Simulate an independent return" : "Record a return",
  );
  if (meta.example) {
    const eligible = new Set(latest.ranked.map((x) => x.id));
    const commands = [
      ["Early crossing", "partial", "Partial baseline"],
      ["Early crossing", "cloud", "Weather loss"],
      ["Early crossing", "noisy", "Low precision"],
      ["Early crossing", "quiet", "Quiet visit"],
      ["Early crossing", "detected", "Detected dip"],
      ["Close pair", "image", "Resolved pair"],
      ["Colour contrast", "blue", "Second band"],
    ].filter(([id]) => eligible.has(id));
    small(
      entry,
      "Each return commits one observation. Freeze a new simulation to test another outcome for the same visit.",
    );
    if (commands.length)
      entry.append(
        group(
          ...commands.map(([id, choice, label]) =>
            submit(
              id + " · " + label,
              () =>
                perform("campaign", "record", { choice, expect: r.forecast }),
              "record-" + choice,
            ),
          ),
        ),
      );
    else
      small(
        entry,
        "No further simulated returns for the remaining diagnostics.",
      );
  } else {
    const receipt = field(
      entry,
      "trustedForecast",
      "Previously saved forecast SHA-256",
    );
    const file = upload(entry, "observed", "Return · JSON"),
      data = upload(
        entry,
        "observedFiles",
        "Prepared table · for photometry",
        true,
      );
    entry.append(
      submit(
        "Verify and record",
        async () =>
          perform("campaign", "record", {
            expect: receipt.value.trim(),
            file: await read(file.files[0]),
            files: await collect(data),
          }),
        "recordVisit",
      ),
    );
  }
  const windows = r.plan.tests.filter((t) => t.window);
  if (windows.length) {
    const chart = section(p, "Planned coverage");
    small(
      chart,
      "Each row has its own BJD_TDB centre. Blocks show scheduled time. Marks below show usable exposures in recorded visits.",
    );
    const lim = span(
      windows
        .flatMap((t) => t.slots_min.flat())
        .concat(
          r.history.flatMap((q) => q.data?.times || []),
          windows.flatMap((t) => [
            -t.window.duration_min / 2,
            t.window.duration_min / 2,
          ]),
        ),
    );
    const x = scale(lim, 237, 800),
      g = draw(
        chart,
        "Scheduled windows and actual exposure times",
        windows.length * 70 + 49,
      );
    windows.forEach((t, i) => {
      const y = 20 + i * 70,
        h = r.history.find((q) => q.id === t.id);
      g.text(6, y + 12, t.id.length > 23 ? t.id.slice(0, 22) + "…" : t.id);
      g.text(
        6,
        y + 33,
        h
          ? h.status
          : latest.ranked.some((q) => q.id === t.id)
            ? "Outstanding"
            : "Closed",
      );
      for (const [a, b] of t.slots_min)
        g.box(x(a), y, x(b) - x(a), 15, "wingBand");
      const end = t.window.duration_min / 2;
      g.box(x(-end), y + 4, x(end) - x(-end), 7, "eventBand");
      g.line(237, y + 32, 800, y + 32);
      for (const at of h?.data?.times || [])
        g.line(x(at), y + 24, x(at), y + 39, "reading");
    });
    g.text(237, windows.length * 70 + 28, fmt(lim[0]) + " min");
    g.text(800, windows.length * 70 + 28, fmt(lim[1]) + " min", "end");
  }
  const choice = section(p, "What could change the decision?");
  pick(
    choice,
    "policyMode",
    "Planning assumptions",
    r.modes.map((m) => ({ ...m, label: m.mode })),
    (box, m) => {
      small(
        box,
        "Current action · " +
          m.decision.action +
          " / minimum expected loss · " +
          (m.next_test || "defer"),
        "condition",
      );
      small(
        box,
        "Information per charged hour ranks the table. A visit can be informative without changing the decision.",
      );
      if (!m.ranked.length) {
        small(box, "No eligible diagnostic left.");
        return;
      }
      const panel = block(box, "probeText");
      function inspect(q) {
        panel.replaceChildren();
        const a = r.actions.find((t) => t.id === q.id),
          w = r.plan.tests.find((t) => t.id === q.id).window;
        small(
          panel,
          q.id +
            " · " +
            a.method +
            " · " +
            a.hours +
            " h" +
            (w ? " / " + w.bjd_tdb + " BJD_TDB" : ""),
        );
        table(
          panel,
          "Possible outcomes",
          ["Outcome", "Chance", "Action"],
          q.branches.map((b) => [b.outcome, pct(b.chance), b.decision.action]),
        );
        if (a.test?.limits?.length)
          table(
            panel,
            "Sensitivity by scenario",
            ["Scenario", "Minimum ppm", "Detection chance"],
            a.test.limits.map((t) => [
              t.name,
              fmt(t.required_ppm),
              pct(t.power),
            ]),
          );
      }
      table(
        box,
        "Remaining decisions",
        ["Inspect visit", "Bits / h", "Net benefit", "Action changes"],
        m.ranked.map((q) => [
          button(q.id, () => inspect(q)),
          fmt(q.per_hour),
          fmt(q.net),
          pct(q.switch),
        ]),
      );
      inspect(m.ranked[0]);
    },
  );
  const bench = more(p, "Test policy on independent cases");
  small(
    bench,
    "Uses the original plan. Simulated costs and error rates cannot establish prospective reliability.",
  );
  const mode = meta.example
    ? field(bench, "populationMode", "Benchmark", "reference", [
        ["reference", "Reference"],
        ["low", "Lower sensitivity"],
        ["equal", "Equal priors"],
        ["poor", "Poor weather"],
      ])
    : null;
  const file = mode
      ? null
      : upload(bench, "policyFile", "Independent cases · JSON"),
    digest = mode ? null : field(bench, "policyDigest", "Original SHA-256");
  compare(
    bench,
    "Compare policies",
    "testPolicies",
    meta,
    "benchmark",
    async () =>
      mode
        ? { choice: mode.value }
        : { file: await read(file.files[0]), expect: digest.value.trim() },
    (out, o) => {
      small(out, o.cases.length + " systems · original forecast");
      table(
        out,
        "Policy results",
        ["Policy", "False dismissals", "False keeps", "Deferred", "Mean loss"],
        o.totals.map((t) => [
          t.policy,
          t.false_dismiss,
          t.false_keep,
          t.deferred,
          fmt(t.mean_loss),
        ]),
      );
      detailed(out, "follow", o, "Inspect replay report");
    },
  );
}
