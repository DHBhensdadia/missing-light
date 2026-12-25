"use strict";
const $ = (id) => document.getElementById(id),
  put = (id, v) => ($(id).textContent = v);
const d = JSON.parse($("data").textContent);
const fmt = (n, p = 2) =>
  n == null
    ? "—"
    : (Math.abs(n) < 0.5 * 10 ** -p ? 0 : n).toLocaleString("en-US", {
        maximumFractionDigits: p,
      });
const axis = (v, p = 1) => {
  const n = Math.abs(v);
  return n >= 99999
    ? v.toExponential(0).replace("+", "")
    : n >= 1000
      ? String(Math.round(v))
      : fmt(v, p);
};
const cap = (s) => s[0].toUpperCase() + s.slice(1);
function append(id, tag, message) {
  const node = document.createElement(tag);
  node.textContent = message;
  $(id).append(node);
  return node;
}
function mark(svg, tag, attrs, text = "") {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  Object.entries(attrs).forEach(([k, v]) => element.setAttribute(k, v));
  element.textContent = text;
  svg.append(element);
  return element;
}
function line(svg, d, stroke = "var(--line)", width = 1, dash = "none") {
  if (d)
    mark(svg, "path", {
      d,
      fill: "none",
      stroke,
      "stroke-width": width,
      "stroke-dasharray": dash,
    });
}

const { scan, clock, local, coverage, variability } = d,
  parity = local.parity,
  chart = $("chart"),
  cursor = $("cursor"),
  blue = "var(--data)",
  orange = "var(--accent)";
const peak = scan.secondary || scan.bright;
let orbital = Boolean(peak),
  position = peak?.index ?? scan.grid / 2,
  visit = Math.max(
    0,
    coverage.findIndex((c) => c.rows),
  ),
  scale = peak?.scale ?? 1;
put("target", d.target);
put(
  "clock",
  fmt(clock.period_days, 7) +
    " d orbit · " +
    fmt(clock.hours, 4) +
    " h duration · " +
    clock.origin +
    " clock",
);
put("basis", d.status);
put(
  "measure",
  local.pooled
    ? fmt(local.pooled.depth, 0) + " ± " + fmt(local.pooled.sigma, 0) + " ppm"
    : "Depth unavailable",
);
put(
  "signal",
  local.visits.length +
    " of " +
    coverage.length +
    " visits · " +
    (local.pooled
      ? "shared profile, formal error"
      : "insufficient local coverage"),
);
put(
  "source",
  "Epoch " +
    clock.epoch +
    " JD TDB · " +
    clock.error_days +
    " d period error · " +
    d.trials +
    " trials per family · seed " +
    d.seed +
    " · specification " +
    d.specification,
);
for (const s of d.sectors)
  append(
    "details",
    "p",
    s.name + " · " + s.column + " · " + s.used + " usable · " + s.source,
  );
$("theme").onchange = () =>
  (document.documentElement.dataset.theme = $("theme").value);
$("still").onchange = () =>
  document.documentElement.classList.toggle("still", $("still").checked);
$("guide").onclick = () => $("method").showModal();
$("close").onclick = () => $("method").close();
$("top").onclick = () => {
  $(orbital ? "orbit" : "events").focus();
  window.scrollTo(0, 0);
};
for (const [i, r] of d.explanations.entries())
  $("story").add(new Option(r.name, i));
function explain() {
  const r = d.explanations[$("story").value];
  put("support", r.support);
  put("tension", r.tension);
  put("test", r.next);
}
$("story").onchange = explain;
explain();
function fact(name, value) {
  const block = append("readout", "div", "");
  for (const [tag, message] of [
    ["dt", name],
    ["dd", value],
  ]) {
    const item = document.createElement(tag);
    item.textContent = message;
    block.append(item);
  }
}
function readPhase(r) {
  put("label", "Orbital phase · " + fmt(scale) + "×");
  put("stamp", fmt(position / scan.grid, 5) + " cycles");
  if (!r) {
    put(
      "notice",
      "Outside the scan. This window overlaps the primary guard or lacks sampling across two cycles.",
    );
    return;
  }
  fact(
    "Direction",
    r.score > 0 ? "Dimming" : r.score < 0 ? "Brightening" : "Flat",
  );
  fact("Box depth", fmt(r.depth, 0) + " ± " + fmt(r.sigma, 0) + " ppm");
  fact("Sector only", fmt(r.sector_only_ppm, 0) + " ppm");
  fact("Signed score", fmt(r.score));
  fact("95% reference", fmt(r.limit, 0) + " ppm");
  fact("Coverage", r.samples + " rows · " + r.cycles + " cycles");
  const ranks = scan.nulls.map(
    (n) =>
      (1 + n.maxima.filter((z) => z >= Math.abs(r.score)).length) /
      (1 + d.trials),
  );
  fact("Largest tail rank", fmt(Math.max(...ranks), 4));
  put(
    "notice",
    (Math.abs(r.depth - r.sector_only_ppm) > 3 * r.sigma
      ? "Sensitive to harmonic removal. "
      : "") +
      (Math.abs(r.score) > scan.threshold
        ? "Beyond the simulated envelope. Check for a nearby signal."
        : "Inside the noise envelope. A weaker eclipse could be hidden."),
  );
}
function readVisit(c, v) {
  put(
    "label",
    "Cycle " +
      (c?.cycle ?? "—") +
      " · " +
      (c ? (c.cycle % 2 ? "odd" : "even") : "no visit"),
  );
  put(
    "stamp",
    c ? Number(c.predicted_jd).toFixed(6) + " JD" : "No predicted centres",
  );
  if (!v) {
    put(
      "notice",
      c?.status === "gap"
        ? "No usable exposures near this visit."
        : "Insufficient coverage for a local fit.",
    );
    return;
  }
  const drop = local.drop_visit.find((x) => x.group === v.cycle);
  fact("Series", d.sectors[v.sector].name);
  fact("Depth", fmt(v.depth, 0) + " ± " + fmt(v.sigma, 0) + " ppm");
  fact("Score without", fmt(drop.retained?.score));
  fact("Expected without", fmt(drop.expected_score));
  fact("Removed vs rest", fmt(drop.contrast_z) + " σ");
  fact("Interior rise", fmt(v.bump) + " at " + fmt(v.bump_hour) + " h");
  fact("Rotation phase", fmt(v.rotation_phase, 3));
  fact(
    "Timing offset",
    v.timing_min == null ? "Unresolved" : fmt(v.timing_min) + " min",
  );
  put(
    "notice",
    v.cycle_range[0] !== v.cycle_range[1]
      ? "Cycle count uncertain. Possible range " +
          v.cycle_range.join(" to ") +
          "."
      : "Rows " +
          v.rows[0] +
          " to " +
          (v.rows[1] - 1) +
          " in time order. Rise scores are selected across the event.",
  );
}
function paint() {
  chart.replaceChildren();
  $("readout").replaceChildren();
  const width = chart.clientWidth,
    height = chart.clientHeight;
  chart.setAttribute("viewBox", "0 0 " + width + " " + height);
  const l = 55,
    right = width - 20,
    w = right - l,
    mid = height / 2 - 5;
  const text = (x, y, s, anchor = "middle") =>
    mark(chart, "text", { x, y, "text-anchor": anchor }, s);
  const rows = scan.points.filter((p) => p.scale === scale);
  const points = orbital ? rows : local.visits;
  if (!points.length) {
    text(
      width / 2,
      mid,
      orbital ? "No repeated windows" : "No supported visits",
    );
    if (orbital) readPhase(null);
    else readVisit(coverage[visit], null);
    updateControls();
    return;
  }
  const extent = orbital
    ? Math.max(2, scan.threshold, ...rows.map((p) => Math.abs(p.score))) * 1.18
    : Math.max(1, ...local.visits.map((v) => Math.abs(v.depth) + v.sigma)) *
      1.15;
  const low = orbital
    ? -extent
    : Math.min(0, ...local.visits.map((v) => v.depth - v.sigma));
  const x = (p) => l + p * w,
    y = (a) => 22 + ((height - 56) * (a - low)) / (extent - low);
  for (let i = 0; i <= 4; i++) {
    const v = low + ((extent - low) * i) / 4;
    line(chart, "M" + l + " " + y(v) + "H" + right);
    text(l - 7, y(v) + 4, axis(v, orbital ? 1 : 0), "end");
  }
  line(chart, "M" + l + " " + y(0) + "H" + right, "var(--border)");
  let selected;
  if (orbital) {
    const guard = ((0.75 + scale / 2) * clock.hours) / (24 * clock.period_days);
    for (const p of [0, 1 - guard])
      mark(chart, "rect", {
        x: x(p),
        y: 22,
        width: guard * w,
        height: height - 56,
        fill: "var(--shade)",
      });
    for (let i = 0; i <= 4; i++) text(x(i / 4), height - 9, fmt(i / 4));
    for (const v of [-scan.threshold, scan.threshold])
      if (scan.threshold != null)
        line(
          chart,
          "M" + l + " " + y(v) + "H" + right,
          "var(--border)",
          1.3,
          "4 5",
        );
    let path = "",
      prev = -2;
    for (const r of rows) {
      path +=
        (prev + 1 === r.index ? "L" : "M") + x(r.phase) + " " + y(r.score);
      prev = r.index;
      if (r.index === position) selected = r;
    }
    line(chart, path, blue, 2);
    if (rows.length < 250)
      for (const r of rows)
        mark(chart, "circle", {
          cx: x(r.phase),
          cy: y(r.score),
          r: 1.5,
          fill: blue,
        });
    readPhase(selected);
  } else {
    const pitch = w / Math.max(coverage.length, 1);
    for (const [i, c] of coverage.entries()) {
      const at = l + pitch * (i + 0.5),
        v = points.find((p) => p.cycle === c.cycle);
      if (i === visit) selected = v;
      if (i % Math.ceil(37 / pitch) === 0) text(at, height - 9, c.cycle);
      if (!v) {
        line(
          chart,
          "M" + at + " 22V" + (height - 34),
          "var(--border)",
          1,
          "2 6",
        );
        continue;
      }
      line(
        chart,
        "M" + at + " " + y(v.depth - v.sigma) + "V" + y(v.depth + v.sigma),
        blue,
        2,
      );
      if (c.cycle % 2)
        mark(chart, "rect", {
          x: at - 4,
          y: y(v.depth) - 4,
          width: 8,
          height: 8,
          fill: blue,
        });
      else mark(chart, "circle", { cx: at, cy: y(v.depth), r: 5, fill: blue });
    }
    readVisit(coverage[visit], selected);
  }
  if (orbital || coverage.length) {
    const at = x(
      orbital ? position / scan.grid : (visit + 0.5) / coverage.length,
    );
    line(chart, "M" + at + " 8V" + (height - 30), orange, 1.5);
    if (selected)
      mark(chart, "circle", {
        cx: at,
        cy: y(orbital ? selected.score : selected.depth),
        r: 5,
        class: "picked",
      });
  }
  updateControls();
}
function updateControls() {
  cursor.setAttribute("aria-valuetext", $("stamp").textContent);
  $("prev").disabled = +cursor.value === 0;
  $("next").disabled = +cursor.value === +cursor.max;
}
function render() {
  $("events").setAttribute("aria-pressed", !orbital);
  $("orbit").setAttribute("aria-pressed", orbital);
  $("widthLabel").hidden = $("jumps").hidden = !orbital;
  $("width").value = scale;
  put("title", orbital ? "Across one orbit" : "Depth by cycle");
  put(
    "units",
    orbital
      ? "Signed score · bright above zero, dim below · orbital phase"
      : "Depth in ppm · circles even, squares odd · cycle number",
  );
  put(
    "summary",
    orbital
      ? "Dashed lines enclose the simulated noise range. Shaded ends protect the primary. Select a phase or use the arrow keys."
      : "Missing visits retain their places. Select a cycle to compare its influence with the expected loss of sensitivity.",
  );
  cursor.max = orbital ? scan.grid - 1 : Math.max(0, coverage.length - 1);
  cursor.disabled = !orbital && !coverage.length;
  cursor.value = orbital ? position : visit;
  paint();
}
function move(value) {
  cursor.value = value;
  if (orbital) position = +cursor.value;
  else visit = +cursor.value;
  paint();
}
$("width").onchange = () => {
  scale = +$("width").value;
  paint();
};
$("orbit").onclick = () => {
  orbital = true;
  render();
};
$("events").onclick = () => {
  orbital = false;
  render();
};
$("half").onclick = () => move(scan.grid / 2);
for (const [id, p] of [
  ["dip", scan.secondary],
  ["other", scan.other],
  ["rise", scan.bright],
]) {
  $(id).disabled = !p;
  $(id).onclick = () => {
    position = p.index;
    scale = p.scale;
    render();
  };
}
cursor.oninput = () => move(cursor.value);
$("prev").onclick = () => move(+cursor.value - 1);
$("next").onclick = () => move(+cursor.value + 1);
chart.onclick = (e) => {
  const f =
    (e.clientX - chart.getBoundingClientRect().left - 55) /
    (chart.clientWidth - 75);
  move(orbital ? Math.round(f * scan.grid) : Math.floor(f * coverage.length));
};
render();
new ResizeObserver(paint).observe(chart);

function note(id, s) {
  append(id, "p", s);
}
note(
  "noise",
  scan.threshold == null
    ? "No repeated phase windows meet the sampling requirements."
    : scan.supported +
        " of " +
        scan.eligible +
        " windows sampled across two or more cycles. Largest reference score " +
        fmt(scan.threshold) +
        ". The ppm reference is the fitted box depth at that score, not a completeness limit.",
);
note(
  "noise",
  "At the original duration · primary " +
    fmt(scan.primary?.score) +
    " · strongest other dip " +
    fmt(scan.same_width.dip?.score) +
    " · brightening " +
    fmt(scan.same_width.bright?.score) +
    ". The primary is measured separately on the full series.",
);
for (const r of scan.nulls)
  note(
    "noise",
    (r.block
      ? "Blocks of " +
        r.block +
        " samples · " +
        r.short_rows +
        " rows in shorter runs"
      : "Independent noise") +
      " · 95th percentile " +
      fmt(r.q95) +
      " · maximum tail rank " +
      fmt(r.tail.rank, 4) +
      " (" +
      r.tail.exceedances +
      " of " +
      d.trials +
      " trials matched or exceeded the observed maximum).",
  );
note(
  "noise",
  "Blocks can miss long correlations. Trial ranks apply to the supplied clock only and include both signs. A secondary may be offset from half an orbit or may be a planet occultation.",
);
if (parity.uncertain_cycles.length)
  note(
    "parity",
    "Withheld. Ambiguous cycle counts at three period errors for " +
      parity.uncertain_cycles.join(", ") +
      ".",
  );
else
  note(
    "parity",
    "Fold at " +
      fmt(parity.period_days, 6) +
      " days · even " +
      fmt(parity.even?.depth, 0) +
      " ppm · odd " +
      fmt(parity.odd?.depth, 0) +
      " ppm · difference " +
      fmt(parity.difference, 0) +
      " ± " +
      fmt(parity.sigma, 0) +
      " ppm. Both parities are required. Equal depths can occur in a binary.",
  );
if (local.best && local.pooled.score >= 3)
  note(
    "parity",
    "Preferred shape · " +
      fmt(local.best.hours) +
      " h · " +
      fmt(100 * local.best.ingress) +
      "% ingress · " +
      fmt(100 * local.best.flat) +
      "% flat. Both a grazing planet and a diluted binary can give this shape.",
  );
for (const r of local.drop_sector)
  note(
    "parity",
    "Without " +
      d.sectors[r.group].name +
      " · " +
      (r.retained
        ? "score " +
          fmt(r.retained.score) +
          " vs " +
          fmt(r.expected_score) +
          " expected · removed versus rest " +
          fmt(r.contrast_z) +
          " formal errors."
        : "no remaining visits."),
  );
note(
  "waves",
  variability.folds.length
    ? "Held out " +
        variability.folds.length +
        " full cycles in turn. Test χ² on matched visit windows · dip " +
        fmt(variability.scores.dip) +
        " · wave " +
        fmt(variability.scores.wave) +
        " · both " +
        fmt(variability.scores.combined) +
        ". Lower is better."
    : "No independently predictable visits in the same series.",
);
for (const a of variability.waves)
  note(
    "waves",
    fmt(a.period, 6) +
      " d" +
      (a.period === clock.rotation_days ? " · supplied rotation" : "") +
      " · " +
      (a.amplitudes
        ? "out-of-event amplitudes " +
          a.amplitudes.map((x) => fmt(x, 1)).join(" and ") +
          " ppm · χ² gain " +
          fmt(a.gain)
        : "insufficient coverage"),
  );
const evo = variability.evolution;
note(
  "waves",
  evo
    ? "Depth modulation at the supplied rotation · " +
        fmt(evo.amplitude, 0) +
        " ppm · χ² gain " +
        fmt(evo.gain) +
        ". Spot crossings may coexist with a planet."
    : "Depth modulation requires a trial rotation and at least five visits with distinct phase support.",
);
note(
  "hosts",
  d.sizes.status +
    " · compare the middle 68% of each fitted radius with individual discovery intervals. These examples overlap. They cannot determine mass or exclude a class.",
);
for (const r of d.sizes.hosts) {
  append(
    "hosts",
    "h3",
    r.name +
      " · flux fraction " +
      fmt(r.fraction) +
      (r.prior ? " · " + r.prior : ""),
  );
  note(
    "hosts",
    r.radius_earth
      ? r.radius_earth.map((x) => fmt(x)).join(" / ") +
          " Earth radii · examples overlapping this interval · " +
          (r.overlap.join(", ") || "none")
      : "Physical radius unavailable.",
  );
  if (r.sensitive) note("hosts", "Radius sensitive to limb prior.");
  for (const message of r.warnings) note("hosts", message);
}
for (const r of d.sizes.references)
  note(
    "hosts",
    r.kind +
      " · " +
      r.name +
      " · " +
      r.earth.map((x) => fmt(x)).join("–") +
      " Earth radii",
  );
