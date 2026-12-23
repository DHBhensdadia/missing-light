"use strict";
const $ = (id) => document.getElementById(id);
const d = JSON.parse($("data").textContent);
const { rows, events } = d;
const root = document.documentElement;
const names = {
  time: "Timeline",
  fold: "Folded",
  event: "Event & residual",
  stack: "Compare",
  table: "Table",
};
const themes = { night: "Night", paper: "Paper", mono: "Monochrome" };
const byCadence = new Map(rows.map((r, i) => [r.cadence, i]));
const byCycle = new Map(events.map((e) => [e.cycle, e]));
const all = rows.map((_, i) => i);
const supported = events.filter((e) => e.status === "measured");
const text = (id, value) => ($(id).textContent = value);
function element(tag, value, css) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (css) node.className = css;
  return node;
}
function button(label, action) {
  const b = element("button", label);
  b.onclick = action;
  return b;
}
function nearest(indices) {
  return indices.reduce((best, i) => {
    if (best === undefined) return i;
    const a = rows[i],
      b = rows[best];
    if (!!a.excluded.length !== !!b.excluded.length)
      return a.excluded.length ? best : i;
    return Math.abs(+a.hours) < Math.abs(+b.hours) ? i : best;
  }, undefined);
}
const initial = nearest(
  supported[Math.floor(supported.length / 2)]?.indices || all,
);
let index = initial,
  view = "time",
  zoom = false,
  page = 0;
const group = 4,
  size = 8;
const fmt = (v, n = 2) =>
  v == null
    ? "—"
    : v.toLocaleString("en-US", {
        maximumFractionDigits: n,
        minimumFractionDigits: n,
      });
const compact = (x) => Number(x.toPrecision(6)).toString();
const selected = () => rows[index];
const currentEvent = () => byCycle.get(selected().cycle);
const placement = (r) =>
  r.excluded.join(" · ") ||
  { pre: "Before", center: "Centre", post: "After" }[r.band] ||
  "Outside measurement bands";
function autoPage() {
  if (view === "stack")
    page = Math.max(0, Math.floor(events.indexOf(currentEvent()) / group));
  if (view === "table") page = Math.floor(index / size);
}
function select(i, focusId) {
  index = i;
  autoPage();
  text("status", "");
  update();
  const r = selected();
  text(
    "announce",
    "Cadence " +
      r.cadence +
      ", time " +
      r.time +
      ", flux " +
      (r.flux ?? "missing") +
      ", " +
      placement(r),
  );
  if (focusId) $(focusId)?.focus({ preventScroll: true });
}
function switchView(key, focus = false) {
  view = key;
  autoPage();
  update();
  if (focus) $("heading").focus();
}
function readout() {
  const r = selected(),
    e = currentEvent();
  text("cycle", "Cycle " + r.cycle);
  $("lookup").setCustomValidity("");
  $("lookup").value = r.cadence;
  $("scrub").value = index;
  $("scrub").setAttribute("aria-valuetext", "Cadence " + r.cadence);
  $("earlier").disabled = index === 0;
  $("later").disabled = index === rows.length - 1;
  text("reason", placement(r));
  const entries = [
    ["TDB offset · d", r.time],
    ["Flux · " + d.meta.flux_unit, r.flux ?? "Missing"],
    ["Row / quality", r.row + " / " + r.quality],
    ["Phase · cycles", r.phase.toPrecision(9)],
    ["From centre · h", r.hours],
    ["Box level · " + d.meta.flux_unit, r.model ?? "—"],
    ["Residual · ppm", r.residual == null ? "—" : fmt(r.residual, 4)],
  ];
  if (r.bin != null) {
    const bin = d.folded[r.bin];
    entries.push([
      "Fold bin " + (r.bin + 1),
      fmt(bin.value) + " ppm · " + bin.count + " events",
    ]);
  }
  const hypotheses = d.signals.filter((s) => s.events.includes(r.cadence));
  if (hypotheses.length)
    entries.push(["Proposed signal", hypotheses.map((s) => s.name).join(", ")]);
  $("readout").replaceChildren(
    ...entries.flatMap(([k, v]) => [element("dt", k), element("dd", v)]),
  );
  text(
    "eventTitle",
    e
      ? e.loss == null
        ? "Loss unavailable"
        : fmt(e.loss) + " ppm loss"
      : "Centre outside span",
  );
  text(
    "counts",
    e
      ? e.center +
          " d · Before / centre / after: " +
          [e.counts.pre, e.counts.center, e.counts.post].join(" / ") +
          " · " +
          e.rejected +
          " excluded. " +
          failure(e)
      : "The selected time is outside the predicted centres in this report.",
  );
}
function failure(e) {
  if (!e.indices.length) return "No timed samples.";
  if (e.status === "nonpositive_baseline") return "Nonpositive baseline.";
  if (e.status !== "measured") return "Insufficient support.";
  return "";
}

function extent(values) {
  if (!values.length) return null;
  const lo = Math.min(...values),
    hi = Math.max(...values);
  return [lo, hi];
}
const fluxDomain = extent(
  rows.filter((r) => !r.excluded.length).map((r) => r.flux),
);
const shared = extent([
  0,
  ...rows.filter((r) => r.relative != null).map((r) => r.relative),
]);
function canvas(parent, css, label) {
  const c = element("canvas", undefined, css);
  parent.append(c);
  c.setAttribute("role", "img");
  c.setAttribute("aria-label", label);
  const w = c.clientWidth,
    h = c.clientHeight,
    k = Math.min(3, devicePixelRatio || 1);
  c.width = Math.round(w * k);
  c.height = Math.round(h * k);
  const ctx = c.getContext("2d");
  ctx.scale(k, k);
  const style = getComputedStyle(root),
    color = (key) => style.getPropertyValue("--" + key).trim();
  const line = (x, y, u, v, key = "line", width = 1) => {
    ctx.beginPath();
    ctx.strokeStyle = color(key);
    ctx.lineWidth = width;
    ctx.moveTo(x, y);
    ctx.lineTo(u, v);
    ctx.stroke();
  };
  ctx.font = "13px ui-monospace,monospace";
  const labelAt = (s, x, y, align = "left", maxWidth = w) => {
    ctx.textAlign = align;
    ctx.fillStyle = color("dim");
    ctx.fillText(s, x, y, maxWidth);
  };
  return { w, h, ctx, c, color, line, labelAt };
}
function plot({
  indices,
  domain,
  field,
  x,
  labels,
  css = "",
  description,
  model,
  mean = false,
  range,
}) {
  const { w, h, ctx, c, color, line, labelAt } = canvas(
    $("plots"),
    css,
    description,
  );
  const left = Math.min(w * 0.33, 88),
    right = w - 12,
    top = 13,
    bottom = h - 42,
    rail = h - 27;
  const X = (v) => left + v * (right - left);
  const [lo, hi] = domain || [0, 0];
  const scale = Number.isFinite(hi - lo)
    ? 1
    : Math.max(Math.abs(lo), Math.abs(hi));
  const Y = (v) =>
    lo === hi
      ? (top + bottom) / 2
      : bottom -
        ((v / scale - lo / scale) / (hi / scale - lo / scale)) * (bottom - top);
  if (range) {
    ctx.fillStyle = color("shade");
    ctx.fillRect(X(range[0]), top, X(range[1]) - X(range[0]), bottom - top);
    for (const a of range) line(X(a), top, X(a), bottom, "border");
  }
  if (domain) {
    const ticks = lo === hi ? [lo] : [lo, hi];
    if (hi > 0 && lo < 0 && Math.min(bottom - Y(0), Y(0) - top) > 16)
      ticks.push(0);
    for (const v of ticks) {
      line(left, Y(v), right, Y(v), v === 0 ? "border" : "line");
      labelAt(compact(v), left - 8, Y(v) + 4, "right", left - 10);
    }
  }
  // Long TDB offsets can consume the entire plot width on a phone. Borrow
  // the vertical axis margin before compressing either endpoint label.
  const widths = labels.map((s) => ctx.measureText(s).width);
  const start = Math.max(0, Math.min(left, right - widths[0] - widths[1] - 16));
  const half = (right - start - 12) / 2;
  labelAt(labels[0], start, h - 3, "left", half);
  labelAt(labels[1], right, h - 3, "right", half);
  if (
    labels[2] &&
    right - left > 2 * Math.max(widths[0], widths[1]) + widths[2] + 24
  )
    labelAt(labels[2], X(0.5), h - 3, "center");
  if (model != null) {
    ctx.setLineDash([5, 4]);
    for (const [a, b, v] of [
      [0, 0.375, 0],
      [0.375, 0.625, -model],
      [0.625, 1, 0],
    ])
      line(X(a), Y(v), X(b), Y(v), "accent", 1.5);
    for (const a of [0.375, 0.625]) line(X(a), Y(0), X(a), Y(-model), "accent");
    ctx.setLineDash([]);
  }
  if (mean) {
    c.style.cursor = "default";
    ctx.fillStyle = color("data");
    d.folded.forEach((bin, i) => {
      if (bin)
        ctx.fillRect(
          X((i + 0.5) / d.folded.length) - 2,
          Y(bin.value) - 2,
          4,
          4,
        );
    });
    return;
  }
  let mark;
  const points = [];
  ctx.fillStyle = color("data");
  for (const i of indices) {
    const r = rows[i],
      u = x(r);
    if (u < 0 || u > 1) continue;
    const a = X(u),
      rejected = r.excluded.length || r[field] == null,
      b = rejected ? rail : Y(r[field]);
    if (rejected) line(a, b - 2, a, b + 2, "dim");
    else {
      const radius = indices.length > 2500 ? 1 : 1.65;
      ctx.fillRect(a - radius, b - radius, radius * 2, radius * 2);
    }
    points.push([i, a, b]);
    if (i === index) mark = [a, b];
  }
  if (mark) {
    const [a, b] = mark;
    line(a, top, a, rail, "accent");
    ctx.beginPath();
    ctx.arc(a, b, 6, 0, Math.PI * 2);
    ctx.strokeStyle = color("surface");
    ctx.lineWidth = 5;
    ctx.stroke();
    ctx.strokeStyle = color("accent");
    ctx.lineWidth = 2;
    ctx.stroke();
  }
  c.onclick = (event) => {
    const bounds = c.getBoundingClientRect();
    let distance = 18,
      best;
    for (const [i, a, b] of points) {
      const delta = Math.hypot(
        a - event.clientX + bounds.left,
        b - event.clientY + bounds.top,
      );
      if (delta < distance) {
        distance = delta;
        best = i;
      }
    }
    if (best !== undefined) select(best);
  };
}
function note(s, cls = "meta axis") {
  $("plots").append(element("p", s, cls));
}
function overview() {
  const fold = view === "fold",
    r = selected();
  const coord = (row) => (fold ? row.phase + 0.5 : row.x);
  const width = zoom ? 0.125 : 1;
  const start = Math.min(1 - width, Math.max(0, coord(r) - width / 2));
  const a = +rows[0].time,
    b = +rows.at(-1).time;
  const label = (v) => (fold ? compact(v - 0.5) : compactTime(a + (b - a) * v));
  function compactTime(t) {
    return String(+t.toFixed(6));
  }
  const axis = fold ? "Phase · cycles" : "TDB offset · days";
  if (zoom) {
    plot({
      indices: all,
      domain: fluxDomain,
      field: "flux",
      x: coord,
      labels: [label(0), label(1)],
      css: "strip",
      range: [start, start + width],
      description: "Full span and zoom region",
    });
  }
  const contacts = +d.duration / (48 * +d.period);
  plot({
    indices: all,
    domain: fluxDomain,
    field: "flux",
    x: (row) => (coord(row) - start) / width,
    labels: [label(start), label(start + width), axis],
    description: "Native flux by " + axis,
    range: fold && !zoom ? [0.5 - contacts, 0.5 + contacts] : undefined,
  });
  const e = currentEvent();
  if (e && r.offset != null && !zoom) {
    note(
      "Cycle " + r.cycle + " · same exposure in its native time window",
      "mean",
    );
    plot({
      indices: e.indices,
      domain: fluxDomain,
      field: "flux",
      x: eventX,
      labels: eventLabels,
      css: "residual",
      description: "Native flux around this event in time order",
      range: [0.375, 0.625],
    });
  }
  if (!fluxDomain)
    note("No eligible flux. The lower marks locate excluded exposures.");
  text(
    "caption",
    d.meta.flux_column +
      " · " +
      d.meta.flux_unit +
      "  /  " +
      axis +
      (zoom
        ? "  /  8× around selection"
        : fold
          ? "  /  Shaded interval = supplied duration"
          : ""),
  );
}
const eventX = (r) => 0.5 + r.offset / 4;
const eventLabels = [
  "−" + compact(2 * d.duration) + " h",
  "+" + compact(2 * d.duration) + " h",
  "Hours from centre",
];
function detail() {
  const e = currentEvent();
  text(
    "caption",
    "Cycle " +
      selected().cycle +
      " · " +
      (e ? e.center + " d · " : "") +
      "Fixed contacts ±" +
      compact(d.duration / 2) +
      " h",
  );
  if (!e || selected().offset == null) {
    note(
      "This exposure falls outside the displayed event windows. Select a cycle in Compare or return to the timeline.",
    );
    return;
  }
  const indices = e.indices;
  if (e.loss == null) {
    note(
      failure(e) +
        " " +
        e.rejected +
        " of " +
        indices.length +
        " excluded. Native flux · " +
        d.meta.flux_unit,
    );
    plot({
      indices,
      field: "flux",
      domain: extent(
        indices
          .map((i) => rows[i])
          .filter((r) => !r.excluded.length)
          .map((r) => r.flux),
      ),
      x: eventX,
      labels: eventLabels,
      description: "Unsupported event in native units",
    });
    return;
  }
  note("Relative flux · ppm  /  Dashed line = fitted box");
  plot({
    indices,
    domain: shared,
    field: "relative",
    x: eventX,
    labels: eventLabels,
    model: e.loss,
    description: "Event with fitted levels",
  });
  note("Observed − fitted · ppm of baseline");
  const residuals = indices
    .map((i) => rows[i].residual)
    .filter((v) => v != null);
  const max = Math.max(...residuals.map(Math.abs));
  plot({
    indices,
    domain: [-max, max],
    field: "residual",
    x: eventX,
    labels: eventLabels,
    css: "residual",
    description: "Residuals of the fixed-contact box",
  });
}
function stack() {
  text(
    "caption",
    "Relative flux · ppm  /  Common scale  /  Hours from predicted centre",
  );
  if (!events.length) {
    note("No predicted centre in this time span. Review the epoch and period.");
    return;
  }
  const offset = page * group;
  for (const e of events.slice(offset, offset + group)) {
    const head = element("div", undefined, "toolbar rowhead");
    const pick = button("Cycle " + e.cycle, () => {
      select(nearest(e.indices), pick.id);
    });
    pick.id = "cycle-" + e.cycle;
    pick.disabled = !e.indices.length;
    pick.setAttribute(
      "aria-pressed",
      e === currentEvent() && selected().offset != null,
    );
    head.append(
      pick,
      element("span", e.center + " d", "meta"),
      element(
        "span",
        e.loss == null ? "Unavailable" : fmt(e.loss) + " ppm loss",
      ),
    );
    $("plots").append(head);
    if (e.loss == null) {
      note(
        failure(e) +
          (e.indices.length
            ? " " + e.rejected + " of " + e.indices.length + " excluded."
            : ""),
        "gap",
      );
      continue;
    }
    plot({
      indices: e.indices,
      domain: shared,
      field: "relative",
      x: eventX,
      labels: eventLabels,
      css: "stack",
      description: "Relative flux for cycle " + e.cycle,
    });
  }
  note("Folded mean · all " + supported.length + " supported events", "mean");
  if (supported.length) {
    plot({
      indices: [],
      domain: shared,
      labels: eventLabels,
      css: "strip",
      description: "Equal event means on the shared scale",
      mean: true,
    });
    $("plots").append(button("Inspect fold bins", binTable));
    note(
      "Squares show occupied bins · " +
        compact((+d.duration * 4 * 60) / d.folded.length) +
        " min wide. Select a sample to check its bin support.",
    );
  }
  if (
    selected().offset == null ||
    !events.slice(offset, offset + group).includes(currentEvent())
  )
    note("Selected exposure outside these windows.");
}
function binTable() {
  openPanel("Folded mean");
  para(
    "Time from centre in hours · relative flux in ppm · contributing cycles. Choose an occupied bin to visit a contributing exposure.",
  );
  const width = (4 * d.duration) / d.folded.length;
  const members = d.folded.map(() => []);
  rows.forEach((r, i) => {
    if (r.bin != null) members[r.bin].push(i);
  });
  d.folded.forEach((bin, i) => {
    const label =
      i +
      1 +
      " · " +
      compact((i - d.folded.length / 2) * width) +
      " to " +
      compact((i + 1 - d.folded.length / 2) * width) +
      " h";
    if (!bin) {
      para(label + " · empty");
      return;
    }
    details.append(
      button(
        label + " · " + fmt(bin.value, 4) + " ppm · " + bin.count + " cycles",
        () => {
          panel.close();
          select(members[i][0]);
          switchView("event", true);
        },
      ),
    );
  });
}
function ledger() {
  const table = element("table");
  table.append(
    element(
      "caption",
      "Timed rows · flux in " +
        d.meta.flux_unit +
        " · times in TDB offset days",
    ),
  );
  const heads = table.createTHead().insertRow();
  for (const s of [
    "Cadence",
    "Row",
    "Time",
    "Flux",
    "Quality",
    "Cycle",
    "Phase",
    "Residual ppm",
    "Selection",
  ])
    heads.append(element("th", s));
  const body = table.createTBody();
  for (const i of all.slice(page * size, page * size + size)) {
    const tr = body.insertRow(),
      r = rows[i];
    const pick = button((i === index ? "✓ " : "") + r.cadence, () =>
      select(i, "row-" + i),
    );
    pick.id = "row-" + i;
    const th = element("th");
    th.append(pick);
    tr.append(th);
    if (i === index) tr.className = "chosen";
    for (const v of [
      r.row,
      r.time,
      r.flux ?? "—",
      r.quality,
      r.cycle,
      r.phase.toPrecision(9),
      r.residual ?? "—",
      placement(r),
    ])
      tr.append(element("td", v));
  }
  $("ledger").replaceChildren(table);
  text("caption", "Time order · choose a cadence to trace it across views");
}
function paint() {
  $("plots").replaceChildren();
  $("plots").hidden = view === "table";
  $("ledger").hidden = view !== "table";
  if (view === "table") ledger();
  else if (view === "stack") stack();
  else if (view === "event") detail();
  else overview();
}
function update() {
  for (const id of Object.keys(names))
    $(id).setAttribute("aria-pressed", id === view);
  text(
    "heading",
    {
      time: "Light curve",
      fold: "One orbit",
      event: "Individual window",
      stack: "Aligned events",
      table: "Exposure table",
    }[view],
  );
  $("zoom").hidden = view !== "time" && view !== "fold";
  text("zoom", zoom ? "Full span" : "Zoom to sample");
  const pages =
    view === "stack"
      ? Math.ceil(events.length / group)
      : view === "table"
        ? Math.ceil(rows.length / size)
        : 0;
  $("paging").hidden = pages <= 1;
  text("pages", page + 1 + " / " + pages);
  $("prev").disabled = page === 0;
  $("next").disabled = page + 1 >= pages;
  text(
    "key",
    view === "table"
      ? d.untimed + " untimed rows omitted. Dashes indicate unavailable values."
      : "Ring · selected exposure     /     Lower ticks · excluded     /     " +
          d.untimed +
          " untimed rows omitted",
  );
  readout();
  paint();
}

const details = $("details"),
  panel = $("panel");
function openPanel(title, lesson = false) {
  panel.classList.toggle("lesson", lesson);
  text("panelTitle", title);
  details.replaceChildren();
  if (!panel.open) panel.showModal();
  panel.scrollTop = 0;
  $("panelTitle").focus({ preventScroll: true });
}
function para(s) {
  details.append(element("p", s));
}
function method() {
  openPanel("Source & method");
  para(d.case.question);
  para(
    "Case " + d.case.case_id + " · revision " + d.revision + " · " + d.reason,
  );
  para(
    d.meta.product +
      " · release " +
      d.meta.release +
      " · " +
      d.meta.release_notes,
  );
  para("Prepared table SHA-256 · " + d.fingerprint);
  para("Upstream SHA-256 · " + (d.meta.source_sha256 || "Unspecified"));
  para(
    "Supplied epoch " +
      d.epoch +
      " d, period " +
      d.period +
      " d, duration D = " +
      d.duration +
      " h. All times use JD " +
      d.meta.reference_jd +
      " + offset (TDB). Phase wraps at half a cycle. Only centres within the timed span enter Compare.",
  );
  para(
    "Each band needs " +
      d.minimum +
      " finite samples with quality zero and no manual exclusion. The baseline averages the medians from −2D to −D and D to 2D. The core median uses ±0.3D. All bounds are inclusive.",
  );
  para(
    "Loss = 1,000,000 × (1 − core / baseline). The descriptive box uses the core within ±D/2 and baseline elsewhere in ±2D. Its levels are estimated. Contact times are supplied. Residual = (flux − box) / baseline in ppm.",
  );
  para(
    "Compare gives every contributing cycle equal weight per bin. Within each cycle we average eligible relative flux in 64 equal bins over ±2D. Empty bins stay empty. Upward means brighter. No physical fit, significance or host assignment follows.",
  );
  for (const run of d.reviews) {
    const p = run.parameters;
    details.append(element("h3", "Recorded judgements · run " + run.run));
    para(
      "Separate window at " +
        p.center +
        " d · duration " +
        p.duration_hours +
        " h · minimum " +
        p.minimum +
        ". These judgements apply to that run only.",
    );
    for (const [field, review] of Object.entries(run.reviews))
      para(field + " · " + review.value + " — " + review.reason);
  }
  for (const s of d.signals)
    para(
      "Proposed signal · " +
        s.name +
        " · " +
        s.period_days +
        " d · host " +
        (s.host || "unknown") +
        " · representative cadences " +
        s.events.join(", "),
    );
}
function display() {
  openPanel("Display");
  para("Adjust the reading surface. The observation stays fixed.");
  for (const [key, name] of Object.entries(themes)) {
    const b = button(name, () => {
      root.dataset.theme = key;
      for (const choice of details.querySelectorAll("button"))
        choice.setAttribute("aria-pressed", choice === b);
      paint();
    });
    b.setAttribute("aria-pressed", root.dataset.theme === key);
    details.append(b);
  }
  const label = element("label"),
    box = element("input");
  box.type = "checkbox";
  box.checked = root.classList.contains("still");
  box.onchange = () => root.classList.toggle("still", box.checked);
  label.append(box, " Still mode");
  details.append(label);
  para(
    "System reduced motion takes priority. Bookmark to keep this display with your selection.",
  );
}
function diagram(p, integrate) {
  const { w, h, ctx, color, line, labelAt } = canvas(
    details,
    "",
    "Synthetic trapezoid with four contact markers",
  );
  const X = (t) => 12 + ((t + 3) / 6) * (w - 24),
    Y = (v) => 15 - (v / 16000) * (h - 42);
  line(X(-3), 15, X(3), 15);
  const points = [
    [-3, 0],
    ...p.contacts.map((x, i) => [x, i === 1 || i === 2 ? -p.depth : 0]),
    [3, 0],
  ];
  for (const t of p.contacts) line(X(t), 8, X(t), h - 24, "border");
  for (let i = 1; i < points.length; i++) {
    const [a, b] = points[i - 1],
      [u, v] = points[i];
    line(X(a), Y(b), X(u), Y(v), "data", 2);
  }
  if (integrate) {
    ctx.fillStyle = color("accent");
    for (const [x, y] of p.means) ctx.fillRect(X(x) - 3, Y(y) - 3, 6, 6);
  }
  labelAt("−3 h", 12, h - 5);
  labelAt("0", w / 2, h - 5, "center");
  labelAt("+3 h", w - 12, h - 5, "right");
}
let prediction = "",
  stage = 0;
function lesson() {
  openPanel("Two similar depths", true);
  details.append(
    element("p", "Teaching profiles · separate from your case", "eyebrow"),
  );
  para(
    "Slide annotations · A loses 14,618.6 ppm and B loses 14,330.5 ppm. Only 288.1 ppm separates them.",
  );
  if (!stage) {
    para(
      "Which profile would you flag as a possible false positive from depth alone?",
    );
    const choices = element("div", undefined, "options");
    for (const choice of ["A", "B", "Cannot tell"])
      choices.append(
        button(choice, () => {
          prediction = choice;
          stage = 1;
          lesson();
        }),
      );
    details.append(choices);
    return;
  }
  para(
    "Your prediction · " +
      prediction +
      ". Depth alone cannot decide. Compare the flat portions on the same six-hour span.",
  );
  para(
    "Lines are synthetic trapezoids. Times and baseline values come from the slides. No original samples were supplied." +
      (stage > 1 ? " Squares simulate 30-minute exposures." : ""),
  );
  for (const [i, p] of d.profiles.entries()) {
    details.append(
      element(
        "h3",
        (i ? "B" : "A") +
          " · " +
          p.total +
          " h total · " +
          fmt((p.flat / p.total) * 100, 1) +
          "% flat",
      ),
    );
    para(
      "Baseline " +
        p.base +
        " · each slope " +
        p.slope +
        " h · flat " +
        p.flat +
        " h",
    );
    diagram(p, stage > 1);
    para("Contacts (h) · " + p.contacts.join(" / "));
  }
  if (stage === 1)
    details.append(
      button("Reveal interpretation & exposure effects", () => {
        stage = 2;
        lesson();
      }),
    );
  else {
    para(
      "The presenter labelled B a false positive. Its longer slopes could motivate a grazing eclipse test. A has no independent confirmation here.",
    );
    para(
      "Finite integration rounds corners, limb darkening alters the profile and a blended star dilutes depth. Compare odd and even events, look for a secondary eclipse and check resolved images to locate the dimming source.",
    );
  }
  details.append(
    button("Start again", () => {
      stage = 0;
      prediction = "";
      lesson();
    }),
  );
}
function explore() {
  openPanel("Explore this case");
  para(
    "Follow the selected exposure. Escape returns without changing your view.",
  );
  for (const [key, label] of Object.entries({
    time: "Trace the full light curve",
    fold: "Fold on the supplied period",
    event: "Check the box fit and residual",
    stack: "Compare individual events",
    table: "Read exact sample values",
  })) {
    details.append(
      button(label, () => {
        panel.close();
        switchView(key, true);
      }),
    );
  }
  details.append(
    button("Study two teaching profiles", lesson),
    button("Check evidence and assumptions", method),
  );
  para(
    "Related local commands · ingest prepares observations, case records masks and hypotheses, inspect measures one window and reference compares alert policies. Use survey flux on the original SPOC file to compare reductions.",
  );
}
function save() {
  const params = [
    d.key,
    selected().cadence,
    view,
    Number(zoom),
    page,
    root.dataset.theme,
    Number(root.classList.contains("still")),
  ];
  location.hash = params.join("/");
  openPanel("Bookmark this view");
  para(
    "Bookmark the current address in your browser now. It preserves the selected cadence, view, page, zoom and display. Keep this private file in place.",
  );
  para(
    "The bookmark is a snapshot. Choose Bookmark again to save subsequent changes.",
  );
}
function restore() {
  const [key, cadence, mode, z, p, theme, still, ...extra] = location.hash
    .slice(1)
    .split("/");
  const pages =
    mode === "stack"
      ? Math.ceil(events.length / group)
      : mode === "table"
        ? Math.ceil(rows.length / size)
        : 1;
  if (
    key !== d.key ||
    !byCadence.has(cadence) ||
    !Object.hasOwn(names, mode) ||
    !Object.hasOwn(themes, theme) ||
    ![z, still].every((x) => x === "0" || x === "1") ||
    !/^\d+$/.test(p) ||
    +p >= Math.max(1, pages) ||
    extra.length
  ) {
    text(
      "status",
      "Bookmark unavailable for this snapshot. Check the file and revision. Current selection unchanged.",
    );
    return;
  }
  index = byCadence.get(cadence);
  view = mode;
  page = +p;
  zoom = z === "1";
  root.dataset.theme = theme;
  root.classList.toggle("still", still === "1");
  text("status", "");
  update();
}
root.dataset.theme = "night";
text(
  "kind",
  (d.simulated ? "Simulated" : "Case study") + " · Revision " + d.revision,
);
text("title", d.meta.target);
text(
  "source",
  d.meta.observation +
    "  /  " +
    d.meta.flux_column +
    "  /  " +
    rows.length.toLocaleString("en-US") +
    " timed exposures",
);
text("measure", supported.length + " of " + events.length);
text("period", "Period " + d.period + " d · duration " + d.duration + " h");
text(
  "reference",
  "TDB · JD " + d.meta.reference_jd + " + offset days · epoch " + d.epoch,
);
for (const [key, name] of Object.entries(names)) {
  const b = button(name, () => switchView(key));
  b.id = key;
  $("views").append(b);
}
$("jump").onsubmit = (e) => {
  e.preventDefault();
  const i = byCadence.get($("lookup").value.trim());
  if (i === undefined) {
    $("lookup").setCustomValidity("Enter a timed cadence from this revision.");
    $("lookup").reportValidity();
    return;
  }
  select(i);
};
$("lookup").oninput = () => $("lookup").setCustomValidity("");
$("earlier").onclick = () => select(index - 1);
$("later").onclick = () => select(index + 1);
$("scrub").max = rows.length - 1;
$("scrub").oninput = (e) => select(+e.target.value);
$("compare").onclick = () => switchView("stack", true);
$("zoom").onclick = () => {
  zoom = !zoom;
  update();
};
function move(step) {
  page += step;
  if (view === "table") select(page * size);
  else update();
}
$("prev").onclick = () => move(-1);
$("next").onclick = () => move(1);
$("explore").onclick = explore;
$("method").onclick = method;
$("lesson").onclick = lesson;
$("display").onclick = display;
$("save").onclick = save;
$("close").onclick = () => panel.close();
text("status", "");
autoPage();
update();
if (location.hash) restore();
window.addEventListener("hashchange", restore);
let pending;
window.addEventListener("resize", () => {
  cancelAnimationFrame(pending);
  pending = requestAnimationFrame(() => {
    paint();
    if (panel.open && panel.classList.contains("lesson") && stage) lesson();
  });
});
