function competingTests(s) {
  const {
    actions,
    outputs,
    render,
    records,
    focus,
    option,
    field,
    group,
    submit,
    block,
    run,
    get,
    decimal,
    route,
    fmt,
    more,
    read,
    file,
    shorten,
  } = s;
  const k = "discrimination",
    form = block(actions[k], "assumptions");
  const origin = field(form, "vetClock", "Trial clock", "", []);
  const label = node("p", null, "keyline");
  form.append(label);
  const manual = block(form);
  for (const [id, title] of [
    ["epoch", "Epoch · JD TDB"],
    ["period", "Period · d"],
    ["duration", "Duration · h"],
  ])
    field(manual, "vet-" + id, title);
  const settings = more(form, "Ephemeris, noise and stellar assumptions");
  const options = block(settings);
  field(options, "vetError", "Period uncertainty · d", 0, "number");
  field(options, "vetRotation", "Rotation trial · d", "", "number");
  field(options, "vetTrials", "Trials per noise family", 99, "number");
  file(settings, "vetStar", "Optional stellar solution · JSON", ".json");
  const profile = block(settings);
  field(profile, "vetTic", "TIC", "", "number");
  field(profile, "vetSolution", "Solution ID");
  field(profile, "vetBand", "Passband", "unspecified");
  field(profile, "vetFraction", "Host fraction", 1, "number");
  field(profile, "vetState", "Flux history", "auto", [
    ["auto", "Resolve from column"],
    ["aperture", "Uncorrected aperture"],
    ["corrected", "Already corrected"],
    ["unknown", "Unknown"],
  ]);
  function display() {
    const c =
      origin.value === "search" &&
      records.periodic?.result.alternatives[focus.a];
    manual.hidden = !!c;
    label.textContent = c
      ? "From " +
        shorten(records.periodic.id) +
        " · " +
        fmt(c.period, 8) +
        " days · " +
        fmt(c.hours, 4) +
        " h · " +
        c.clock[0] +
        " JD TDB"
      : "An independent trial cannot establish a period.";
    outputs[k].replaceChildren();
  }
  form.oninput = () => outputs[k].replaceChildren();
  origin.onchange = display;
  const sync = () => {
    origin.replaceChildren();
    if (records.periodic?.result.alternatives[focus.a])
      option(origin, "search", "Selected search period");
    option(origin, "manual", "Independent trial");
    display();
  };
  const before = { ...render };
  render.sync = () => {
    before.sync();
    sync();
  };
  render.reset = () => {
    before.reset();
    for (const id of [
      "vetStar",
      "vetTic",
      "vetSolution",
      "vet-epoch",
      "vet-period",
      "vet-duration",
      "vetRotation",
    ])
      $(id).value = "";
    $("vetBand").value = "unspecified";
    $("vetFraction").value = 1;
    $("vetState").value = "auto";
    $("vetError").value = 0;
    sync();
  };
  render.example = () => {
    before.example();
    $("vet-epoch").value = "2457001";
    $("vet-period").value = "3.2";
    $("vet-duration").value = "2.7";
    display();
  };
  actions[k].append(
    group(
      submit(
        "Test explanations",
        async () => {
          const p = {
            trials: decimal("vetTrials"),
            error: decimal("vetError"),
            rotation: get("vetRotation") ? decimal("vetRotation") : null,
          };
          if (origin.value === "search")
            p.link = { run: records.periodic.id, index: focus.a };
          else
            p.clock = ["epoch", "period", "duration"].map((v) =>
              get("vet-" + v).trim(),
            );
          if ($("vetStar").files.length)
            Object.assign(p, {
              state: get("vetState"),
              band: get("vetBand"),
              fraction: decimal("vetFraction"),
              profile: {
                file: await read($("vetStar").files[0]),
                tic: decimal("vetTic"),
                solution: get("vetSolution"),
              },
            });
          return run("vet", p);
        },
        "checkRivals",
        true,
      ),
      button("Compare cycles", () => route("fold")),
    ),
  );
  render.vet = (record, history) => vetEvidence(s, record, history);
}

function vetEvidence(s, record, history) {
  const {
    state,
    outputs,
    block,
    field,
    fmt,
    ledger,
    draw,
    span,
    scale,
    track,
    group,
    table,
    submit,
    call,
    more,
    route,
    report,
    nearest,
    focus,
    key,
  } = s;
  const d = record.result,
    out = history || outputs.discrimination;
  const prefix = history ? "recalled-" : "";
  const { parity, visits } = d.local;
  out.replaceChildren(
    node("h2", "Alternating crossings"),
    node(
      "p",
      d.target +
        " · " +
        d.status +
        " · " +
        d.clock.origin +
        " clock · " +
        fmt(d.clock.period_days, 7) +
        " d",
    ),
  );
  const plate = block(out, "instrument");
  const plot = draw(
    plate,
    "Even and odd events. Original flux by hours relative to the aligned event, sharing one vertical scale.",
    292,
  );
  const { text, line, dot } = plot;
  const series = visits.flatMap((v) =>
    v.hours.map((t, i) => ({
      t,
      row: d.rows[v.rows[0] + i],
      parity: Math.abs(v.cycle % 2),
      cycle: v.cycle,
    })),
  );
  const limits = span(series.map((r) => r.row.ppm)),
    bound = Math.max(d.clock.hours, ...series.map((q) => Math.abs(q.t)));
  const x = scale([-bound, bound], 78, 795);
  const ys = [0, 1].map((i) => scale(limits, 113 + i * 128, 38 + i * 128));
  for (const [i, summary] of [parity.even, parity.odd].entries()) {
    const y = ys[i],
      top = 128 * i;
    text(78, top + 19, (i ? "Odd" : "Even") + " cycles");
    text(
      795,
      top + 19,
      summary
        ? fmt(summary.depth, 2) +
            " ± " +
            fmt(summary.inflated_sigma, 2) +
            " ppm"
        : "No supported estimate",
      "end",
    );
    line(78, top + 118, 795, top + 118);
    line(x(0), top + 29, x(0), top + 118, "contactMark");
    if (!series.some((q) => i === q.parity))
      text(430, top + 80, "No measured crossings", "middle");
    else for (const v of limits) text(70, y(v) + 5, fmt(v, 0), "end");
  }
  for (const q of series)
    dot(x(q.t), ys[q.parity](q.row.ppm), 2.3, q.parity ? "rivalDot" : "datum");
  text(78, 280, "−" + fmt(bound, 2) + " h");
  text(795, 280, "+" + fmt(bound, 2) + " h", "end");
  plate.append(
    node(
      "p",
      parity.difference == null
        ? "Odd–even comparison unavailable. Missing or ambiguous cycles cannot count as agreement."
        : "Depth contrast " +
            fmt(parity.difference, 2) +
            " ± " +
            fmt(parity.sigma, 2) +
            " ppm · " +
            fmt(parity.z, 2) +
            " σ",
      "caution",
    ),
  );
  if (series.length) {
    const read = ledger(plate, d),
      ring = dot(0, 0, 7, "anchor");
    const slider = track(
      plate,
      "Inspect contributing exposure",
      series.length,
      prefix + "vetRow",
      0,
      move,
    );
    function move(i) {
      const q = series[i];
      slider.value = i;
      slider.setAttribute(
        "aria-valuetext",
        "Cycle " + q.cycle + " cadence " + q.row.cadence,
      );
      ring.setAttribute("cx", x(q.t));
      ring.setAttribute("cy", ys[q.parity](q.row.ppm));
      if (!history) focus.key = key(d, q.row);
      read(q.row, "Cycle " + q.cycle + " · " + fmt(q.t, 4) + " h");
    }
    const initial = series.findIndex((q) => key(d, q.row) === focus.key);
    move(
      initial >= 0
        ? initial
        : series.indexOf(nearest(series, (q) => Math.abs(q.t))),
    );
    plot.pick((a, b) =>
      move(
        series.indexOf(
          nearest(series, (q) =>
            Math.hypot(x(q.t) - a, ys[q.parity](q.row.ppm) - b),
          ),
        ),
      ),
    );
  }
  const coverage = more(out, "Coverage and cycle membership");
  table(
    coverage,
    "Predicted crossings",
    ["Cycle", "Predicted JD TDB", "Support", "Shift · min"],
    d.coverage.map((e) => [
      e.cycle,
      e.predicted_jd,
      e.status,
      fmt(e.offset_min, 4),
    ]),
  );
  out.append(node("h3", "Other orbital phases"));
  const scan = d.scan,
    points = scan.points;
  if (points.length) {
    const other = block(out, "instrument");
    const graph = draw(
      other,
      "Signed secondary contrasts versus orbital phase, for supported trials only",
      191,
    );
    const high = Math.max(1, ...points.map((q) => Math.abs(q.score)));
    const X = scale([0, 1], 45, 790),
      Y = scale([-high, high], 153, 31);
    graph.line(45, Y(0), 790, Y(0));
    graph.text(45, 19, "Score · ±" + fmt(high, 1));
    graph.text(790, 19, "Phase", "end");
    for (const v of [0, 0.5, 1]) graph.text(X(v), 181, String(v), "middle");
    for (const q of points) graph.dot(X(q.phase), Y(q.score), 1.8);
    const ring = graph.dot(0, 0, 6, "anchor");
    const note = node("p", null, "readout");
    other.append(note);
    const slider = track(
      other,
      "Supported trial",
      points.length,
      prefix + "secondaryTrial",
      0,
      inspect,
    );
    function inspect(i) {
      slider.value = i;
      const q = points[i];
      ring.setAttribute("cx", X(q.phase));
      ring.setAttribute("cy", Y(q.score));
      note.textContent =
        "Phase " +
        fmt(q.phase, 6) +
        " · " +
        q.cycles +
        " cycles · " +
        q.samples +
        " rows · width ×" +
        q.scale +
        " · projected " +
        fmt(q.depth, 2) +
        " ± " +
        fmt(q.sigma, 2) +
        " ppm · sector only " +
        fmt(q.sector_only_ppm, 2) +
        " ppm";
      slider.setAttribute("aria-valuetext", note.textContent);
    }
    inspect(
      Math.max(
        0,
        points.findIndex(
          (q) =>
            q.index === scan.secondary?.index &&
            q.scale === scan.secondary.scale,
        ),
      ),
    );
    graph.pick((a, b) =>
      inspect(
        points.indexOf(
          nearest(points, (q) => Math.hypot(a - X(q.phase), b - Y(q.score))),
        ),
      ),
    );
  }
  out.append(
    node(
      "p",
      (scan.supported ?? 0) +
        " / " +
        (scan.eligible ?? 0) +
        " eligible trials with repeat coverage. " +
        (scan.secondary
          ? "Strongest additional dip near phase " +
            fmt(scan.secondary.phase, 5) +
            ". Noise trials describe the selected family only."
          : "No supported secondary candidate.") +
        " Unobserved phases cannot exclude an eclipse.",
      "keyline",
    ),
  );
  const choice = field(
    out,
    prefix + "hypothesis",
    "Challenge a hypothesis",
    "0",
    d.explanations.map((q, i) => [String(i), q.name]),
  );
  const panel = block(out, "");
  function show() {
    const e = d.explanations[+choice.value];
    panel.replaceChildren();
    s.facts(panel, [
      ["Support", e.support],
      ["Tension", e.tension],
      ["Next observation", e.next],
    ]);
  }
  choice.onchange = show;
  show();
  const notes = block(out, "");
  notes.dataset.comparison = record.id;
  function list(target = notes) {
    target.replaceChildren();
    for (const n of state.diagnostics.notes.filter((x) => x.run === record.id))
      target.append(
        node("p", n.hypothesis + " · " + n.stamp + " · " + n.body, "caution"),
      );
  }
  list();
  const body = field(
    out,
    prefix + "objection",
    "Record a concern for the selected hypothesis",
    "",
    "textarea",
  );
  out.append(
    group(
      submit(
        "Attach concern",
        async () => {
          await call("diagnostic", {
            operation: "note",
            run: record.id,
            index: +choice.value,
            body: body.value.trim(),
          });
          state.diagnostics = await call("diagnostic", { operation: "index" });
          for (const target of document.querySelectorAll("[data-comparison]")) {
            if (target.dataset.comparison === record.id) list(target);
          }
          body.value = "";
          return "Concern attached to the saved comparison.";
        },
        prefix + "saveConcern",
      ),
      button("Shared clocks →", () => route("coincidences")),
    ),
  );
  report(out, record);
}

function predictions(s) {
  const {
    state,
    task,
    stored,
    output,
    handlers,
    draw,
    fmt,
    pct,
    span,
    scale,
    group,
    submit,
    perform,
    field,
    block,
    table,
    report,
    file,
    read,
    shorten,
    more,
    route,
  } = s;
  const k = "challenge",
    page = task(k);
  stored(k, ["forecast", "reveal"]);
  page.append(
    node(
      "p",
      "Freeze a study using training data, host priors and proposed observing designs. A later measurement can only be selected after the forecast is stored.",
      "keyline",
    ),
  );
  page.append(
    group(
      submit(
        "Freeze simulated study",
        () => perform(k, "forecast", { example: true }),
        "freezeDemo",
        true,
      ),
      button("Review source location", () => route("source")),
    ),
  );
  const start = more(page, "Use a prepared host study");
  const config = file(
    start,
    "hostConfig",
    "Training and designs · JSON",
    ".json",
  );
  start.append(
    submit(
      "Freeze this study",
      async () => perform(k, "forecast", { file: await read(config.files[0]) }),
      "freezeStudy",
    ),
  );
  const out = output(k);
  handlers[k] = (item) => {
    state.republish.delete("sectorHistory");
    const result = item.result,
      f = result.forecast,
      r = result.result;
    const plan = item.kind === "forecast",
      rank = f.ranking;
    out.replaceChildren(
      node(
        "p",
        (plan ? "Frozen study" : "Opened test") +
          "  /  " +
          shorten(item.id) +
          " · " +
          item.stamp,
        "condition",
      ),
      node("h2", f.target + " · " + f.band + " band"),
      node(
        "p",
        (f.simulated ? "Simulation · " : "") +
          f.source +
          " · " +
          f.period_days +
          " days",
      ),
    );
    const info = block(out, "instrument");
    const selected = field(
      info,
      "hostVisit",
      "Proposed observation",
      String(r?.index ?? f.best_design ?? 0),
      f.designs.map((d, i) => [
        String(i),
        d.visit + " · Sector " + d.sector + " / " + d.mask,
      ]),
    );
    if (!plan) selected.disabled = true;
    const dimension = field(info, "predictDimension", "Observable", "0", [
      ["0", "Depth · ppm"],
      ["1", "Column shift · millipixels"],
      ["2", "Row shift · millipixels"],
    ]);
    const drawing = block(info, "");
    const related = block(out, "");
    function visualize() {
      const v = f.designs[+selected.value],
        j = +dimension.value;
      drawing.replaceChildren(
        node("p", v.mid_jd + " JD TDB · " + v.leverage, "condition"),
      );
      const bands = v.predictions.map((q, i) => ({
        m: q.mean[j],
        err: q.sigma[j],
        name: f.models[i].name,
      }));
      const seen = r?.observed?.[j];
      const extent = span([
        ...bands.flatMap((b) => [b.m - b.err, b.m + b.err]),
        seen,
      ]);
      const x = scale(extent, 235, 780);
      const h = 39 + bands.length * 46;
      const graph = draw(
        drawing,
        "Scenario forecasts and one standard error for the selected observable. A vertical line marks an opened measurement when present.",
        h + 49,
      );
      for (const [i, b] of bands.entries()) {
        const y = 33 + i * 46;
        graph.text(
          5,
          y + 5,
          b.name.length > 24 ? b.name.slice(0, 22) + "…" : b.name,
        );
        graph.line(235, y, 780, y);
        graph.line(x(b.m - b.err), y, x(b.m + b.err), y, "whisker");
        for (const q of [b.m - b.err, b.m + b.err])
          graph.line(x(q), y - 6, x(q), y + 6, "whisker");
        graph.dot(x(b.m), y, 5, i === f.primary ? "datum" : "rivalDot");
      }
      graph.text(235, h + 12, fmt(extent[0], 4));
      graph.text(780, h + 12, fmt(extent[1], 4), "end");
      if (seen != null) graph.line(x(seen), 9, x(seen), h - 10, "marker");
      drawing.append(
        node(
          "p",
          "Intervals show model predictions ± one standard deviation. " +
            (seen != null
              ? "Vertical rule · measured " + fmt(seen, 5)
              : plan
                ? "Frozen forecast · no measurement drawn."
                : "No usable measurement."),
          "keyline",
        ),
      );
      table(
        drawing,
        "Host predictions",
        ["Scenario", "Host", "Prediction", "σ", "Captured fraction"],
        bands.map((b, i) => [
          b.name,
          f.models[i].host,
          fmt(b.m, 5),
          fmt(b.err, 5),
          fmt(100 * v.predictions[i].fraction, 5) + "%",
        ]),
      );
    }
    function changeVisit() {
      visualize();
      if (!plan) return;
      const v = f.designs[+selected.value];
      related.replaceChildren(node("h3", "Test this forecast"));
      function exposure() {
        const prior = state.diagnostics.opened.filter(
          (a) => a.sector === v.sector && !!a.simulated === f.simulated,
        );
        notice.textContent = prior.length
          ? "Sector already accessed · " +
            prior.length +
            " previous entries. Any new result is a reuse."
          : "No previous sector access recorded here. Access outside this workspace is unknown.";
      }
      state.republish.set("sectorHistory", exposure);
      const notice = node("p", null, "caution");
      related.append(notice);
      exposure();
      const later = item.result.example
        ? null
        : file(related, "withheldVisit", "Later observation · JSON", ".json");
      const fromPixels =
        later && v.mask === "Pipeline"
          ? field(
              related,
              "usePixels",
              "Measure from a Pipeline pixel study",
              "",
              "checkbox",
            )
          : null;
      const other = fromPixels
        ? file(
            related,
            "visitFiles",
            "Referenced FITS files",
            ".fits,.fit,.json",
            true,
          )
        : null;
      if (other) {
        other.parentElement.hidden = true;
        fromPixels.onchange = () =>
          (other.parentElement.hidden = !fromPixels.checked);
      }
      related.append(
        node(
          "p",
          "Opening records access before validating the measurement. An invalid or interrupted attempt still counts. Inspect the sector and mask first.",
          "keyline",
        ),
      );
      related.append(
        submit(
          "Open later observation",
          async () => {
            const data = { parent: item.id, visit: v.visit };
            if (fromPixels?.checked)
              Object.assign(data, await s.attachments(later, other));
            else if (later) data.file = await read(later.files[0]);
            else data.sample = v.visit === "east" ? "gap" : v.visit;
            try {
              return await perform(k, "reveal", data);
            } finally {
              exposure();
            }
          },
          "openTest",
          true,
        ),
      );
    }
    selected.onchange = changeVisit;
    dimension.onchange = visualize;
    changeVisit();
    if (r) {
      const a = result.access;
      related.append(
        node(
          "p",
          a.previous
            ? "Reused sector · " +
                a.previous +
                " previous entries. No independent-test claim."
            : "First recorded opening in this workspace. External access unknown.",
          "caution",
        ),
        node("h3", r.status),
        node(
          "p",
          "Forecast " +
            shorten(item.parent) +
            " · " +
            r.visit +
            " · " +
            r.source,
        ),
      );
      if (r.observed)
        related.append(
          node(
            "p",
            "Measured depth " +
              fmt(r.observed[0], 3) +
              " ppm · joint predictive log score " +
              fmt(r.log_score, 3) +
              " · variable-loss log gain " +
              fmt(r.variable_log_gain, 3),
          ),
        );
    }
    // A normalized ranking can concentrate on one host even if every model fails.
    function weight(ranking, name) {
      if (!ranking) return "—";
      if (ranking.status === "incompatible fit") return "Withheld";
      const mass = ranking.host_mass[name] ?? 0;
      if (mass > 0 && mass < 0.0005) return "<0.05%";
      if (mass < 1 && mass > 0.9995) return ">99.95%";
      return pct(mass);
    }
    out.append(node("h3", "Conditional host weights"));
    if ([rank, r?.ranking].some((q) => q?.status === "incompatible fit")) {
      out.append(
        node(
          "p",
          "Weights withheld where every scenario fits poorly. Review the measurements, uncertainties and missing alternatives before interpreting a ranking.",
          "caution",
        ),
      );
    }
    table(
      out,
      "Conditional weights",
      ["Host", "Training", "After opening"],
      f.hosts.map((name) => [
        name,
        weight(rank, name),
        weight(r?.ranking, name),
      ]),
    );
    const final = r?.ranking || rank;
    out.append(
      node(
        "p",
        (r && !r.ranking ? "Training only · " : "") +
          final.status +
          " · " +
          (final.assignment
            ? "conditional host " + final.assignment
            : "Host unresolved") +
          ". Weights assume the listed models and priors. Omitted hosts remain possible.",
        "caution",
      ),
    );
    const sensitivity = r?.sensitivity || f.sensitivity;
    if (sensitivity)
      out.append(
        node(
          "p",
          "Calibration of " +
            sensitivity.star +
            " · " +
            (sensitivity.change
              ? "closest ranking reversal at " +
                fmt(sensitivity.change.delta_mag, 5) +
                " mag"
              : sensitivity.status),
        ),
      );
    if (plan) {
      const change = more(out, "Freeze a different prior");
      change.append(
        node(
          "p",
          "This creates a separate forecast. The original and sector access history remain.",
        ),
      );
      const options = block(change);
      const model = field(
        options,
        "priorScenario",
        "Scenario",
        "0",
        f.models.map((b, i) => [String(i), b.name]),
      );
      const prior = field(
        options,
        "newPrior",
        "Relative prior weight",
        f.models[0].prior,
        "number",
      );
      model.onchange = () => (prior.value = f.models[+model.value].prior);
      change.append(
        submit(
          "Freeze revised prior",
          () =>
            perform(k, "forecast", {
              parent: item.id,
              scenario: +model.value,
              prior: s.decimal("newPrior"),
            }),
          "refreeze",
        ),
      );
    } else
      out.append(
        submit(
          "Reopen original forecast",
          () => perform(k, "load", { id: item.parent }),
          "originalPlan",
        ),
      );
    report(out, item, "challenge", result);
  };
}
