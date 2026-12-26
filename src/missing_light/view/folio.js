"use strict";
const $ = (id) => document.getElementById(id),
  data = JSON.parse($("data").textContent);
const record = data.mode === "case",
  lesson = data.mode === "practice",
  first = data.step === 0;
const f = data.fit,
  m = data.meta,
  items = record ? f.events : data.cards;
const set = (id, t) => ($(id).textContent = t),
  show = (id, v) => ($(id).hidden = !v);
function node(tag, t = "", cls = "") {
  const a = document.createElement(tag);
  a.textContent = t;
  a.className = cls;
  return a;
}
function facts(pairs) {
  const dl = node("dl");
  for (const [label, value] of pairs) {
    const row = node("div");
    row.append(node("dt", label), node("dd", value));
    dl.append(row);
  }
  return dl;
}
function table(title, columns, rows) {
  const t = node("table");
  t.createCaption().textContent = title;
  const head = t.createTHead().insertRow();
  for (const c of columns) head.append(node("th", c));
  const body = t.createTBody();
  for (const values of rows) {
    const r = body.insertRow();
    values.forEach((v, i) => {
      const cell = node(i ? "td" : "th");
      cell.append(v);
      r.append(cell);
    });
  }
  return t;
}
const num = (x, n = 2) =>
  x == null
    ? "—"
    : Math.abs(x) >= 1e7 || (x !== 0 && Math.abs(x) < 0.5 * 10 ** -n)
      ? x.toExponential(2)
      : x.toFixed(n);
const summary = (x, e, u, n = 2) =>
  x == null ? "Withheld" : num(x, n) + " ± " + num(e, n) + " " + u;
const brief = (x, n = 65) => (x.length <= n ? x : x.slice(0, n - 1) + "…");
const lengthOf = (e) => {
  const v = e?.contacts?.total;
  return summary(v?.hours, v?.error_h, "h", 4);
};
const depth = (v) => summary(v?.ppm, v?.error_ppm, "ppm", 1);
const clockName = () =>
  f.clock.primary
    ? summary(f.clock.primary.period_days, f.clock.primary.sigma_days, "d", 7)
    : "Withheld";
const representative = record
  ? Math.max(
      0,
      items.findIndex((e) => e.usable),
    )
  : 0;
const selection = "First supported crossing, otherwise the first prediction.";
let idx = representative,
  dots = [],
  predict = null,
  plotWidth = 0,
  dirty = false;

const plotRows = (e) =>
  !e?.model
    ? []
    : f.rows.slice(e.start, e.start + e.count).map((r) => ({
        x: (r.day - e.day) * 24,
        y: r.ppm,
        error: r.sigma,
        half: f.sectors[r.sector].exposure_s / 7200,
        raw: r,
      }));
function mark(svg, tag, attrs, value = "") {
  const c = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) c.setAttribute(k, v);
  c.textContent = value;
  svg.append(c);
  return c;
}
function chart(box, series, model, width, index = null) {
  box.replaceChildren();
  if (!series.length) {
    box.append(
      node(
        "p",
        "Insufficient evidence for a fitted profile in this window.",
        "empty",
      ),
    );
    return;
  }
  const mobile = index !== null && innerWidth < 580;
  const w = mobile ? 366 : 708,
    h = (mobile ? 270 : 286) + (model ? 88 : 0),
    left = mobile ? 81 : 98,
    right = w - 18,
    bottom = h - 52 - (model ? 88 : 0);
  const svg = mark(box, "svg", {
    viewBox: "0 0 " + w + " " + h,
    role: "img",
    "aria-label":
      "Relative flux in parts per million by hours from the trial midpoint. Points show exposures. " +
      (model
        ? "Thick strokes show fitted averages. Lower panel shows residuals divided by input error."
        : "No model shown."),
  });
  let lo = 0,
    hi = 0;
  for (const [i, v] of series.entries()) {
    lo = Math.min(lo, v.y - v.error, model?.[i] ?? 0);
    hi = Math.max(hi, v.y + v.error, model?.[i] ?? 0);
  }
  const pad = (hi - lo) * 0.06 || 1;
  lo -= pad;
  hi += pad;
  const x = (t) => left + ((t / width + 2) * (right - left)) / 4,
    y = (v) => bottom - ((bottom - 22) * (v - lo)) / (hi - lo);
  const line = (a, b, c, d, color, sw = 1, dash = "") =>
    mark(svg, "line", {
      x1: a,
      y1: b,
      x2: c,
      y2: d,
      stroke: "var(--" + color + ")",
      "stroke-width": sw,
      "stroke-dasharray": dash || "none",
    });
  const label = (a, b, t, anchor = "middle") =>
    mark(svg, "text", { x: a, y: b, "text-anchor": anchor }, t);
  mark(svg, "rect", {
    x: x(-width / 2),
    y: 18,
    width: (right - left) / 4,
    height: bottom - 18,
    fill: "var(--plane)",
  });
  for (let i = 0; i <= 4; i++) {
    const v = lo + ((hi - lo) * i) / 4;
    line(left, y(v), right, y(v), "line");
    label(
      left - 8,
      y(v) + 4,
      Math.abs(v) >= 100000 ? v.toExponential(1) : num(v, hi - lo < 10 ? 2 : 0),
      "end",
    );
  }
  for (let i = -2; i <= 2; i += mobile ? 2 : 1) {
    line(x(i * width), 18, x(i * width), bottom, "line");
    label(
      Math.max(28, Math.min(w - 30, x(i * width))),
      h - 30,
      num(i * width, 2),
    );
  }
  label((left + right) / 2, h - 5, "Hours from trial centre");
  line(left, y(0), right, y(0), "border", 1, "4 4");
  // Each model segment spans exactly one integration. There is no interpolation across gaps.
  const parts = [],
    pred = [];
  series.forEach((v, i) => {
    const a = x(v.x),
      b = y(v.y),
      begin = Math.max(left, x(v.x - v.half)),
      end = Math.min(right, x(v.x + v.half));
    parts.push(
      "M" +
        a +
        " " +
        y(v.y - v.error) +
        "V" +
        y(v.y + v.error) +
        "M" +
        begin +
        " " +
        b +
        "H" +
        end,
    );
    if (model) pred.push("M" + begin + " " + y(model[i]) + "H" + end);
  });
  mark(svg, "path", {
    d: parts.join(""),
    stroke: "var(--data)",
    "stroke-width": 1.25,
    opacity: 0.85,
    fill: "none",
  });
  if (model)
    mark(svg, "path", {
      d: pred.join(""),
      stroke: "var(--accent)",
      "stroke-width": 2.8,
      fill: "none",
    });
  if (model) {
    const mid = bottom + 46;
    const z = series.map((v, i) => (v.y - model[i]) / v.error);
    const limit = Math.max(3, Math.ceil(Math.max(...z.map(Math.abs))));
    const offset = (t) => mid - (t * 30) / limit;
    label(left - 8, mid + 4, "Δ / σ", "end");
    label(left - 8, mid - 25, "+" + num(limit, 0), "end");
    label(left - 8, mid + 35, num(-limit, 0), "end");
    line(left, mid, right, mid, "border", 1, "3 3");
    mark(svg, "path", {
      d: series
        .map((v, i) => "M" + x(v.x) + " " + mid + "V" + offset(z[i]))
        .join(""),
      stroke: "var(--data)",
      "stroke-width": 1.6,
      fill: "none",
    });
  }
  if (index !== null) {
    const cursor = mark(svg, "g", { id: "focusMark" });
    mark(cursor, "line", {
      x1: 0,
      y1: 15,
      x2: 0,
      y2: model ? bottom + 78 : bottom,
      stroke: "var(--ink)",
      "stroke-dasharray": "3 3",
    });
    mark(cursor, "circle", {
      r: 5,
      fill: "var(--base)",
      stroke: "var(--ink)",
      "stroke-width": 2,
    });
    svg.onclick = (e) => {
      const rect = svg.getBoundingClientRect();
      const u = ((e.clientX - rect.left) / rect.width) * w;
      $("point").value = series.reduce(
        (best, v, i) =>
          Math.abs(x(v.x) - u) < Math.abs(x(series[best].x) - u) ? i : best,
        0,
      );
      read();
    };
    const read = () => {
      const k = Number($("point").value),
        v = series[k];
      cursor.setAttribute("transform", "translate(" + x(v.x) + " 0)");
      cursor.lastChild.setAttribute("cy", y(v.y));
      const reading =
        (v.raw
          ? "Cadence " + v.raw.cadence + " · " + v.raw.jd + " JD TDB · "
          : "") +
        num(v.x, 4) +
        " h · " +
        summary(v.y, v.error, "ppm", 1) +
        (model
          ? " · model " +
            num(model[k], 1) +
            " ppm · residual " +
            num(v.y - model[k], 1) +
            " ppm"
          : "");
      set("readout", reading);
      $("point").setAttribute("aria-valuetext", reading);
    };
    $("point").oninput = read;
    read();
  }
}
function draw() {
  chart($("trace"), dots, predict, plotWidth, Number($("point").value));
}
function position(series, width) {
  dots = series;
  plotWidth = width;
  show("cursorBox", dots.length > 0);
  $("point").max = Math.max(0, dots.length - 1);
  $("point").value = dots.reduce(
    (best, v, i) => (Math.abs(v.x) < Math.abs(dots[best].x) ? i : best),
    0,
  );
}
function model() {
  const e = items[idx],
    alt = e?.alternatives?.[Number($("model").value) - 1];
  predict = alt?.model || e?.model;
  set(
    "comparison",
    alt
      ? "Δχ² " +
          num(alt.delta_chi2) +
          " relative to the selected profile on identical samples. Lower is better before any complexity penalty."
      : "Fitted averages span each exposure. The shaded interval marks the trial duration.",
  );
  draw();
}
function measurement(e) {
  set(
    "topic",
    e ? "Cycle " + e.cycle + " · " + e.status : "No predicted crossings",
  );
  set(
    "caption",
    "Relative flux in ppm · crosses span exposures and ±1 input error. Thick strokes show the fit. Below, residuals in input error units.",
  );
  position(plotRows(e), f.trial.hours);
  show("rival", !!e?.model);
  $("model").replaceChildren(
    new Option("Selected profile", "0"),
    ...(e?.alternatives || []).map((a, i) => new Option(a.kind, String(i + 1))),
  );
  model();
  const side = $("facts"),
    d = f.aggregate?.depth;
  side.replaceChildren(
    node("h3", "Across the series"),
    node("p", depth(d?.input), "feature"),
    node(
      "p",
      "Pooled input depth · " +
        (f.aggregate?.count || 0) +
        " of " +
        items.length +
        " crossings supported",
      "meta",
    ),
  );
  side.append(
    facts([
      ["Conditional S/N", num(f.aggregate?.snr)],
      ["Period", clockName()],
      ["Timing", f.clock.status],
      ["Host scenario", depth(d?.host)],
    ]),
  );
  if (e)
    side.append(
      node("h3", "This crossing"),
      facts([
        ["Trial centre · JD TDB", e.expected],
        ["Measured · JD TDB", e.timing ? e.timing.jd : "Withheld"],
        ["Input depth", depth(e.depth?.input)],
        ["First to last", lengthOf(e)],
        [
          "Pooled without cycle",
          e.influence?.without_ppm == null
            ? "—"
            : num(e.influence.without_ppm, 1) + " ppm",
        ],
        [
          "Flat interval",
          e.contacts?.flat
            ? num(e.contacts.flat.hours, 4) + " h"
            : "Unresolved",
        ],
      ]),
    );
  side.append(
    node(
      "p",
      "Depth and timing depend on the supplied clock and noise assumptions. Astrophysical origin remains open.",
      "flag",
    ),
  );
}
function dispositions() {
  const counts = new Map();
  for (const e of items) counts.set(e.status, 1 + (counts.get(e.status) || 0));
  return (
    [...counts].map(([k, v]) => v + " " + k).join(" · ") ||
    "No predicted crossings"
  );
}
function coverage() {
  const retained = f.rows.length,
    discard = f.sectors.reduce((n, s) => n + s.excluded, 0);
  return (
    retained +
    " retained · " +
    discard +
    " excluded · " +
    f.sectors.reduce((n, s) => n + s.masked.length, 0) +
    " explicitly masked"
  );
}
function timing() {
  const box = $("timing");
  box.append(
    node("h2", "Can these crossings share a period?"),
    node("p", f.clock.status + " · " + clockName(), "flag"),
    node("p", dispositions()),
    node("p", coverage(), "meta"),
  );
  if (items.length)
    box.append(
      table(
        "Choose a cycle to inspect its profile.",
        ["Cycle", "Evidence", "Depth (ppm)", "Total (h)"],
        items.map((e, i) => {
          const btn = node("button", String(e.cycle));
          btn.onclick = () => {
            select(i);
            tab("overview");
            $("pick").focus();
          };
          return [
            btn,
            e.status,
            num(e.depth?.input.ppm, 1),
            num(e.contacts?.total.hours, 3),
          ];
        }),
      ),
    );
  box.append(
    node("h3", "Other integer assignments"),
    node(
      "p",
      f.clock.alternatives.length +
        " alternatives examined. " +
        (f.clock.truncated ? "Enumeration stopped at the limit. " : "") +
        "A short span can admit several cycle counts. Two times alone cannot check the linear trend.",
    ),
  );
  if (f.clock.alternatives.length)
    box.append(
      table(
        "Conditional period comparisons",
        ["Cycles", "Period (d)", "χ²", "dof"],
        f.clock.alternatives.map((c) => [
          c.cycles.join(", "),
          num(c.period_days, 7),
          num(c.chi2),
          c.dof,
        ]),
      ),
    );
}
const methodology =
  "Exclude masked rows, quality flags and missing times or fluxes. Normalize retained flux by each visit median. Fit a trapezoid averaged over exposures with a local linear baseline. Compare asymmetric edges and competing shapes on the same samples.";
const uncertainty =
  "Use local fit covariance with noise inflation for depth and contacts. Pool input depths by inverse variance and increase errors for excess scatter. Fit a weighted straight line to accepted times at assigned integer cycles. Quoted errors are conditional standard errors.";
const limitations =
  "No global search false-alarm test, independent planet probability, source localization, or validation against a catalogue was performed here. Dilution, correlated variability and cycle aliases can change the interpretation.";
const tools = () =>
  "Missing Light " +
  m.software.missing_light +
  " · Python " +
  m.software.python +
  " · NumPy " +
  m.software.numpy +
  " · " +
  f.version;
function methods() {
  const box = $("detailsPage"),
    main = node("article"),
    aside = node("div"),
    grid = node("div", "", "layout");
  main.append(
    node("h2", "From exposures to estimates"),
    node("h3", "Method"),
    node("p", methodology),
    node("h3", "Uncertainty"),
    node("p", uncertainty),
    node("h3", "Limits"),
    node("p", limitations, "flag"),
    node("h3", "Files in this revision"),
  );
  for (const [file, label] of [
    ["spec.json", "Inputs"],
    ["fit.json", "Full fit"],
    ["exposures.xml", "Exposure table"],
    ["events.xml", "Event table"],
    ["../manifest.json", "Version history"],
  ]) {
    const a = node("a", label);
    a.href = file;
    a.download = file.split("/").pop();
    main.append(a);
  }
  main.append(node("p", tools(), "meta"));
  aside.append(
    node("h2", "Provenance"),
    facts([
      ["Signal", m.request.signal],
      ["Target", m.target],
      ["Revision", m.revision],
      ["Prepared by", m.request.author],
      ["Reason", m.request.reason],
      ["Clock selection", f.trial.origin],
      ["Flux state", f.flux.state],
      ["Fit SHA-256", m.fit_sha256],
      ["Parent", m.parent || "Initial revision"],
    ]),
  );
  for (const [i, s] of f.sectors.entries())
    aside.append(
      node("h3", s.name),
      node(
        "p",
        "Visit " +
          (i + 1) +
          " · " +
          s.column +
          " · " +
          num(s.exposure_s) +
          " s · " +
          s.excluded +
          " excluded",
        "meta",
      ),
    );
  grid.append(main, aside);
  box.append(grid);
}
function printPages() {
  const event = items[representative],
    agg = f.aggregate,
    clock = f.clock.primary;
  function page(n, title) {
    const el = node("section", "", "sheet"),
      top = node("div", "", "spread");
    top.append(
      node("span", "Missing Light · " + m.request.kind + " · v" + m.revision),
      node("span", "0" + n + " / 03"),
    );
    el.append(top, node("h2", title));
    $("sheets").append(el);
    return el;
  }
  const end = (el) =>
    el.append(
      node(
        "footer",
        brief(m.request.signal, 38) + " · fit.json · SHA-256 " + m.fit_sha256,
      ),
    );
  const one = page(1, "Signal measurement");
  one.append(
    node("p", brief(m.target) + " · " + brief(m.request.signal, 36), "eyebrow"),
    node(
      "p",
      (agg ? agg.count : 0) +
        " of " +
        items.length +
        " crossings support a depth estimate. " +
        (agg
          ? "The fitted loss is conditional on the selected windows."
          : "No supported estimate. An unresolved signal is not a measured zero."),
    ),
  );
  const pic = node("div", "", "figure");
  one.append(pic);
  chart(pic, plotRows(event), event?.model, f.trial.hours);
  one.append(
    node(
      "small",
      "Relative flux (ppm) · crosses span integrations and ±1 input error. Heavy strokes show the fit. Lower panel · residuals in input error units. Shading marks the trial duration.",
    ),
    node(
      "h3",
      event
        ? "Cycle " + event.cycle + " · " + event.status
        : "No crossing within the observations",
    ),
    node("p", selection),
    facts([
      ["Input depth · series", depth(agg?.depth.input)],
      ["Conditional S/N · series", num(agg?.snr)],
      ["Selected depth", depth(event?.depth?.input)],
      ["First to last contact", lengthOf(event)],
      ["Linear period", clockName()],
    ]),
    node(
      "p",
      "No physical cause assigned. A local signal-to-noise ratio cannot establish a planet probability.",
      "flag",
    ),
  );
  end(one);
  const two = page(2, "Timing and competing fits");
  two.append(
    node("p", dispositions()),
    node("p", coverage(), "meta"),
    node("h3", "Trial clock · " + f.trial.origin),
    node(
      "p",
      f.trial.epoch +
        " JD TDB · " +
        num(f.trial.period_days, 7) +
        " d · " +
        num(f.trial.hours, 4) +
        " h",
    ),
    facts([
      ["Timing outcome", f.clock.status],
      ["Period and error", clockName()],
      ["Fitted epoch", clock ? clock.epoch + " JD TDB" : "Withheld"],
      ["Pivot cycle", clock?.pivot ?? "—"],
      [
        "χ² / degrees of freedom",
        clock ? num(clock.chi2) + " / " + clock.dof : "—",
      ],
      [
        "Other cycle assignments",
        f.clock.alternatives.length + (f.clock.truncated ? " · capped" : ""),
      ],
    ]),
  );
  if (clock?.dof === 0)
    two.append(
      node(
        "p",
        "Only two centres. There is no residual check on this period.",
        "flag",
      ),
    );
  if (items.length)
    two.append(
      table(
        "First " +
          Math.min(4, items.length) +
          " predicted crossings · full series in events.xml",
        ["Cycle", "Disposition", "Depth (ppm)", "Duration (h)"],
        items
          .slice(0, 4)
          .map((e) => [
            e.cycle,
            e.status,
            num(e.depth?.input.ppm, 1),
            num(e.contacts?.total.hours, 4),
          ]),
      ),
    );
  two.append(node("h3", "Same-window alternatives"));
  if (event?.alternatives?.length)
    two.append(
      node(
        "p",
        "Cycle " +
          event.cycle +
          " · three lowest χ² comparisons. Δχ² is relative to the selected profile. No complexity penalty.",
      ),
      table(
        "All local models are preserved in fit.json",
        ["Comparison", "χ²", "Δχ²"],
        event.alternatives
          .slice(0, 3)
          .map((a) => [a.kind, num(a.chi2), num(a.delta_chi2)]),
      ),
    );
  else
    two.append(
      node(
        "p",
        "No local fit comparison was available for the selected window.",
      ),
    );
  end(two);
  const three = page(3, "Methods and limits");
  three.append(
    node("p", tools(), "meta"),
    node("h3", "Measurement"),
    node("p", methodology),
    node("h3", "Uncertainty"),
    node("p", uncertainty),
    node("h3", "Light in the aperture"),
    node(
      "p",
      "Input state · " +
        f.flux.state +
        ". " +
        (f.flux.fraction != null
          ? "Assumed constant light fraction " +
            num(f.flux.fraction, 5) +
            " ± " +
            num(f.flux.error, 5) +
            ". Conditional host depth · " +
            depth(agg?.depth.host) +
            "."
          : "No additional host correction applied."),
    ),
    node("h3", "Tests outside this report"),
    node("p", limitations),
    node("h3", "Trace the result"),
    node(
      "p",
      "Revision " +
        m.revision +
        " · " +
        brief(m.request.author, 44) +
        " · " +
        brief(m.request.reason, 112),
    ),
    node(
      "p",
      "Use manifest.json to trace versions. spec.json records the masks and exposure settings. exposures.xml includes missing and excluded rows. events.xml lists every crossing. Follow the cycle number into fit.json for contacts, covariance and rival fits.",
    ),
    node("small", "Original specification SHA-256 · " + m.original_spec_sha256),
  );
  end(three);
}
const answers = lesson
  ? items.map((c) => ({ ticket: c.ticket, decision: "", reason: "", note: "" }))
  : [];
const complete = (a) =>
  a.decision &&
  a.reason &&
  a.note.trim() &&
  !/\p{C}|\p{Zl}|\p{Zp}|[^\S ]/u.test(a.note);
function update() {
  const a = answers[idx];
  a.decision = $("choice").value;
  a.reason = $("reason").querySelector(":checked")?.value || "";
  a.note = $("note").value;
  dirty = true;
  set(
    "message",
    "Complete each decision, reason and single-line observation. Keep the tab open until you download.",
  );
  progress();
}
function progress() {
  set(
    "progress",
    lesson
      ? answers.filter(complete).length + " / " + items.length + " ready"
      : record
        ? items.length + " predicted crossings"
        : data.earned + " / " + data.possible + " decisions justified",
  );
}
function send() {
  const missing = answers.findIndex((a) => !complete(a));
  if (missing !== -1) {
    select(missing);
    set("message", "Complete this case first. Use one line of printable text.");
    $("choice").focus();
    return;
  }
  const raw = JSON.stringify({
    lesson: data.lesson,
    step: data.step,
    mode: "practice-return",
    check: data.check,
    answers,
  });
  const u = URL.createObjectURL(new Blob([raw], { type: "application/json" }));
  const link = node("a");
  link.href = u;
  link.download = "practice-" + data.lesson + "-" + (data.step + 1) + ".json";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(u), 1000);
  dirty = false;
  set(
    "message",
    "Download requested. Return only the saved answers to the instructor. A submitted round cannot be changed.",
  );
}
function practice(c) {
  show("cursorBox", first && !!c.points.length);
  set(
    "topic",
    first
      ? "Is this window sampled on both sides?"
      : "Is the fitted period consistent with the measured times?",
  );
  set(
    "caption",
    first
      ? "Relative flux in ppm. The band marks the trial duration of " +
          num(c.width, 4) +
          " h. Crosses span integrations and ±1 input error."
      : "Measured centres for " +
          c.crossings +
          " predicted crossings. Elapsed times start at the first measured centre.",
  );
  const side = $("facts");
  if (first) {
    position(c.points, c.width);
    draw();
    side.replaceChildren(
      node("h3", "Sampling rule"),
      node(
        "p",
        "Proceed with the coverage check only with five complete exposures on each flank and three entirely inside the trial interval. Check flanks first.",
      ),
      facts(["Before", "Inside", "After"].map((k, i) => [k, c.counts[i]])),
    );
  } else {
    $("trace").replaceChildren(
      c.times.length
        ? table(
            "Times relative to the first measured event",
            ["Cycle", "Elapsed (d)", "Centre σ (d)"],
            c.times.map((t) => [t.cycle, num(t.elapsed, 6), num(t.error, 7)]),
          )
        : node("p", "No measured centres available.", "empty"),
    );
    side.replaceChildren(
      node("h3", "Timing rule"),
      node(
        "p",
        "For the assigned cycles, subtract two fitted parameters from the number of measured centres. Defer if no degrees of freedom remain, χ² exceeds four times the remaining count or any absolute standardized residual exceeds four.",
      ),
    );
  }
  if (!first && c.diagnostics)
    side.append(
      facts([
        ["Timing χ²", String(c.diagnostics.chi2)],
        ["Largest |Δ / σ|", String(c.diagnostics.peak)],
      ]),
    );
  const a = answers[idx];
  $("choice").value = a.decision;
  $("note").value = a.note;
  $("reason")
    .querySelectorAll("input")
    .forEach((v) => (v.checked = v.value === a.reason));
}
function feedback(c) {
  const [a, b] = c.results;
  set("topic", c.source.target);
  set(
    "caption",
    c.source.kind + " · " + c.source.signal + " · " + c.source.status,
  );
  show("cursorBox", false);
  for (const [i, result] of [a, b].entries()) {
    const pane = $(i ? "facts" : "trace");
    const evidence = i
      ? c.measured +
        " supported centres · " +
        Math.max(0, c.measured - 2) +
        " residual degrees of freedom"
      : "Complete exposures before / inside / after · " + c.counts.join(" / ");
    pane.replaceChildren(
      node("h3", i ? "Timing" : "Window"),
      node(
        "p",
        result.credit ? "Justified decision" : "Revisit this decision",
        "eyebrow",
      ),
      node("p", evidence),
      node("h3", "Your answer · " + result.decision),
      node("p", result.reason),
      node("p", result.note, "meta"),
      node("h3", "Expected · " + result.expected),
      node("p", result.explanation),
    );
  }
  set(
    "foot",
    "Practice only · Case manifest " +
      c.source.manifest +
      " · Reference " +
      data.reference,
  );
}
function select(i) {
  idx = i;
  $("pick").selectedIndex = items.length ? i : -1;
  $("prev").disabled = i <= 0;
  $("next").disabled = i >= items.length - 1;
  $("pick").disabled = !items.length;
  if (record) measurement(items[i]);
  else if (lesson) practice(items[i]);
  else feedback(items[i]);
  progress();
}
function tab(which) {
  for (const [btn, id] of [
    ["overview", "inspect"],
    ["history", "timing"],
    ["method", "detailsPage"],
  ]) {
    show(id, btn === which);
    $(btn).setAttribute("aria-pressed", String(btn === which));
  }
}
$("pick").replaceChildren(
  ...items.map(
    (e, i) =>
      new Option(
        record ? "Cycle " + e.cycle + " · " + e.status : "Case " + (i + 1),
        i,
      ),
  ),
);
$("pick").onchange = () => select($("pick").selectedIndex);
$("prev").onclick = () => select(idx - 1);
$("next").onclick = () => select(idx + 1);
$("theme").onchange = () => {
  document.documentElement.dataset.theme = $("theme").value;
};
$("reset").onclick = () => {
  if (record) tab("overview");
  select(representative);
};
show("nav", record);
show("print", record);
show("form", lesson);
if (record) {
  set("stage", "Private " + m.request.kind + " · revision " + m.revision);
  set("title", m.target);
  set(
    "sub",
    m.request.signal +
      " · " +
      f.trial.origin +
      " clock · " +
      f.trial.epoch +
      " JD TDB · " +
      num(f.trial.period_days, 7) +
      " d · " +
      num(f.trial.hours, 4) +
      " h",
  );
  set(
    "foot",
    "Fixed print selection · " +
      selection +
      " Print on A4 at 100% without browser headers. Keep all files private.",
  );
  for (const id of ["overview", "history", "method"])
    $(id).onclick = () => tab(id);
  $("model").onchange = model;
  $("print").onclick = () => window.print();
  tab("overview");
  timing();
  methods();
  printPages();
} else if (lesson) {
  set("stage", "Practice only · round " + (data.step + 1) + " of 2");
  set("title", first ? "Inspect a single window" : "Test the timing evidence");
  set(
    "sub",
    "Work independently. Each case needs an action, its justification and a short observation.",
  );
  set(
    "foot",
    "Teaching exercise · Never use these cases for blind scientific evaluation.",
  );
  for (const [key, reason] of Object.entries(data.options)) {
    const label = node("label"),
      r = node("input");
    r.type = "radio";
    r.name = "evidence";
    r.value = key;
    r.onchange = update;
    label.append(r, node("span", reason));
    $("reason").append(label);
  }
  $("choice").onchange = update;
  $("note").oninput = update;
  $("send").onclick = send;
  $("form").onsubmit = (e) => e.preventDefault();
  window.addEventListener("beforeunload", (e) => {
    if (dirty) {
      e.preventDefault();
      e.returnValue = true;
    }
  });
} else {
  set("stage", "Practice only · both rounds sealed");
  set("title", "Decisions in context");
  set(
    "sub",
    "One point for the correct action and evidence together. Notes are for discussion. No scientific prediction was scored.",
  );
}
document.title = $("title").textContent + " · Missing Light";
select(representative);
const breakpoint = matchMedia("(max-width:579px)");
breakpoint.addEventListener("change", () => {
  if (record || first) draw();
});
