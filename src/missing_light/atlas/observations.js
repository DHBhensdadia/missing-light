// Keep every measurement on its own scale, with the model evaluated at that sample.
function jointDesk(s, p, r, meta) {
  const {
    pick,
    field,
    small,
    section,
    fmt,
    table,
    compare,
    detailed,
    plot,
    span,
    draw,
    scale,
    more,
  } = s;
  function summary(host, d) {
    small(
      host,
      d.physical
        ? "Physical estimates conditional on this model"
        : "Physical estimates withheld",
      d.physical ? "condition" : "caution",
    );
    if (d.flags.length) small(host, d.flags.join(" · "), "caution");
    table(
      host,
      "Orbit alternatives",
      ["Cycles", "Period · d", "Eccentricity", "Δ χ²", "Fit"],
      d.fits.map((f) => [
        f.cycles,
        fmt(f.period_days, 7),
        fmt(f.e),
        fmt(f.delta, 2),
        f.converged ? "Converged" : "Unsettled",
      ]),
    );
  }
  summary(p, r);
  if (r.fits.length)
    pick(
      p,
      "solutionIndex",
      "Inspect solution",
      r.fits.map((f) => ({
        ...f,
        label:
          f.cycles +
          " cycles · " +
          fmt(f.period_days, 7) +
          " d · e " +
          fmt(f.e),
      })),
      (host, f) => {
        if (f.flags.length) small(host, f.flags.join(" · "), "caution");
        const photo = section(host, "Light at the two visits"),
          domain = span(r.tables.flatMap((t) => t.times));
        small(
          photo,
          "Baseline-corrected flux in ppm · short bars mark the model. Select any exposure to inspect the original flux.",
        );
        f.visits.forEach((v, i) => {
          const t = r.tables[i];
          small(
            photo,
            v.id +
              " · " +
              v.band +
              " / " +
              r.plan.visits[i].bjd_tdb +
              " BJD_TDB",
            "condition",
          );
          plot(
            photo,
            v.id,
            t.times.map((x, j) => ({
              x,
              y: v.observed_ppm[j],
              original: t.ppm[j],
              model: v.model_ppm[j],
              cadence: t.cadences[j],
            })),
            "jointFlux" + i,
            "Visit offset · min",
            (q) =>
              "Cadence " +
              q.cadence +
              " / " +
              fmt(q.x) +
              " min · original " +
              fmt(q.original, 1) +
              " / corrected " +
              fmt(q.y, 1) +
              " ppm · fit " +
              fmt(q.model, 1) +
              " ppm",
            domain,
          );
        });
        const rv = section(host, "Stellar velocity");
        if (!f.velocity?.samples?.length) {
          small(
            rv,
            "No usable velocities. Flux alone can leave the cycle count ambiguous.",
          );
          return;
        }
        small(
          rv,
          "Original velocities in m/s, grouped by instrument. Bars include its zero point and fitted activity.",
        );
        for (const [j, a] of r.plan.instruments.entries()) {
          const rows = f.velocity.samples.filter(
            (t) => t.instrument === a.name,
          );
          const offset = f.velocity.offsets?.find(
            (t) => t.instrument === a.name && t.term === "offset",
          );
          small(
            rv,
            a.name +
              " · " +
              (offset
                ? "offset " + fmt(offset.value, 2) + " m/s"
                : "offset unavailable"),
            offset ? "condition" : "caution",
          );
          plot(
            rv,
            a.name,
            rows.map((t) => ({
              ...t,
              x: t.phase,
              y: t.velocity_ms,
              e: t.error_ms,
              model:
                offset && Number.isFinite(t.residual_ms)
                  ? t.velocity_ms - t.residual_ms
                  : null,
            })),
            "velocity" + j,
            "Orbital phase",
            (q) =>
              q.id +
              " · " +
              q.bjd_tdb +
              " BJD_TDB / " +
              fmt(q.y, 2) +
              " ± " +
              fmt(q.e, 2) +
              " m/s · residual " +
              fmt(q.residual_ms, 2) +
              " m/s",
            [0, 1],
          );
        }
        if (f.velocity.flags?.length)
          small(rv, f.velocity.flags.join(" · "), "caution");
      },
    );
  if (r.plan.instruments.length) {
    const alt = more(p, "Test a different instrument set");
    const i = field(alt, "omitInstrument", "Exclude from proposed fit", "-1", [
      ["-1", "All velocities"],
      ...s.menu(r.plan.instruments, (x) => x.name),
    ]);
    compare(
      alt,
      "Refit without selection",
      "compareRV",
      meta,
      "exclude",
      () => ({ index: +i.value }),
      (out, q) => {
        small(
          out,
          "Separate fit · " +
            q.plan.instruments.length +
            " velocity instruments remain",
        );
        summary(out, q);
        detailed(out, "joint", q, "Inspect alternate fit");
      },
    );
  }
  if (!r.imaging) {
    small(p, "No contrast observations supplied.");
    return;
  }
  const box = section(p, "Where imaging constrains a neighbour");
  const trials = r.imaging.trials,
    segs = r.plan.imaging.segments;
  const known = trials.filter((t) => t.delta_mag != null);
  small(
    box,
    trials.filter((t) => t.limit_mag == null).length +
      " of " +
      trials.length +
      " outside coverage. " +
      (trials.length - known.length) +
      " without a colour are omitted from the plot. Open circles lack limits.",
  );
  small(
    box,
    "Unsupported weight · " +
      fmt(r.imaging.uncovered) +
      " / " +
      fmt(r.imaging.total) +
      " in the supplied population.",
  );
  const g = draw(box, "Contrast limits and trial neighbours", 230),
    all = segs.flat(),
    x = scale(
      span([...all.map((t) => t[0]), ...trials.map((t) => t.arcsec)]),
      66,
      789,
    ),
    y = scale(
      span([...all.map((t) => t[1]), ...trials.map((t) => t.delta_mag)]),
      41,
      180,
    );
  for (const line of segs)
    g.g("polyline", {
      points: line.map(([a, b]) => x(a) + "," + y(b)).join(" "),
      class: "starTrack",
      fill: "none",
    });
  g.text(8, 18, "Δ mag ↓");
  const xd = span([...all.map((t) => t[0]), ...trials.map((t) => t.arcsec)]),
    yd = span([...all.map((t) => t[1]), ...known.map((t) => t.delta_mag)]);
  for (const v of xd) g.text(x(v), 212, fmt(v), "middle");
  for (const v of yd) g.text(54, y(v) + 5, fmt(v, 1), "end");
  g.text(414, 216, "Separation · arcsec", "middle");
  for (const t of known)
    g.dot(
      x(t.arcsec),
      y(t.delta_mag),
      4,
      t.limit_mag == null ? "rivalDot" : "datum",
    );
  const ring = g.dot(0, 0, 9, "probeRing");
  const pickTrial = pick(
    box,
    "contrastTrial",
    "Companion trial",
    trials.map((t) => ({ ...t, label: t.name + " · " + fmt(t.arcsec) + "″" })),
    (out, t) => {
      ring.setAttribute(
        "visibility",
        t.delta_mag == null ? "hidden" : "visible",
      );
      ring.setAttribute("cx", x(t.arcsec));
      ring.setAttribute("cy", y(t.delta_mag));
      small(
        out,
        t.status +
          " · Δ " +
          fmt(t.delta_mag) +
          " mag · " +
          (t.limit_mag == null
            ? "No exclusion outside the measured segments"
            : "Limit " + fmt(t.limit_mag) + " mag"),
        t.limit_mag == null ? "caution" : "condition",
      );
    },
  );
  g.pick((a, b) => {
    if (!known.length) return;
    pickTrial.value = trials.indexOf(
      s.nearest(known, (t) => Math.hypot(a - x(t.arcsec), b - y(t.delta_mag))),
    );
    pickTrial.onchange();
  });
}

function timingDesk(s, p, r, meta) {
  const {
    pick,
    field,
    small,
    section,
    fmt,
    table,
    compare,
    detailed,
    plot,
    more,
  } = s;
  if (r.mode === "timing") {
    const box = section(
      p,
      r.revision ? "Independent timing prediction" : "Clock revision withheld",
    );
    const pred = r.revision?.prediction;
    if (pred)
      small(
        box,
        "Cycle " +
          pred.cycle +
          " · " +
          pred.bjd_tdb +
          " BJD_TDB ± " +
          fmt(pred.sigma_min) +
          " min",
        "condition",
      );
    if (r.flags.length) small(box, r.flags.join(" · "), "caution");
    plot(
      box,
      "Observer residuals",
      r.records.map((t) => ({
        ...t,
        x: t.cycle,
        y: t.oc_min,
        e: t.error_min,
        open: !!t.issue,
      })),
      "clockRecord",
      "Cycle · observed minus calculated (min)",
      (q) =>
        q.observer +
        " / " +
        q.source +
        " · " +
        fmt(q.y, 2) +
        " ± " +
        fmt(q.e, 2) +
        " min · " +
        q.bjd_tdb +
        " BJD_TDB",
    );
    table(
      box,
      "Clock comparison",
      ["Observers", "In common", "Offset · min", "Error · min"],
      r.offsets.map((t) => [
        t.first + " − " + t.second,
        t.count,
        fmt(t.offset_min),
        fmt(t.error_min),
      ]),
    );
    return;
  }
  if (r.tests) {
    const box = section(p, "Moving host or eclipse alias?");
    small(
      box,
      "Unmasked eclipses can produce a false period. Require support across separate revolutions.",
      "caution",
    );
    pick(
      box,
      "hostTest",
      "Search",
      Object.entries(r.tests).map(([label, v]) => ({
        ...v,
        label: label + " · " + v.matches + " matches",
      })),
      (out, q) => {
        const lead = q.grid[0];
        small(
          out,
          "Leading trial · " +
            fmt(lead.period) +
            " d / " +
            lead.passed +
            " crossings passed out of " +
            lead.supported +
            " supported.",
          lead.match ? "condition" : "caution",
        );
        if (lead.events.length)
          pick(
            out,
            "binaryVisit",
            "Revolution",
            lead.events.map((e) => ({
              ...e,
              label: "Cycle " + e.cycle + " · " + e.masked + " eclipse samples",
            })),
            (pane, e) => {
              small(
                pane,
                "Open points fall inside the eclipse guard. Only the unmasked control uses those samples. Bars mark the geometric loss.",
              );
              plot(
                pane,
                "Moving crossing",
                e.hours.map((x, i) => ({
                  x,
                  y: e.loss_ppm[i],
                  open: e.eclipse[i],
                  model: e.model_ppm[i],
                  cadence: e.cadences[i],
                })),
                "binaryPoint",
                "Hours · loss in ppm",
                (a) =>
                  a.cadence +
                  " · " +
                  fmt(a.x) +
                  " h · " +
                  fmt(a.y, 1) +
                  " ppm" +
                  (a.open ? " · eclipse guard" : ""),
              );
            },
          );
        table(
          more(out, "Inspect all trial trajectories"),
          "Trial trajectories",
          ["Period · d", "Offset · d", "Supported", "Passed", "Score"],
          q.grid.map((t) => [
            fmt(t.period),
            fmt(t.offset),
            t.supported,
            t.passed,
            fmt(t.score),
          ]),
        );
      },
    );
    return;
  }
  small(
    p,
    "Fit through " +
      r.plan.train_through +
      " BJD_TDB. Later residuals test each prediction. No stability inference beyond the simulated interval.",
    "condition",
  );
  pick(
    p,
    "planetSeries",
    "Timing series",
    r.planets.map((t) => ({ ...t, label: t.name })),
    (out, t, j) => {
      const box = section(out, "Observed minus calculated");
      const options = Object.entries(t.clocks).map(([label, v]) => ({
        ...v,
        label,
      }));
      for (const f of r.comparison?.fits || [])
        if (f.clocks?.[j])
          options.push({
            ...f.clocks[j],
            label: "Dynamical comparison · " + f.name,
          });
      const linked = { current: null };
      pick(box, "timingMode", "Model and corrections", options, (room, m) => {
        if (m.reason) {
          small(room, m.reason, "caution");
          return;
        }
        const rows = m.points.map((a) => ({
          ...a,
          x: a.cycle,
          y: a.residual_min,
          e: a.error_min,
          open: !a.early,
        }));
        const late = rows.filter((a) => a.open),
          early = rows.filter((a) => !a.open);
        const limit =
          late.length && early.length
            ? (Math.max(...early.map((a) => a.x)) +
                Math.min(...late.map((a) => a.x))) /
              2
            : null;
        small(
          room,
          "Open marks test the earlier fit. " +
            late.length +
            " later events · RMS " +
            fmt(m.test_rms) +
            " min.",
        );
        const bySource = new Map(t.rows.map((row) => [row.source, row]));
        linked.lanes = [
          ["Duration · min", "duration"],
          ["Observed depth · ppm", "depth"],
        ]
          .map(([name, k]) => ({
            name,
            series: rows.map((a) => bySource.get(a.source)?.[k]),
          }))
          .filter((row) => row.series.some(Boolean));
        if (linked.current != null && !rows.some((a) => a.x === linked.current))
          small(
            room,
            "The prior selection is absent in this fit. Showing the first available epoch.",
            "caution",
          );
        plot(
          room,
          "Clock residuals",
          rows,
          "observedCycle",
          "Cycle · residual in minutes",
          (q) => {
            const a = t.rows.find((v) => v.source === q.source);
            return (
              q.source +
              " · cycle " +
              q.cycle +
              " · " +
              a.setting +
              " · " +
              a.bjd_tdb +
              " BJD_TDB / " +
              (q.early ? "fit" : "test") +
              " · " +
              fmt(q.y) +
              " ± " +
              fmt(q.e) +
              " min · prediction error " +
              fmt(q.prediction_error_min) +
              " min · duration " +
              fmt(a?.duration?.[0], 1) +
              " min · depth " +
              fmt(a?.depth?.[0], 1) +
              " ppm"
            );
          },
          null,
          limit,
          linked,
        );
      });
      const omit = more(box, "Test a missing cycle"),
        events = r.plan.planets[j].events;
      const row = field(
        omit,
        "omitEpoch",
        "Leave out",
        "0",
        s.menu(events, (v) => "Cycle " + v.cycle + " / " + v.source),
      );
      compare(
        omit,
        "Refit without epoch",
        "compareEpoch",
        meta,
        "omit",
        () => ({ index: j, row: +row.value }),
        (target, d) => {
          const z = d.planets[j];
          small(
            target,
            z.rows.length +
              " epochs remain. Original times and cutoff preserved.",
          );
          table(
            target,
            "Prediction after omission",
            ["Clock", "Later count", "Test RMS · min"],
            Object.entries(z.clocks).map(([name, q]) => [
              name,
              q.test_count,
              q.reason || fmt(q.test_rms),
            ]),
          );
          detailed(target, "dynamics", d, "Inspect omission report");
        },
      );
    },
  );
  if (r.comparison) {
    const d = r.comparison,
      box = section(p, "Orbit families");
    small(
      box,
      "Ranked on earlier epochs only. Check the later χ² separately. Close fits · " +
        (d.near?.join(", ") || "none"),
    );
    if (d.reason) small(box, d.reason, "caution");
    if (d.fits.length)
      table(
        box,
        "Earlier and later epochs",
        ["Family", "Fit χ²", "Test χ²", "Step check · min", "Energy drift"],
        d.fits.map((f) => [
          f.name,
          fmt(f.train),
          fmt(f.test),
          fmt(f.step_min),
          f.energy_drift?.toExponential(2),
        ]),
      );
    for (const q of d.rejected) small(box, q.name + " · " + q.reason);
  }
}

function lightDesk(s, p, r, meta) {
  const { pick, small, section, fmt, table, compare, detailed, plot, more } = s;
  if (r.visits) {
    const box = section(p, "Competing silhouettes");
    small(
      box,
      "Repeated across visits · " +
        (r.repeated.map((v) => v.name).join(", ") || "none") +
        ". Shape matches require independent confirmation.",
    );
    pick(
      box,
      "profileVisit",
      "Window",
      r.visits.map((v) => ({ ...v, label: v.name })),
      (out, v) => {
        if (v.reason) {
          small(out, v.reason, "caution");
          return;
        }
        small(
          out,
          (v.preference || "Unresolved") +
            (v.sensitive ? " · sensitive to baseline" : "") +
            (v.control ? " · comparison light available" : ""),
          "condition",
        );
        pick(
          out,
          "shapeOrder",
          "Baseline order",
          v.fits.map((t) => ({ ...t, label: String(t.order) })),
          (pane, t) => {
            if (!t.rows.length) {
              small(pane, "No supported fit");
              return;
            }
            const best = t.rows[0];
            small(
              pane,
              "Bars show " + best.name + " at the original sample times.",
            );
            plot(
              pane,
              "Local profile",
              v.table.times.map((x, i) => ({
                x,
                y: v.table.ppm[i],
                model: best.model[i],
              })),
              "profileFrame",
              "Time · min / flux · ppm",
              (q) =>
                fmt(q.x) +
                " min · observed " +
                fmt(q.y, 1) +
                " / fitted " +
                fmt(q.model, 1) +
                " ppm",
            );
            table(
              pane,
              "Shape alternatives",
              ["Shape", "Δ score", "Trials"],
              t.rows.map((q) => [q.name, fmt(q.delta), q.trials]),
            );
          },
        );
      },
    );
    return;
  }
  const box = section(p, "Light through one orbit");
  function terms(out, f) {
    if (f.reason) {
      small(out, f.reason, "caution");
      return;
    }
    table(
      out,
      "Components",
      ["Component", "Amplitude · ppm", "Error · ppm", "Support"],
      f.components.map((t) => [
        t.name,
        fmt(t.value, 1),
        fmt(t.error, 1),
        t.reason || (t.supported ? "Supported" : "Unresolved"),
      ]),
    );
  }
  small(
    box,
    "Survives both baseline orders · " + (r.stable.join(", ") || "none"),
    "condition",
  );
  pick(
    box,
    "lightOrder",
    "Baseline order",
    r.fits.map((f) => ({ ...f, label: String(f.order) })),
    (out, f) => {
      if (!f.reason) {
        small(
          out,
          "Only measured bins are shown. Bars mark the fitted signal. Phase wraps at −0.15.",
        );
        plot(
          out,
          "Phase averages",
          f.bins.map((q) => ({ ...q, x: q.phase, y: q.flux, e: q.error })),
          "phaseReading",
          "Phase / corrected flux · ppm",
          (q) =>
            "Phase " +
            fmt(q.phase) +
            " · " +
            q.count +
            " samples · " +
            fmt(q.flux, 1) +
            " ± " +
            fmt(q.error, 1) +
            " ppm",
          [-0.15, 0.85],
        );
      }
      terms(out, f);
    },
  );
  const alt = section(p, "Challenge the interpretation");
  for (const [op, label] of [
    ["alias", "Match rotation to orbit"],
    ["sparse", "Keep first 28 cadences"],
  ]) {
    compare(
      alt,
      label,
      op + "Light",
      meta,
      op,
      () => ({}),
      (out, d) => {
        small(
          out,
          "Both orders · " + (d.stable.join(", ") || "no stable components"),
          "condition",
        );
        terms(out, d.fits[0]);
        detailed(
          out,
          "light",
          d,
          "Inspect " + (op === "alias" ? "rotation" : "sparse") + " report",
        );
      },
    );
  }
  const e = r.eclipses;
  const pair = more(p, "Compare alternating eclipses");
  small(
    pair,
    e.verdict +
      " · " +
      e.paired +
      " measured pairs. Depth does not establish which star was eclipsed.",
  );
  table(
    pair,
    "Eclipse pairs",
    ["Cycle", "A depth · ppm", "B depth · ppm"],
    e.pairs.map((t) => [
      t.cycle,
      ...[t.A, t.B].map((q) => q?.reason || fmt(q?.depth?.[0], 1)),
    ]),
  );
}
