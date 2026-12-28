// Use elapsed observatory minutes for all widths. A civil hour can occur twice.
function nightDesk(s, p, r, meta) {
  const {
    block,
    draw,
    track,
    scale,
    small,
    table,
    facts,
    more,
    field,
    menu,
    group,
    fmt,
    upload,
    read,
    compare,
  } = s;
  const stamp = (t) => t.replace("T", " ").replace(/\.\d+/, "");
  const local = (t) => stamp(t.local) + (t.fold ? " · second occurrence" : "");
  const lost = (a) =>
    a.lost_min > 1e-6
      ? (a.lost_min < 0.01 ? "<0.01" : fmt(a.lost_min, 2)) +
        " min lost · " +
        a.reasons.join(", ")
      : "Complete";
  const title = (w) =>
    w.model + " · cycle " + w.cycle + (w.stale ? " · stale" : "");
  const inputs = block(p),
    when = field(
      inputs,
      "whichNight",
      "Prediction",
      "0",
      menu(r.windows, title),
    ),
    where = field(
      inputs,
      "whichSite",
      "Observatory",
      "0",
      menu(r.sites, (q) => q.name),
    );
  const area = block(p, "visitDetails");
  function render() {
    area.replaceChildren();
    const rows = r.visits.filter((v) => v.window === +when.value);
    const v = rows.find((v) => v.observatory === +where.value),
      site = r.sites[v.observatory],
      w = r.windows[v.window];
    const unit = block(area, "instrument nightInstrument");
    small(unit, site.zone + "   /   " + w.bjd_tdb + " BJD_TDB", "studyOrigin");
    unit.append(node("h2", v.status));
    if (w.stale)
      small(
        unit,
        "Stale clock · the central timing span reaches the event duration.",
        "caution",
      );
    for (const msg of w.warnings) small(unit, msg, "caution");
    if (v.reason) small(unit, v.reason, "caution");
    else {
      const { coverage: c, intervals: I } = v;
      const loss = ["before", "transit", "after"].filter(
        (k) => c[k].lost_min > 1e-6,
      );
      small(
        unit,
        loss.length
          ? loss
              .map(
                (k) =>
                  ({ before: "Before", transit: "Transit", after: "After" })[
                    k
                  ] +
                  " · " +
                  lost(c[k]),
              )
              .join("   /   ")
          : "Transit and both baselines visible · check slot length and uncertainty",
        loss.length ? "caution" : "condition",
      );
      if (v.predicted_orientation)
        small(unit, "Uses predicted Earth orientation.", "caution");
      const others = rows.filter((q) => q.intervals);
      const first = Math.min(...others.map((q) => q.grid_start)),
        last = Math.max(
          ...others.map((q) => q.grid_start + q.local.length - 1),
        );
      const g = draw(
        unit,
        "Site altitude, uncertainty and clipped baselines in elapsed minutes from the predicted centre",
        338 + others.length * 28,
      );
      const x = scale([first, last], 126, 800),
        y = scale([-90, 90], 194, 14);
      const defs = graphic("defs", {}, g.svg);
      const grad = graphic("linearGradient", { id: "nightAir" }, defs);
      for (let i = 0; i <= 32; i++) {
        const j = Math.round((i * (v.local.length - 1)) / 32),
          sun = v.sky[1][j];
        const light = Math.max(0, Math.min(1, (sun + 32) / 32));
        graphic(
          "stop",
          {
            offset: i / 32,
            "stop-color":
              "color-mix(in srgb, var(--cold), var(--warm) " +
              Math.round(100 * light) +
              "%)",
            "stop-opacity": 0.1 + light * 0.28,
          },
          grad,
        );
      }
      const pattern = graphic(
        "pattern",
        { id: "cutHatch", width: 7, height: 7, patternUnits: "userSpaceOnUse" },
        defs,
      );
      graphic(
        "path",
        { d: "M-1 1L1 -1M0 7L7 0M6 8L8 6", class: "notch" },
        pattern,
      );
      const a = x(v.grid_start),
        b = x(v.grid_start + v.local.length - 1);
      g.g("rect", {
        x: a,
        y: 14,
        width: b - a,
        height: 180,
        fill: "url(#nightAir)",
      });
      // A dark lower half distinguishes negative angles from the usable sky.
      g.box(a, y(0), b - a, 90, "belowHorizon");
      for (const gap of v.segments) {
        if (!gap.reasons.length) continue;
        g.box(x(gap.start), 14, x(gap.end) - x(gap.start), 180, "restricted");
        g.line(x(gap.start), 14, x(gap.start), 193, "contactMark");
      }
      for (let m = Math.ceil(first / 15) * 15; m < last; m += 15) {
        const tick = m % 60 === 0 ? 6 : 3;
        g.line(x(m), y(0) - tick, x(m), y(0) + tick, "whisker");
      }
      for (const alt of [90, 45, 0, -45, -90]) {
        g.line(126, y(alt), 800, y(alt), alt === 0 ? "whisker" : "guide");
        g.text(108, y(alt) + 5, alt + "°", "end");
      }
      for (const [n, cls] of [
        [1, "solar"],
        [0, "starTrack"],
      ]) {
        g.g("polyline", {
          points: v.sky[n]
            .map((e, i) => x(i + v.grid_start) + "," + y(e))
            .join(" "),
          class: cls,
          fill: "none",
        });
      }
      for (const value of [site.alt_min, site.sun_max])
        g.line(a, y(value), b, y(value), "contactMark");
      for (const [i, key] of [
        "envelope",
        "before",
        "transit",
        "after",
      ].entries()) {
        const [left, right] = I[key],
          row = i === 0 ? 217 : 246;
        if (left < right)
          g.box(
            x(left),
            row,
            x(right) - x(left),
            17,
            i === 0 ? "marginBand" : i === 2 ? "eventBand" : "wingBand",
          );
      }
      g.text(5, 230, "Uncertainty");
      g.text(5, 259, "Visit");
      const shade = (q, row, left, right) => {
        for (const cut of q.segments) {
          const from = Math.max(cut.start, left),
            to = Math.min(cut.end, right);
          if (cut.reasons.length && to > from)
            g.g("rect", {
              x: x(from),
              y: row,
              width: x(to) - x(from),
              height: 17,
              fill: "url(#cutHatch)",
            });
        }
      };
      shade(v, 217, ...I.envelope);
      shade(v, 246, ...I.nominal);
      for (const t of I.transit) g.line(x(t), 240, x(t), 270, "whisker");
      g.line(x(0), 12, x(0), 270, "contactMark");
      for (const t of [first, 0, last])
        g.text(
          x(t),
          290,
          t === 0 ? "Centre" : t + " min",
          t === first ? "start" : t === 0 ? "middle" : "end",
        );
      g.text(5, 314, "Same cycle");
      others.forEach((q, i) => {
        const row = 323 + i * 28;
        g.text(
          5,
          row + 13,
          (q.observatory === v.observatory ? "› " : "") +
            (q.site.length > 11 ? q.site.slice(0, 10) + "…" : q.site),
        );
        for (const cut of q.segments)
          g.box(
            x(cut.start),
            row,
            x(cut.end) - x(cut.start),
            17,
            cut.reasons.length ? "closedBand" : "wingBand",
          );
        g.box(
          x(q.intervals.transit[0]),
          row,
          x(q.intervals.transit[1]) - x(q.intervals.transit[0]),
          17,
          "eventBand",
        );
        shade(q, row, ...q.intervals.transit);
      });
      const probe = g.line(0, 10, 0, 272, "hairline"),
        clock = g.text(0, 126, "", "start", "skyTime"),
        star = g.dot(0, 0, 5, "datum"),
        sun = g.dot(0, 0, 5, "sunDot");
      small(
        unit,
        "Solid target · dashed Sun · dotted limits · shade outside observing constraints. The central block is the transit. Hatching marks lost time. Site rows share the same scale.",
      );
      const timeLabels = block(unit, "visitClock");
      for (const [key, label] of [
        ["before", "Before"],
        ["transit", "Transit"],
        ["after", "After"],
      ]) {
        const pair = v.boundaries[key],
          cell = block(timeLabels, "timeCell");
        cell.append(
          node("span", label),
          node("strong", pair.map((t) => t.local.slice(11, 19)).join(" – ")),
        );
        small(
          cell,
          lost(c[key]),
          c[key].lost_min > 1e-6 ? "caution" : "keyline",
        );
      }
      const live = block(unit, "probeText");
      const slider = track(
        unit,
        "Minutes from predicted centre",
        v.local.length,
        "skyMinute",
        -v.grid_start,
        show,
      );
      function show(i, edge = null) {
        const offset = edge ? edge.at : i + v.grid_start,
          t = v.local[i],
          at = x(offset);
        probe.setAttribute("x1", at);
        probe.setAttribute("x2", at);
        clock.setAttribute("x", at + (at > 620 ? -10 : 10));
        clock.setAttribute("text-anchor", at > 620 ? "end" : "start");
        clock.setAttribute("y", v.sky[0][i] < 0 ? 58 : 146);
        clock.textContent = (edge ? edge.time.local : t).slice(11, 19);
        for (const [j, dot] of [star, sun].entries()) {
          dot.setAttribute("cx", at);
          dot.setAttribute("cy", y(v.sky[j][i]));
        }
        const civil = edge ? local(edge.time) : stamp(t);
        const utc = edge
          ? stamp(edge.time.utc)
          : new Date(Date.parse(t))
              .toISOString()
              .slice(0, 19)
              .replace("T", " ") + "Z";
        const cause =
          v.segments.find(
            (q) =>
              offset >= q.start &&
              (offset < q.end || (offset === q.end && q === v.segments.at(-1))),
          )?.reasons || [];
        live.replaceChildren(
          node("strong", civil),
          node("span", utc + " · " + fmt(offset, 2) + " min"),
          node(
            "span",
            "Nearest minute · target " +
              fmt(v.sky[0][i], 1) +
              "° / Sun " +
              fmt(v.sky[1][i], 1) +
              "° / Moon separation " +
              fmt(v.sky[3][i], 1) +
              "°",
          ),
          node("span", cause.join(" · ") || "Sky and slot available"),
        );
        slider.value = i;
        slider.setAttribute("aria-valuetext", live.innerText);
      }
      const jump = (name, at, time) =>
        button(name, () => show(Math.round(at - v.grid_start), { at, time }));
      const stops = group(
        jump("Ingress", I.transit[0], v.boundaries.transit[0]),
        jump("Egress", I.transit[1], v.boundaries.transit[1]),
      );
      for (const q of v.segments)
        if (
          q.reasons.length &&
          q.end > I.envelope[0] &&
          q.start < I.envelope[1]
        ) {
          const start = q.start >= I.envelope[0];
          stops.append(
            jump(
              (start ? "Cut · " : "Reopens · ") + q.reasons.join(", "),
              start ? q.start : q.end,
              start ? q.opens : q.closes,
            ),
          );
        }
      stops.append(jump("Visit end", I.after[1], v.boundaries.after[1]));
      unit.append(stops);
      g.pick((at, yy) => {
        if (yy >= 323) {
          const row = others[Math.floor((yy - 323) / 28)];
          if (row) {
            where.value = row.observatory;
            render();
          }
          return;
        }
        show(
          Math.max(
            0,
            Math.min(
              v.local.length - 1,
              Math.round(((at - a) / (b - a)) * (v.local.length - 1)),
            ),
          ),
        );
      });
      show(-v.grid_start);
      const ledger = more(area, "Exact intervals, site limits and precision");
      table(
        ledger,
        "Window coverage",
        ["Interval", "Site start", "Site end", "Coverage"],
        Object.entries(c).map(([k, m]) => [
          k,
          ...v.boundaries[k].map(local),
          lost(m),
        ]),
      );
      table(
        ledger,
        "Constraint intervals",
        ["Start UTC", "End UTC", "Limits"],
        v.segments.map((q) => [
          q.opens.utc,
          q.closes.utc,
          q.reasons.join(", ") || "Available",
        ]),
      );
      facts(ledger, [
        ["Altitude floor", site.alt_min + "°"],
        ["Sun ceiling", site.sun_max + "°"],
        ["Moon clearance", site.moon_min + "°"],
        [
          "Visit limit",
          site.max_visit_min + " min" + (v.over_limit ? " · exceeded" : ""),
        ],
        ["Instrument", v.precision?.status || "Not supplied"],
        [
          "Depth precision",
          v.precision?.depth_error_ppm == null
            ? "Withheld"
            : fmt(v.precision.depth_error_ppm, 1) + " ppm",
        ],
        ["Completed exposures", v.precision?.complete ?? "Unknown"],
      ]);
      if (v.precision?.history)
        small(
          ledger,
          v.precision.history.status +
            " · " +
            fmt(v.precision.history.rms_ppm) +
            " ppm",
        );
    }
    small(
      area,
      "Forecast only · 95% centre span " +
        fmt(w.span_min, 2) +
        " min. No weather, terrain or reservation included.",
    );
    if (r.visits.length > 1) {
      const choice = more(area, "Compare all nights");
      table(
        choice,
        "Predicted visits",
        ["Site", "Event", "Midpoint at site", "Coverage"],
        r.visits.map((q) => [
          button(q.site, () => {
            where.value = q.observatory;
            when.value = q.window;
            render();
            where.focus();
          }),
          title(r.windows[q.window]),
          q.mid ? local(q.mid) : "Unavailable",
          q.status,
        ]),
      );
    }
  }
  where.onchange = when.onchange = render;
  render();
  if (!meta.example || r.windows.length > 1) {
    const test = more(p, "Check later timings without refitting");
    const input = meta.example
      ? null
      : upload(test, "lateClock", "Later timings · JSON");
    compare(
      test,
      "Check against forecast",
      "testLater",
      meta,
      "later",
      async () => (input ? { file: await read(input.files[0]) } : {}),
      (out, v) =>
        table(
          out,
          "Later timings",
          ["Prediction", "Difference", "Inside centre interval"],
          v.later.map((q) => [
            title(q),
            fmt(q.delta_min, 2) + " min",
            q.inside ? "Yes" : "No",
          ]),
        ),
    );
  }
}
