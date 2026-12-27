function signalFit(s) {
  const {
    actions,
    outputs,
    render,
    records,
    focus,
    block,
    group,
    field,
    decimal,
    run,
    submit,
    route,
    more,
    read,
    file,
    get,
    fmt,
    shorten,
  } = s;
  const clocks = [];
  for (const name of ["measure", "fit"]) {
    const pane = actions[name],
      physical = name === "fit";
    const form = block(pane, "assumptions");
    const clock = field(form, name + "-origin", "Trial clock", "", []);
    const summary = node("p", null, "clockSummary");
    form.append(summary);
    const manual = block(form);
    for (const [id, label] of [
      ["epoch", "Epoch · JD TDB"],
      ["period", "Period · days"],
      ["duration", "Total duration · h"],
    ])
      field(manual, name + "-" + id, label);
    const options = more(form, "Flux history and dilution");
    const state = field(
      options,
      name + "-state",
      "Correction history",
      "auto",
      [
        ["auto", "Resolve from column"],
        ["aperture", "Uncorrected aperture"],
        ["corrected", "Already corrected"],
        ["unknown", "Unknown"],
      ],
    );
    field(
      options,
      name + "-fraction",
      "Fixed host flux fraction",
      "1",
      "number",
    );
    if (!physical)
      field(
        options,
        "fractionError",
        "Uncertainty in host fraction",
        "0",
        "number",
      );
    options.append(
      node(
        "p",
        "Only supply dilution for uncorrected aperture photometry. A value of one leaves the flux unchanged.",
      ),
    );
    if (physical) {
      const star = more(form, "Stellar solution · optional");
      star.append(
        node(
          "p",
          "Leave blank to fit the radius ratio alone. Check that the TIC and selected solution describe the intended star.",
        ),
      );
      file(star, "fitStar", "Stellar profile · JSON", ".json");
      const source = block(star);
      field(source, "fitTic", "TIC", "", "number");
      field(source, "fitSolution", "Solution ID");
      star.append(
        button("Withdraw stellar scale", () => {
          for (const k of ["fitStar", "fitTic", "fitSolution"]) $(k).value = "";
          outputs.fit.replaceChildren();
        }),
      );
      const limb = more(form, "Passband and limb darkening");
      field(limb, "passband", "Passband", "unspecified");
      field(
        limb,
        "useLimb",
        "Compare with an atmosphere prior",
        "",
        "checkbox",
      );
      const coeffs = block(limb);
      coeffs.hidden = true;
      $("useLimb").onchange = () => (coeffs.hidden = !$("useLimb").checked);
      for (const [id, label] of [
        ["q1", "q₁"],
        ["q1s", "σ q₁"],
        ["q2", "q₂"],
        ["q2s", "σ q₂"],
      ])
        field(coeffs, id, label, "", "number");
      field(coeffs, "limbSource", "Atmosphere reference");
    }
    const reset = () => {
      clock.replaceChildren();
      s.option(clock, "manual", "Supply an independent trial");
      manual.hidden = false;
      summary.textContent = "";
      for (const k of ["epoch", "period", "duration"])
        $(name + "-" + k).value = "";
      state.value = "auto";
      $(name + "-fraction").value = "1";
      if (!physical) $("fractionError").value = "0";
      else {
        for (const k of [
          "fitStar",
          "fitSolution",
          "fitTic",
          "limbSource",
          "q1",
          "q1s",
          "q2",
          "q2s",
        ])
          $(k).value = "";
        $("useLimb").checked = false;
        $("passband").value = "unspecified";
        $("useLimb").onchange();
      }
    };
    function display() {
      const linked = clock.value === "search";
      manual.hidden = linked;
      const r = records.periodic;
      const c = linked ? r.result.alternatives[focus.a] : null;
      summary.textContent = c
        ? "From search " +
          shorten(r.id) +
          " · " +
          c.clock[0] +
          " JD TDB · " +
          fmt(c.period, 8) +
          " d · " +
          fmt(c.hours) +
          " h. Original visit samples with the search input mask."
        : "Use the original JD TDB scale. One dip alone cannot supply a period.";
      outputs[name].replaceChildren();
    }
    form.oninput = () => outputs[name].replaceChildren();
    clock.onchange = display;
    clocks.push({
      reset,
      sync() {
        clock.replaceChildren();
        if (records.periodic?.result.alternatives[focus.a])
          s.option(clock, "search", "Use selected search clock");
        s.option(clock, "manual", "Supply an independent trial");
        display();
      },
      example() {
        for (const [k, v] of Object.entries({
          epoch: "2457001",
          period: "3.2",
          duration: "2.7",
        }))
          $(name + "-" + k).value = v;
        display();
      },
    });
    pane.append(
      group(
        submit(
          physical ? "Fit physical paths" : "Measure contacts",
          async () => {
            const params = { state: state.value };
            if (clock.value === "search")
              params.link = { run: records.periodic.id, index: focus.a };
            else
              params.clock = ["epoch", "period", "duration"].map((k) =>
                get(name + "-" + k).trim(),
              );
            const f = decimal(name + "-fraction");
            if (!physical) {
              const err = decimal("fractionError");
              if (f !== 1 || err !== 0) params.host = [f, err];
            } else {
              params.fraction = f;
              params.band = get("passband").trim();
              if ($("fitStar").files.length)
                params.profile = {
                  tic: decimal("fitTic"),
                  solution: get("fitSolution"),
                  file: await read($("fitStar").files[0]),
                };
              if ($("useLimb").checked) {
                if (!params.band || params.band === "unspecified")
                  throw Error("Name the passband for the limb prior.");
                params.limb = {
                  reference: get("limbSource"),
                  band: params.band,
                  q1: [decimal("q1"), decimal("q1s")],
                  q2: [decimal("q2"), decimal("q2s")],
                };
              }
            }
            return run(physical ? "physical" : "contacts", params);
          },
          physical ? "fitPaths" : "fitContacts",
          true,
        ),
        button("Compare clocks", () => route("fold")),
      ),
    );
  }
  render.reset = () => clocks.forEach((c) => c.reset());
  render.sync = () => clocks.forEach((c) => c.sync());
  render.example = () => clocks.forEach((c) => c.example());
  render.contacts = (record) => contactView(s, record);
  render.physical = (record) => physicalView(s, record);
}

function contactView(s, record) {
  const {
    outputs,
    report,
    block,
    group,
    field,
    table,
    profile,
    focus,
    key,
    fmt,
    call,
    decimal,
    submit,
    route,
  } = s;
  const out = outputs.measure,
    d = record.result;
  out.replaceChildren(node("h2", "Depth and support"));
  const a = d.aggregate;
  out.append(
    node(
      "p",
      a
        ? fmt(a.depth.input.ppm, 2) +
            " ± " +
            fmt(a.depth.input.error_ppm, 2) +
            " ppm · " +
            a.count +
            " supported windows · conditional on the selected clock."
        : "Depth withheld · no supported measurement. A fit cannot replace absent baseline or contact samples.",
      "condition",
    ),
  );
  if (a?.depth.host)
    out.append(
      node(
        "p",
        "Host-corrected · " +
          fmt(a.depth.host.ppm, 2) +
          " ± " +
          fmt(a.depth.host.error_ppm, 2) +
          " ppm",
      ),
    );
  if (d.events.length) {
    const select = field(
      out,
      "measureEvent",
      "Predicted cycle",
      "0",
      d.events.map((e, i) => [
        String(i),
        e.cycle + " · " + e.expected + " · " + e.status,
      ]),
    );
    const panel = block(out, "profilePanel");
    const prior = d.rows.find((r) => key(d, r) === focus.key);
    const candidates = d.events.map((e) => e.day);
    if (prior)
      select.value = candidates.indexOf(
        s.nearest(candidates, (x) => Math.abs(prior.day - x)),
      );
    if (
      record.params.link &&
      focus.gap?.run === record.params.link.run &&
      focus.gap.index === record.params.link.index
    ) {
      const empty = d.events.findIndex((e) => e.cycle === focus.gap.cycle);
      if (empty >= 0) select.value = empty;
    }
    function show() {
      panel.replaceChildren();
      const i = +select.value,
        e = d.events[i],
        w = d.trial.hours;
      const ids = e.model
        ? e.model.map((_, k) => e.start + k)
        : d.rows.flatMap((r, j) =>
            Math.abs(r.day - e.day) <= w / 12 ? [j] : [],
          );
      panel.append(node("h3", "Cycle " + e.cycle + " · " + e.status));
      if (!e.contacts)
        panel.append(
          node(
            "p",
            "Contact times withheld. Any fitted trace is diagnostic only.",
            "caution",
          ),
        );
      if (record.params.link)
        focus.gap =
          e.status === "gap" ? { ...record.params.link, cycle: e.cycle } : null;
      profile(panel, d, ids, e.day, w, e, focus, "contactRow");
      if (ids.length)
        panel.append(
          node(
            "p",
            "Horizontal marks span actual integrations. Three shaded bands use the trial duration. " +
              (e.model ? "Warm segments are the fitted averages." : "") +
              (e.contacts ? " Dashed lines mark supported contacts." : ""),
            "keyline",
          ),
        );
      if (e.contacts) {
        const c = e.contacts;
        panel.append(
          node(
            "p",
            fmt(c.total.hours, 4) +
              " ± " +
              fmt(c.total.error_h, 4) +
              " h · total duration" +
              (c.triangle
                ? " · triangular profile, no separate inner contacts"
                : ""),
          ),
        );
        table(
          panel,
          "Contact evidence",
          ["Contact", "JD TDB", "From trial · h", "Formal error · min"],
          c.times.flatMap((t, j) =>
            c.triangle && j === 2
              ? []
              : [
                  [
                    c.triangle && j === 1 ? "Apex" : j + 1,
                    t.jd,
                    fmt(t.offset_h, 5),
                    fmt(t.error_h * 60, 2),
                  ],
                ],
          ),
        );
      }
      const edit = s.more(panel, "Compare three-band measurements");
      edit.append(
        node(
          "p",
          "Median of each comparison band, one to two durations from the midpoint, against the inner ±0.30 durations. At least five readings per band on a single visit. Changing the duration leaves the fitted clock untouched.",
        ),
      );
      const form = block(edit);
      const visit = field(
        form,
        "bandVisit",
        "Visit",
        String(d.rows[ids[0]]?.sector || 0),
        d.sectors.map((v, j) => [String(j), v.name]),
      );
      const duration = field(
        form,
        "bandDuration",
        "Draft duration · h",
        w,
        "number",
      );
      duration.step = "0.05";
      const delta = node("div");
      form.oninput = () => delta.replaceChildren();
      edit.append(
        submit(
          "Compare brackets",
          async () => {
            const { before, after } = await call("bands", {
              run: record.id,
              index: i,
              visit: +visit.value,
              hours: decimal("bandDuration"),
            });
            delta.replaceChildren();
            const loss = (r) =>
              r.status === "measured"
                ? fmt(r.loss_ppm, 2) +
                  " ppm · bootstrap SD " +
                  fmt(r.resampling_sd_ppm, 2)
                : "Withheld · " + r.status.replaceAll("_", " ");
            delta.append(
              node("p", "Original · " + loss(before)),
              node("p", "Draft · " + loss(after)),
            );
            const diff = (arr, other) => {
              const kept = new Set(other);
              return arr.filter((v) => !kept.has(v)).join(", ") || "—";
            };
            table(
              delta,
              "Band membership changes",
              [
                "Band",
                "Original",
                "Draft",
                "Entered cadences",
                "Left cadences",
              ],
              ["pre", "center", "post"].map((k) => [
                k,
                before.counts[k],
                after.counts[k],
                diff(after.members[k], before.members[k]),
                diff(before.members[k], after.members[k]),
              ]),
            );
            return "Draft comparison only. The fitted result is unchanged.";
          },
          "bandCheck",
        ),
        delta,
      );
    }
    select.onchange = show;
    show();
  }
  out.append(
    node(
      "p",
      "Contact uncertainties are local model estimates. Correlations, shape mismatch and selection can change their coverage.",
      "caution",
    ),
    group(button("Test physical paths →", () => route("fit"))),
  );
  report(out, record);
}

function physicalView(s, record) {
  const {
    outputs,
    block,
    field,
    fmt,
    pct,
    table,
    draw,
    ledger,
    track,
    report,
    scale,
    span,
    key,
    focus,
    nearest,
  } = s;
  const d = record.result,
    out = outputs.fit,
    host = d.assumptions.hosts[0];
  out.replaceChildren(
    node("h2", "Conditional geometry"),
    node(
      "p",
      d.status +
        " · circular orbit · fixed host fraction " +
        host.fraction +
        " · " +
        d.assumptions.band,
    ),
  );
  if (host.fits.length) {
    const range = (a, n = 4) =>
      fmt(a[1], n) + "  [" + fmt(a[0], n) + " – " + fmt(a[2], n) + "]";
    const select = field(
      out,
      "intensityPrior",
      "Limb darkening",
      "0",
      host.fits.map((f, i) => [String(i), f.prior]),
    );
    if (host.fits.length > 1) {
      table(
        out,
        "Limb sensitivity",
        ["Prior", "Radius ratio · 16/50/84%", "Impact", "Grazing weight"],
        host.fits.map((f) => [
          f.prior,
          range(f.intervals.k),
          range(f.intervals.b, 3),
          pct(f.grazing_weight),
        ]),
      );
      if (host.prior_sensitive)
        out.append(
          node(
            "p",
            "The inferred radius ratio is sensitive to the limb prior.",
            "caution",
          ),
        );
    }
    const panel = block(out, "");
    function show() {
      const f = host.fits[+select.value],
        r = f.orbit.radius_earth;
      panel.replaceChildren();
      const chain = block(panel, "derivation");
      for (const [name, v] of [
        ["Radius ratio · k", range(f.intervals.k)],
        [
          "Star · R☉",
          host.star?.estimates.radius?.value ?? "No stellar radius",
        ],
        ["Body · R⊕", r ? range(r, 2) : "Absolute size withheld"],
      ]) {
        const item = block(chain, "");
        item.append(node("span", name), node("strong", v));
      }
      panel.append(
        node(
          "p",
          "R body = k × R star. Brackets show conditional 16th and 84th percentiles. " +
            (r
              ? host.star.reference
              : "Supply a matching stellar profile with two-sided radius errors to propagate the scale."),
        ),
      );
      const choices = block(panel);
      const path = field(
        choices,
        "pathChoice",
        "Projected path",
        "0",
        f.paths.map((p, i) => [
          String(i),
          p.label + " · Δχ² " + fmt(p.delta_chi2, 2),
        ]),
      );
      const visit = field(
        choices,
        "fitVisit",
        "Aligned cycle",
        "0",
        f.paths[0].visits.map((v, i) => [String(i), "Cycle " + v.cycle]),
      );
      const retained = d.rows.find((q) => key(d, q) === focus.key);
      const start = f.paths[0].visits.findIndex(
        (v) =>
          v.cycle ===
          d.events.find(
            (e) =>
              e.rows &&
              retained &&
              e.rows[0] <= retained.index &&
              retained.index < e.rows[1],
          )?.cycle,
      );
      if (start >= 0) visit.value = start;
      const display = block(panel, "instrument");
      function picture() {
        const selected = f.paths[+path.value],
          m = selected.model,
          v = selected.visits[+visit.value],
          event = d.events.find((e) => e.cycle === v.cycle);
        const rows = d.rows.filter(
          (q) => event.rows[0] <= q.index && q.index < event.rows[1],
        );
        display.replaceChildren();
        const plot = draw(
          display,
          "Selected path in stellar radii. Aligned measured and predicted flux with residuals by integration.",
          340,
        );
        const { text, dot, line } = plot;
        text(12, 25, "Path · R★");
        text(795, 25, "Aligned flux · ppm", "end");
        const radius = 84,
          cx = 132,
          cy = 160;
        const gradient = graphic(
          "radialGradient",
          { id: "limbProfile" },
          plot.g("defs", {}),
        );
        // Sample the selected quadratic law more finely near the limb.
        const [u1, u2] = m.u;
        for (let j = 0; j <= 32; j++) {
          const eta = j / 32;
          graphic(
            "stop",
            {
              offset: Math.sqrt(eta * (2 - eta)),
              "stop-color": "var(--warm)",
              "stop-opacity": Math.max(
                0,
                Math.min(1, 1 - u1 * eta - u2 * eta * eta),
              ),
            },
            gradient,
          );
        }
        dot(cx, cy, radius, "stellarDisk");
        for (const k of [-1, 0, 1]) {
          const tick = cx + radius * k;
          line(tick, cy + radius + 7, tick, cy + radius + 13, "whisker");
          text(tick, cy + radius + 30, String(k), "middle");
        }
        for (const p of f.paths)
          line(
            23,
            cy - radius * p.model.b,
            241,
            cy - radius * p.model.b,
            p === selected ? "marker" : "contactMark",
          );
        const body = dot(0, 0, radius * m.k, "bodyMark");
        text(12, 315, "b " + fmt(m.b, 4) + "   k " + fmt(m.k, 4));
        const x = scale(span(v.hours), 295, 794);
        const flux = v.residual_ppm.map((r, i) => r - v.loss_ppm[i]);
        const limits = span(flux.concat(v.loss_ppm.map((a) => -a))),
          y = scale(limits, 192, 52);
        for (const a of limits) text(289, y(a) + 4, fmt(a, 0), "end");
        const amax = Math.max(1, ...v.residual_ppm.map(Math.abs));
        const res = scale([-amax, amax], 287, 233);
        line(295, res(0), 794, res(0));
        text(295, 221, "Residual · ±" + fmt(amax, 0) + " ppm");
        for (const [i, t] of v.hours.entries()) {
          const a = x(t - v.exposure_h[i] / 2),
            b = x(t + v.exposure_h[i] / 2);
          line(a, y(-v.loss_ppm[i]), b, y(-v.loss_ppm[i]), "marker");
          dot(x(t), y(flux[i]), 2, "datum");
          dot(x(t), res(v.residual_ppm[i]), 2, "residual");
        }
        text(295, 320, fmt(v.hours[0], 2) + " h");
        text(794, 320, fmt(v.hours.at(-1), 2) + " h", "end");
        const probe = line(0, 35, 0, 291, "hairline");
        const exact = ledger(display, d);
        let pos = rows.findIndex((q) => key(d, q) === focus.key);
        if (pos < 0) pos = v.hours.indexOf(nearest(v.hours, Math.abs));
        const slider = track(
          display,
          "Move along the path",
          v.hours.length,
          "pathSample",
          pos,
          mark,
        );
        function mark(i) {
          const t = v.hours[i],
            row = rows[i],
            angle = (t * 2 * Math.PI) / m.period_h;
          const u = m.axis * Math.sin(angle),
            z = m.b * Math.cos(angle);
          body.setAttribute("cx", cx + radius * u);
          body.setAttribute("cy", cy - radius * z);
          body.setAttribute(
            "visibility",
            Math.abs(u) + m.k > 1.45 ? "hidden" : "visible",
          );
          probe.setAttribute("x1", x(t));
          probe.setAttribute("x2", x(t));
          focus.gap = null;
          focus.key = key(d, row);
          exact(
            row,
            fmt(t, 4) + " h · Δ " + fmt(v.residual_ppm[i], 2) + " ppm",
          );
          slider.value = i;
          slider.setAttribute("aria-valuetext", fmt(t, 4) + " hours");
        }
        plot.pick((u) =>
          mark(v.hours.indexOf(nearest(v.hours, (t) => Math.abs(x(t) - u)))),
        );
        mark(pos);
      }
      path.onchange = visit.onchange = picture;
      picture();
      panel.append(
        node(
          "p",
          "Quadratic limb profile at mid-exposure · distances in stellar radii. The marker leaves the frame outside the displayed chord. Dots show detrended measurements, segments the integrated fit. The disk illustrates the selected hypothesis.",
          "keyline",
        ),
      );
      table(
        panel,
        "Competing projected paths",
        ["Family", "k", "Impact · b", "Δχ²", "Duration · h"],
        f.paths.map((p) => [
          p.label,
          fmt(p.model.k, 5),
          fmt(p.model.b, 4),
          fmt(p.delta_chi2, 2),
          fmt(p.model.hours, 4),
        ]),
      );
      panel.append(
        node(
          "p",
          "Grazing grid weight " +
            pct(f.grazing_weight) +
            " · " +
            fmt(f.effective_cells, 1) +
            " effective cells. Check competing paths before interpreting the radius.",
        ),
      );
      for (const msg of [...f.warnings, ...f.orbit.warnings])
        panel.append(node("p", msg, "caution"));
    }
    select.onchange = show;
    show();
  } else
    out.append(
      node(
        "p",
        "Radius and path withheld. A geometric fit cannot supply missing contact coverage.",
        "caution",
      ),
    );
  if (d.events.length)
    table(
      out,
      "Physical coverage",
      ["Cycle", "Predicted JD TDB", "Support"],
      d.events.map((e) => [e.cycle, e.predicted_jd, e.status]),
    );
  report(out, record);
}
