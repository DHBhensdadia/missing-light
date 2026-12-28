// Pixel centres are zero-based. Detector row zero is at the bottom of every plate.
function detectorPlate(parent, info, title, move, current) {
  const figure = node("figure", null, "stamp");
  const canvas = node("canvas"),
    caption = node("figcaption", title);
  const { nx, ny } = info;
  canvas.width = canvas.height = 800;
  canvas.tabIndex = 0;
  canvas.setAttribute("role", "img");
  canvas.setAttribute(
    "aria-label",
    title +
      ". Use arrow keys or the column and row controls to inspect detector cells.",
  );
  figure.append(caption, canvas);
  parent.append(figure);
  const ctx = canvas.getContext("2d");
  const step = 690 / Math.max(nx, ny),
    left = 420 - (step * nx) / 2,
    bottom = 380 + (step * ny) / 2;
  const cx = (x) => left + (x + 0.5) * step,
    cy = (y) => bottom - (y + 0.5) * step;
  const clamp = (n, size) => Math.max(0, Math.min(size - 1, n));
  canvas.onclick = (e) => {
    const r = canvas.getBoundingClientRect();
    move(
      clamp(
        Math.floor((((e.clientX - r.left) * 800) / r.width - left) / step),
        nx,
      ),
      clamp(
        Math.floor((bottom - ((e.clientY - r.top) * 800) / r.height) / step),
        ny,
      ),
    );
  };
  canvas.onkeydown = (e) => {
    const d = {
      ArrowLeft: [-1, 0],
      ArrowRight: [1, 0],
      ArrowDown: [0, -1],
      ArrowUp: [0, 1],
    }[e.key];
    if (!d) return;
    e.preventDefault();
    const { x, y } = current();
    move(clamp(x + d[0], nx), clamp(y + d[1], ny));
  };
  function paint(
    data,
    limit,
    mask = [],
    stars = [],
    trail = [],
    signed = false,
  ) {
    const mono =
      document.documentElement.dataset.theme === "mono" ||
      matchMedia("(forced-colors:active)").matches;
    const paper = document.documentElement.dataset.theme === "paper" || mono;
    ctx.fillStyle = paper ? "#f6f4ee" : "#0b1016";
    ctx.fillRect(0, 0, 800, 800);
    const ink = paper ? "#202630" : "#c4cfd7";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.font = "30px ui-monospace,monospace";
    const line = (x, y, u, v, color, w = 2) => {
      ctx.beginPath();
      ctx.strokeStyle = color;
      ctx.lineWidth = w;
      ctx.moveTo(x, y);
      ctx.lineTo(u, v);
      ctx.stroke();
    };
    const pixels = new Set(mask);
    for (let i = 0; i < nx * ny; i++) {
      const x = i % nx,
        y = Math.floor(i / nx),
        a = left + x * step,
        b = bottom - (y + 1) * step;
      const value = data?.[i],
        valid = Number.isFinite(value);
      // Shared arcsinh display stretch. Zero and the normalization never follow a cursor.
      const u = valid
        ? Math.asinh((160 * Math.abs(value)) / limit) / Math.asinh(160)
        : 0;
      const stops = mono
        ? [
            [20, 20, 20],
            [120, 120, 120],
            [255, 255, 255],
          ]
        : value < 0
          ? [
              [14, 22, 32],
              [54, 99, 126],
              [177, 225, 246],
            ]
          : [
              [14, 22, 32],
              [157, 103, 77],
              [255, 243, 196],
            ];
      const k = u > 0.5 ? 1 : 0,
        m = u * 2 - k;
      const rgb = stops[k].map((q, j) =>
        Math.round(q * (1 - m) + m * stops[k + 1][j]),
      );
      ctx.fillStyle = valid ? "rgb(" + rgb.join(",") + ")" : "#202a35";
      ctx.fillRect(a, b, step + 0.2, step + 0.2);
      ctx.strokeStyle = "rgba(227,234,240,.13)";
      ctx.lineWidth = 1;
      ctx.strokeRect(a, b, step, step);
      if (!valid) {
        line(a + 3, b + 3, a + step - 3, b + step - 3, "#9dabb6");
        line(a + 3, b + step - 3, a + step - 3, b + 3, "#9dabb6");
      } else if ((signed || mono) && step > 26 && u > 0.15) {
        ctx.fillStyle = u > 0.72 ? "#10151d" : "#fff";
        ctx.fillText(value < 0 ? "−" : "+", cx(x), cy(y));
      }
    }
    for (const i of pixels) {
      const x = i % nx,
        y = Math.floor(i / nx),
        a = left + x * step,
        b = bottom - (y + 1) * step;
      const border = (...xy) => {
        line(...xy, "#10151d", 7);
        line(...xy, "#effaff", 3);
      };
      if (!x || !pixels.has(i - 1)) border(a, b, a, b + step);
      if (x === nx - 1 || !pixels.has(i + 1))
        border(a + step, b, a + step, b + step);
      if (!pixels.has(i + nx)) border(a, b, a + step, b);
      if (!pixels.has(i - nx)) border(a, b + step, a + step, b + step);
    }
    ctx.fillStyle = ink;
    for (const k of new Set([0, Math.floor(nx / 2), nx - 1]))
      ctx.fillText(String(k), cx(k), bottom + 35);
    for (const k of new Set([0, Math.floor(ny / 2), ny - 1]))
      ctx.fillText(String(k), left - 34, cy(k));
    for (const star of stars)
      if (star.on_stamp) {
        ctx.beginPath();
        ctx.arc(
          cx(star.x),
          cy(star.y),
          Math.max(10, step * 0.26),
          0,
          Math.PI * 2,
        );
        ctx.lineWidth = 7;
        ctx.strokeStyle = "#0f1921";
        ctx.stroke();
        ctx.lineWidth = 3;
        ctx.strokeStyle = "#fef8dc";
        ctx.stroke();
        ctx.fillStyle = "#fff";
        ctx.strokeStyle = "#10151d";
        ctx.lineWidth = 6;
        const x = Math.max(115, Math.min(680, cx(star.x))),
          y = cy(star.y) - Math.max(23, step * 0.49);
        if (!parent.classList.contains("triptych")) {
          ctx.strokeText(star.id, x, y, 150);
          ctx.fillText(star.id, x, y, 150);
        }
      }
    for (const q of trail) {
      ctx.fillStyle = "#e4edf7";
      ctx.beginPath();
      ctx.arc(cx(q[0]), cy(q[1]), 4, 0, Math.PI * 2);
      ctx.fill();
    }
    const { x, y } = current();
    for (const [w, color] of [
      [9, "#10151d"],
      [4, "#ffcd87"],
    ]) {
      ctx.strokeStyle = color;
      ctx.lineWidth = w;
      ctx.strokeRect(
        cx(x) - step * 0.42,
        cy(y) - step * 0.42,
        step * 0.84,
        step * 0.84,
      );
    }
  }
  return paint;
}
function detectorViews(s) {
  const {
    handlers,
    task,
    stored,
    group,
    submit,
    field,
    block,
    output,
    report,
    route,
    perform,
    fmt,
    pct,
    track,
    sourceFiles,
    table,
    draw,
    scale,
    span,
    more,
    request,
    refresh,
  } = s;
  const entry = task("field"),
    place = task("source");
  stored("field", ["field", "aperture"]);
  stored("source", ["field"]);
  const selection = field(entry, "sampleScene", "Simulated field", "localize", [
    ["localize", "A diluted eclipse"],
    ["moving", "A source in motion"],
    ["detector", "Moving source · no sky registration"],
    ["unresolved", "Coincident catalogue entries"],
    ["missing", "Missing catalogue source"],
  ]);
  entry.append(
    group(
      submit(
        "Open simulation",
        () => perform("field", "field", { example: selection.value }),
        "loadScene",
        true,
      ),
      button("Missing-light location →", () => route("source")),
    ),
  );
  sourceFiles(
    "field",
    "field",
    "Open a pixel or localization study",
    "For sky comparison select the localization JSON as the study. Attach its pixel study and all referenced FITS files. A pixel study alone works for aperture measurements.",
  );
  place.append(
    group(
      button("Choose pixel field", () => route("field")),
      submit(
        "Open simulated eclipse",
        () => perform("source", "field", { example: "localize" }),
        "loadLocation",
        true,
      ),
    ),
  );
  const out = output("field"),
    location = output("source");
  const waiting =
    "Open a field with a localization study to compare the expected and observed light.";
  location.append(node("p", waiting));
  let original = null,
    draft = null,
    index = 0,
    pos,
    mask,
    paint = [];
  const current = () => pos;
  function move(x, y) {
    pos = { x, y };
    redraw();
  }
  function redraw() {
    for (const render of paint) render();
  }
  new MutationObserver(redraw).observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["data-theme"],
  });
  function coordinates(parent, id, p, drawValues) {
    const box = block(parent, "coordinates");
    for (const [axis, title, bound] of [
      ["x", "Column", p.info.nx],
      ["y", "Row", p.info.ny],
    ]) {
      const input = field(box, id + axis, title, pos[axis], "number");
      input.min = 0;
      input.max = bound - 1;
      input.step = 1;
      input.onchange = () => {
        const n = input.valueAsNumber;
        if (Number.isInteger(n) && n >= 0 && n < bound)
          move(axis === "x" ? n : pos.x, axis === "y" ? n : pos.y);
        else input.value = pos[axis];
      };
      paint.push(() => (input.value = pos[axis]));
    }
    const txt = block(box, "cellValue");
    txt.setAttribute("aria-live", "polite");
    paint.push(() => (txt.textContent = drawValues(pos.y * p.info.nx + pos.x)));
  }
  async function load(item) {
    const parent =
      item.kind === "aperture"
        ? await request("load", { id: item.parent })
        : item;
    original = parent;
    draft = item.kind === "aperture" ? item : null;
    s.pickers.field.value = item.id;
    s.pickers.source.value = parent.id;
    const p = parent.result.pixels;
    index = p.info.center ?? 0;
    pos = { x: Math.floor(p.info.nx / 2), y: Math.floor(p.info.ny / 2) };
    mask = new Set((draft?.result.pixels || p).masks[draft ? 1 : 0]);
    build();
  }
  handlers.field = handlers.source = load;
  function build() {
    paint = [];
    const p = original.result.pixels,
      d = p.info,
      frames = p.frames,
      stars = p.scene?.stars || [];
    const trusted = !!d.coordinates;
    out.replaceChildren(
      node("h2", original.label),
      node(
        "p",
        (d.simulated ? "Simulation · " : "") +
          d.mid_jd +
          " JD TDB · " +
          d.nx +
          " × " +
          d.ny +
          " detector pixels · " +
          d.hours +
          " h",
      ),
    );
    if (!trusted)
      out.append(
        node(
          "p",
          "Detector only · No valid sky registration. Catalogue positions, host estimates and sky coordinates are withheld.",
          "caution",
        ),
      );
    if (p.photometry.tracks.length)
      out.append(
        node(
          "p",
          "Possible moving source. The white trail marks its measured positions. Step through the exposures to follow it.",
          "caution",
        ),
      );
    const plate = block(out, "instrument");
    const body = block(plate, "detectorBody");
    const image = detectorPlate(body, d, "Detector · e⁻/s", move, current);
    const side = block(body, "detectorPanel");
    const clock = node("strong"),
      timing = node("p", null, "keyline");
    side.append(clock, timing);
    const range = track(
      side,
      "Exposure",
      frames.length,
      "frameTime",
      index,
      (i) => {
        index = i;
        redraw();
      },
    );
    const step = (amount) => {
      index = Math.max(0, Math.min(frames.length - 1, index + amount));
      redraw();
    };
    side.append(
      group(
        button("Earlier", () => step(-1)),
        button("Event centre", () => {
          index = d.center;
          redraw();
        }),
        button("Later", () => step(1)),
      ),
    );
    const overlay = field(
      side,
      "starOverlay",
      "Catalogue positions",
      "",
      "checkbox",
    );
    overlay.checked = trusted;
    overlay.parentElement.hidden = !trusted;
    overlay.onchange = redraw;
    const readout = block(side, "nativeReading");
    const idx = () => pos.y * d.nx + pos.x;
    const toggle = button("Change cell", () => {
      const i = idx();
      if (mask.has(i)) mask.delete(i);
      else mask.add(i);
      invalidate();
    });
    const reset = button("Reset to Pipeline", () => {
      mask = new Set(p.masks[0]);
      start.value = "0";
      invalidate();
    });
    const derive = submit(
      "Measure draft",
      async () => {
        draft = await request("aperture", {
          parent: original.id,
          mask: [...mask].sort((a, b) => a - b),
        });
        await refresh();
        s.pickers.field.value = draft.id;
        summary();
        redraw();
        return "Draft saved against " + s.shorten(original.id);
      },
      "measureDraft",
      true,
    );
    toggle.id = "editCell";
    coordinates(plate, "cell", p, (i) => {
      const f = frames[index];
      return (
        (f.flux[i] == null ? "Missing sample" : fmt(f.flux[i], 4)) +
        " ± " +
        fmt(f.errors[i], 4) +
        " e⁻/s · " +
        (mask.has(i) ? "Inside draft" : "Outside draft") +
        (d.sky.includes(i) ? " · sky pixel" : "")
      );
    });
    const start = field(
      plate,
      "maskBase",
      "Copy aperture",
      "0",
      d.masks.map((v, i) => [String(i), v]),
    );
    start.onchange = () => {
      mask = new Set(p.masks[+start.value]);
      invalidate();
    };
    plate.append(
      group(toggle, reset, derive),
      node(
        "p",
        "White edge · draft aperture. Select a cell, then add or remove it. The amber square is shared with the location view. Rows increase upward. Crosses mark missing readings.",
        "keyline",
      ),
    );
    const result = block(out, "draftResult");
    function invalidate() {
      draft = null;
      result.replaceChildren(
        node(
          "p",
          "Edited aperture · Measure the draft to compare depths on common exposures.",
        ),
      );
      redraw();
    }
    function summary() {
      result.replaceChildren();
      const item = draft || original,
        fit = item.result.pixels,
        q = fit.photometry;
      result.append(
        node("h3", draft ? "Pipeline and measured draft" : "Saved apertures"),
      );
      if (q.apertures.length) {
        const plot = draw(
          result,
          "Uncorrected aperture rates by hours from event centre, using common usable samples",
          223,
        );
        const x = scale(span(fit.frames.map((f) => f.hours)), 56, 790);
        const sums = fit.frames
          .filter((f) => f.state === "usable")
          .flatMap((f) => f.sums.slice(0, 2));
        const extent = span(sums),
          y = scale(extent, 174, 30);
        const { line, text, dot } = plot;
        text(56, 17, "Aperture rate · e⁻/s");
        text(790, 17, fit.info.masks.slice(0, 2).join(" / "), "end");
        line(56, 184, 790, 184);
        for (const r of fit.frames)
          if (r.state === "usable")
            r.sums
              .slice(0, 2)
              .forEach((value, i) =>
                dot(x(r.hours), y(value), 2.6, i ? "rivalDot" : "datum"),
              );
        text(56, 211, fmt(fit.frames[0].hours, 2) + " h");
        text(790, 211, fmt(fit.frames.at(-1).hours, 2) + " h", "end");
        for (const v of extent) text(50, y(v) + 5, fmt(v, 0), "end");
        plot.pick((u) => {
          index = fit.frames.indexOf(
            s.nearest(fit.frames, (r) => Math.abs(x(r.hours) - u)),
          );
          redraw();
        });
        table(
          result,
          "Apertures",
          [
            "Mask",
            "Pixels",
            "Raw · ppm",
            "Fit · ppm",
            "σ · ppm",
            "Δ vs Pipeline · ppm",
          ],
          q.apertures.map((a) => {
            const ppm = (v) => (v == null ? "—" : fmt(v * 1e6, 2));
            return [
              a.name,
              a.pixels.length,
              ppm(a.raw_depth),
              ppm(a.depth),
              ppm(a.error),
              a.delta_error == null
                ? ppm(a.delta)
                : ppm(a.delta) + " ± " + ppm(a.delta_error),
            ];
          }),
        );
        result.append(
          node(
            "p",
            q.common +
              " common usable exposures · " +
              q.event +
              " in event. Rates already have the pipeline background removed. The fit keeps the original loss separate from pointing corrections.",
            "keyline",
          ),
        );
        const pointing = more(result, "Pointing correction");
        for (const a of q.apertures)
          pointing.append(
            node(
              "p",
              a.name +
                " · " +
                a.correction.reason +
                (a.correction.omitted ? " · " + a.correction.omitted : ""),
            ),
          );
        if (fit.scene?.stars.length) {
          const k = field(
            result,
            "budgetMask",
            "Budget for mask",
            draft ? "1" : "0",
            fit.info.masks.map((v, i) => [String(i), v]),
          );
          const budget = block(result, "");
          function budgets() {
            budget.replaceChildren();
            table(
              budget,
              "Conditional host budgets",
              [
                "Source",
                "Fraction",
                "Required loss · median [16, 84%]",
                "Feasibility",
              ],
              fit.scene.stars.map((star) => {
                const a = star.budgets[+k.value];
                return [
                  star.id,
                  a?.fraction ? pct(a.fraction[1]) : "—",
                  a?.required
                    ? pct(a.required[1]) +
                      " [" +
                      pct(a.required[0]) +
                      ", " +
                      pct(a.required[2]) +
                      "]"
                    : "—",
                  a?.status || "Withheld",
                ];
              }),
            );
          }
          k.onchange = budgets;
          budgets();
        }
      } else result.append(node("p", q.status));
      if (draft) report(result, draft, "pixels", trusted ? fit : null);
    }
    paint.push(() => {
      const f = frames[index],
        i = idx();
      range.value = index;
      range.setAttribute("aria-valuetext", "Cadence " + f.cadence);
      clock.textContent = "Cadence " + f.cadence + " · " + f.region;
      timing.textContent =
        fmt(f.hours, 5) +
        " h · native TIME " +
        fmt(f.time, 8) +
        " d · " +
        f.state +
        " · quality " +
        (f.quality ?? "—");
      image(
        f.flux,
        Math.max(1, p.scale[0]),
        [...mask],
        overlay.checked ? stars : [],
        frames
          .slice(0, index + 1)
          .filter((q) => q.track)
          .map((q) => q.track),
      );
      toggle.textContent =
        (mask.has(i) ? "Remove" : "Add") + " (" + pos.x + ", " + pos.y + ")";
      const valid =
        mask.size &&
        [...mask].every((j) => f.flux[j] != null && f.errors[j] > 0);
      const total = valid ? [...mask].reduce((a, j) => a + f.flux[j], 0) : null;
      const sky = trusted ? d.coordinates[i] : null;
      readout.replaceChildren(
        node("div", "Pipeline " + fmt(f.sums[0], 3) + " e⁻/s"),
        node(
          "div",
          "Draft · " + mask.size + " cells · " + fmt(total, 3) + " e⁻/s",
        ),
        node("div", "Sky " + fmt(f.sky, 3) + " e⁻/s per cell"),
        node(
          "div",
          sky
            ? "RA " + fmt(sky[0], 6) + "° · Dec " + fmt(sky[1], 6) + "°"
            : "Sky coordinates unavailable",
        ),
      );
    });
    summary();
    out.append(
      group(
        button("Compare signed loss →", () => route("source"), "bright"),
        button("Shared clocks", () => route("coincidences")),
      ),
    );
    if (trusted && !p.photometry.tracks.length) {
      const train = more(out, "Prepare a host test");
      train.append(
        node(
          "p",
          "Measure the original Pipeline mask. Save the depth, two centre shifts and their shared covariance. Review the response model before combining this training record with your priors and proposed visits.",
        ),
      );
      const name = field(
        train,
        "trainingName",
        "Training visit ID",
        "discovery",
      );
      train.append(
        submit(
          "Save training measurements",
          async () => {
            const rec = await request("moments", {
              parent: original.id,
              visit: name.value,
            });
            s.save("training-moments.json", rec.file, true);
            return "Training measurements requested. Review the file before use.";
          },
          "exportTraining",
        ),
        button("Host predictions →", () => route("challenge")),
      );
    }
    report(out, original, "pixels", trusted ? p : null);
    location.replaceChildren();
    if (!original.result.localize)
      location.append(
        node(
          "p",
          trusted
            ? waiting
            : "Detector only · Registration unavailable. No sky inference.",
          "caution",
        ),
      );
    else locate(original.result.localize);
    redraw();
  }
  function locate(d) {
    const info = d.info,
      layer = d.layers[0];
    location.append(
      node("h2", d.verdict),
      node(
        "p",
        original.label +
          " · " +
          info.mid_jd +
          " JD TDB · " +
          (info.simulated ? "Simulation" : "Observation"),
      ),
    );
    if (!layer) {
      location.append(
        node(
          "p",
          "Insufficient common exposure support. Position withheld.",
          "caution",
        ),
      );
      report(location, original, "localize", d);
      return;
    }
    const plate = block(location, "instrument");
    const grid = block(plate, "triptych");
    const images = [
      d.reference,
      d.reference.map((q, i) =>
        q == null || layer.image[i] == null ? null : q - layer.image[i],
      ),
      layer.image,
    ];
    const limit = Math.max(
      1,
      ...images.flat().filter(Number.isFinite).map(Math.abs),
    );
    const maps = ["A · Expected", "B · In event", "A − B · Loss"].map((label) =>
      detectorPlate(grid, info, label, move, current),
    );
    const star = field(plate, "hostChoice", "Compare a possible source", "", [
      ["", "Uncatalogued source"],
      ...d.scene.stars.map((q) => [q.id, q.id]),
    ]);
    const panel = block(plate, "");
    coordinates(
      plate,
      "loss",
      original.result.pixels,
      (i) =>
        "A " +
        fmt(images[0][i], 3) +
        "   B " +
        fmt(images[1][i], 3) +
        "   A − B " +
        fmt(images[2][i], 3) +
        " ± " +
        fmt(layer.error[i], 3) +
        " e⁻/s",
    );
    plate.append(
      node(
        "p",
        "One fixed asinh scale · ±" +
          fmt(limit, 2) +
          " e⁻/s. A projects the controls at event pointings. Warm positive values mean missing flux on A − B. Cool negative values mean a gain. Crosses have no measurement.",
        "keyline",
      ),
    );
    const posLabel = node("p", null, "condition");
    plate.append(posLabel);
    paint.push(() => {
      const st = d.scene.stars.filter((q) => q.id === star.value);
      maps.forEach((paint, i) =>
        paint(images[i], limit, d.footprint, st, [], i === 2),
      );
      posLabel.textContent =
        layer.status === "localized"
          ? "Fitted loss centre (" +
            layer.position.map((x) => fmt(x, 4)).join(", ") +
            ") · radius " +
            fmt(layer.radius, 4) +
            " px · overlap " +
            (layer.near.join(", ") || "none")
          : "Position withheld · " + layer.status;
    });
    function host() {
      const a = d.geometry.find((g) => g.id === star.value);
      panel.replaceChildren(
        node(
          "p",
          a
            ? a.state +
                " · required intrinsic loss " +
                (a.required ? pct(a.required[1]) : "—") +
                " · conditional radius " +
                (a.radius_earth
                  ? fmt(a.radius_earth[1], 3) + " R⊕"
                  : "withheld")
            : star.value
              ? "No supported geometry for this source."
              : "An unseen source remains possible even with a catalogue overlap.",
        ),
      );
      redraw();
      drawShift();
    }
    const centroid = d.centroid;
    location.append(node("h3", "Light centre displacement"));
    const shiftPlot = block(location, "");
    function drawShift() {
      shiftPlot.replaceChildren();
      if (!centroid?.observed) return;
      const [a, b] = centroid.error,
        maximum = Math.max(a, b);
      if (!(a > 0 && b > 0)) return;
      const x0 = 174,
        y0 = 122,
        px = 94 / (3 * maximum);
      // A Cholesky transform of the unit circle, in detector x/y with equal scale.
      const c = centroid.covariance[0][1] / a;
      const d = Math.sqrt(Math.max(0, b * b - c * c));
      const { g, line, dot, text } = draw(
        shiftPlot,
        "Measured shift centred in a magnified detector view. Ellipses show one and two units of covariance distance.",
        244,
      );
      line(x0 - 104, y0, x0 + 104, y0);
      line(x0, y0 - 104, x0, y0 + 104);
      for (const radius of [1, 2]) {
        g("circle", {
          cx: 0,
          cy: 0,
          r: radius,
          transform:
            "matrix(" + [a * px, -c * px, 0, -d * px, x0, y0].join(" ") + ")",
          "vector-effect": "non-scaling-stroke",
          class: "shiftContour",
        });
      }
      dot(x0, y0, 4);
      text(325, 46, "Centred on the measured shift");
      text(325, 76, "Contours · 1 and 2 covariance units");
      text(325, 106, "Right and up · +x and +y");
      const test = centroid.tests?.find((q) => q.id === star.value);
      if (!test?.expected) {
        text(325, 177, "No model position selected");
        return;
      }
      const [dx, dy] = test.expected.map((v, i) => v - centroid.observed[i]);
      const visible = Math.hypot(dx, dy) * px <= 104;
      if (visible) dot(x0 + dx * px, y0 - dy * px, 7, "rivalDot");
      text(
        325,
        166,
        visible ? "Ring · predicted shift" : "Prediction outside detail",
      );
      text(325, 196, "Model minus measured · px");
      text(325, 225, fmt(dx, 6) + "  /  " + fmt(dy, 6));
    }
    star.onchange = host;
    host();
    if (centroid?.observed) {
      const [a, b] = centroid.error;
      const cov = centroid.covariance;
      location.append(
        node(
          "p",
          "Δx " +
            fmt(centroid.observed[0], 6) +
            " ± " +
            fmt(a, 6) +
            " px · Δy " +
            fmt(centroid.observed[1], 6) +
            " ± " +
            fmt(b, 6) +
            " px · correlation " +
            fmt(a * b ? cov[0][1] / (a * b) : null, 4),
        ),
      );
    } else location.append(node("p", centroid?.status || "Unavailable"));
    location.append(
      node(
        "p",
        d.audit.controls +
          " controls · " +
          d.audit.event +
          " event samples · " +
          d.audit.motion +
          " pointing · " +
          d.joint.status +
          ". Position, centroid and aperture share photons. Count their evidence only once.",
        "keyline",
      ),
    );
    if (d.ground.length)
      table(
        location,
        "Separate ground observations",
        ["Ground source", "Band", "In event", "Evidence"],
        d.ground.map((g) => [g.id, g.band, g.in_event, g.status]),
      );
    location.append(
      group(
        button("Return to detector", () => route("field")),
        button("Host predictions →", () => route("challenge")),
      ),
    );
    report(location, original, "localize", d);
  }
}
