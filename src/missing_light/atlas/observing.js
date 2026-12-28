// A destination is a route, never a scientific join between unrelated targets.
function observingDesk(s) {
  const {
    page,
    task,
    field,
    file,
    upload,
    collect,
    read,
    group,
    control,
    submit,
    start,
    request,
    download,
    block,
    small,
    more,
    detailed,
    draw,
    span,
    scale,
    track,
    nearest,
    fmt,
  } = s;
  const destinations = {
    forecast: [
      "Night plan",
      [
        ["plan", "Compare two sites"],
        ["civil", "Cross the clock change"],
      ],
      ["campaign", "timing", "target"],
    ],
    campaign: [
      "Campaign or archive search",
      [
        ["campaign", "Freeze simulated forecast"],
        ["archive", "Search earlier exposures"],
      ],
      ["instruments", "challenge", "history"],
    ],
    instruments: [
      "Joint study",
      [
        ["combined", "Fit two instruments"],
        ["eccentric", "Compare eccentric orbits"],
        ["colour", "Change the passband"],
      ],
      ["timing", "fit", "field"],
    ],
    timing: [
      "Variations, binary or observer timings",
      [
        ["pair", "Test later epochs"],
        ["timing", "Combine observers"],
        ["offset", "Shift one clock"],
        ["binary", "Test a moving host"],
      ],
      ["forecast", "orbital", "instruments"],
    ],
    orbital: [
      "Orbit or profile study",
      [
        ["phase", "Measure orbital light"],
        ["binary", "Compare eclipses"],
        ["twins", "Try equal depths"],
        ["profiles", "Compare silhouettes"],
      ],
      ["variability", "timing", "discrimination"],
    ],
  };
  const section = (p, title) => {
    const box = block(p, "instrument");
    box.append(node("h3", title));
    return box;
  };
  function pick(p, id, label, items, drawItem) {
    const list = field(
      p,
      id,
      label,
      "0",
      s.menu(items, (x) => x.label),
    );
    const detail = block(p, "visitDetails");
    function show() {
      detail.replaceChildren();
      drawItem(detail, items[+list.value], +list.value);
    }
    list.onchange = show;
    show();
    return list;
  }
  function compare(p, label, id, meta, op, params, render) {
    const out = block(p, "branchResult");
    const run = submit(
      label,
      async () => {
        const { result } = await request(op, {
          id: meta.id,
          ...(await params()),
        });
        const next = node("div");
        render(next, result);
        out.replaceChildren(next);
        out.tabIndex = -1;
        out.focus({ preventScroll: true });
        out.scrollIntoView({ block: "nearest" });
        return "Comparison only · original study unchanged";
      },
      id,
    );
    out.before(run);
  }
  // Point spacing uses physical coordinates. Never interpolate across gaps.
  function plot(
    p,
    label,
    rows,
    id,
    units,
    describe,
    domain = null,
    boundary = null,
    linked = null,
  ) {
    if (!rows.length) {
      small(p, "No supported samples for this comparison.");
      return;
    }
    const lanes = linked?.lanes || [];
    const g = draw(p, label, 222 + lanes.length * 102),
      limits = domain || span(rows.map((r) => r.x)),
      extent = span(
        rows.flatMap((r) => [r.y - (r.e || 0), r.y + (r.e || 0), r.model]),
      );
    const x = scale(limits, 102, 795),
      y = scale(extent, 169, 26);
    for (const v of extent) {
      g.line(98, y(v), 800, y(v));
      g.text(91, y(v) + 5, fmt(v, 2), "end");
    }
    if (extent[0] < 0 && extent[1] > 0)
      g.line(98, y(0), 800, y(0), "contactMark");
    if (boundary != null) {
      g.line(x(boundary), 18, x(boundary), 179, "contactMark");
      g.text(x(boundary) - 5, 16, "Fit ←", "end");
      g.text(x(boundary) + 5, 16, "→ Test");
    }
    g.text(102, 203, fmt(limits[0]));
    g.text(448, 203, units, "middle");
    g.text(795, 203, fmt(limits[1]), "end");
    for (const r of rows) {
      if (r.e) g.line(x(r.x), y(r.y - r.e), x(r.x), y(r.y + r.e), "whisker");
      if (Number.isFinite(r.model))
        g.line(x(r.x) - 3, y(r.model), x(r.x) + 3, y(r.model), "marker");
      g.dot(
        x(r.x),
        y(r.y),
        rows.length > 150 ? 1.8 : 3.1,
        r.open ? "rivalDot" : "datum",
      );
    }
    // The selected cycle stays under one cursor even when a value is missing.
    const cursors = lanes.map(({ name, series }, index) => {
      const top = 230 + index * 102;
      const limits = span(
        series.flatMap((v) => (v ? [v[0] - v[1], v[0] + v[1]] : [])),
      );
      const vertical = scale(limits, top + 70, top + 12);
      g.text(102, top, name);
      for (const h of limits) {
        g.text(90, vertical(h) + 4, fmt(h, 1), "end");
        g.line(98, vertical(h), 800, vertical(h));
      }
      if (boundary != null)
        g.line(x(boundary), top + 7, x(boundary), top + 76, "contactMark");
      for (const [i, q] of rows.entries()) {
        const value = series[i];
        if (!value) continue;
        const [mid, err] = value;
        g.line(
          x(q.x),
          vertical(mid - err),
          x(q.x),
          vertical(mid + err),
          "whisker",
        );
        g.dot(x(q.x), vertical(mid), 2.7, q.open ? "rivalDot" : "datum");
      }
      return g.line(0, top + 5, 0, top + 78, "hairline");
    });
    const initial = Math.max(
      0,
      rows.findIndex((q) => q.x === linked?.current),
    );
    const halo = g.dot(0, 0, 7, "probeRing");
    const reading = block(p, "probeText");
    const slider = track(
      p,
      "Select a sample · " + label,
      rows.length,
      id,
      initial,
      show,
    );
    function show(i) {
      const r = rows[i];
      halo.setAttribute("cx", x(r.x));
      halo.setAttribute("cy", y(r.y));
      if (linked) linked.current = r.x;
      for (const line of cursors)
        for (const k of ["x1", "x2"]) line.setAttribute(k, x(r.x));
      const text = describe(r, i);
      reading.textContent = text;
      slider.setAttribute("aria-valuetext", text);
    }
    g.pick((a, b) => {
      const i = rows.indexOf(
        nearest(rows, (r) => Math.hypot(x(r.x) - a, b > 212 ? 0 : y(r.y) - b)),
      );
      slider.value = i;
      show(i);
    });
    show(initial);
  }
  const kit = { ...s, section, pick, compare, plot };
  const renderers = {
    forecast: nightDesk,
    campaign: followDesk,
    instruments: jointDesk,
    timing: timingDesk,
    orbital: lightDesk,
  };
  for (const [key, [title, examples, related]] of Object.entries(
    destinations,
  )) {
    task(key).classList.add("observing");
    page(
      key,
      (p) => {
        p.append(
          group(
            ...examples.map(([choice, label], i) =>
              submit(
                label,
                () => start(key, { example: true, choice }),
                key + "-" + choice,
                i === 0,
              ),
            ),
          ),
        );
        const own = more(p, "Use my files · " + title);
        const plan = upload(own, key + "Input", title + " · JSON");
        const files =
          key === "forecast"
            ? null
            : upload(
                own,
                key + "Tables",
                "Referenced tables only · if required",
                true,
              );
        let zip, receipt;
        if (key === "forecast") {
          const attached = more(own, "Use a measured contact clock");
          zip = file(attached, "nightZip", "Verified measurement case", ".zip");
          receipt = field(
            attached,
            "nightDigest",
            "Independent manifest SHA-256",
          );
        }
        small(
          own,
          "Keep the study private. Check the target, units and BJD_TDB clock. File names must match the plan.",
        );
        own.append(
          submit(
            key === "campaign" ? "Freeze campaign or run search" : "Run study",
            async () =>
              start(key, {
                file: await read(plan.files[0]),
                files: files ? await collect(files) : [],
                ...(zip?.files.length
                  ? {
                      case: await read(zip.files[0]),
                      expect: receipt.value.trim(),
                    }
                  : {}),
              }),
            key + "Run",
          ),
        );
      },
      (p, r, meta) => {
        const view = r.format.split("-")[0];
        const origin = r.plan || r;
        small(
          p,
          origin.target + "  /  " + origin.clock + "  /  " + meta.study,
          "studyOrigin",
        );
        renderers[key](kit, p, r, meta);
        const end = block(p, "studyExit");
        detailed(end, view, r);
        end.append(
          submit(
            "Save private result",
            () => download("save-result", {}, meta),
            key + "Save",
          ),
        );
        small(end, "Open a related task · each keeps its own inputs");
        const links = block(end, "cluster");
        for (const k of related) control(links, k);
      },
    );
  }
}
