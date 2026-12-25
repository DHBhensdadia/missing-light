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

const { settings: s, detectors: tracks, visits, clocks, links } = d,
  pairs = links.pairs,
  byId = new Map(clocks.map((c) => [c.id, c])),
  cursor = $("cursor"),
  chart = $("chart"),
  blue = "var(--data)",
  gold = "var(--accent)",
  dim = "var(--dim)";
const epochs = Number(s.start_jd),
  jd = (day) => (epochs + day).toFixed(6),
  labels = {
    quality: "Quality",
    background: "Background",
    pointing: "Pointing",
    jump: "Flux jump",
    dim: "Dimming",
  };
let mode = tracks.length ? "time" : "pairs",
  selected = 0,
  pairIndex = 0;
const time = tracks.map(
    (r) =>
      r.peak ??
      Math.max(
        0,
        r.observed.findIndex((n) => n > 0),
      ),
  ),
  period = tracks.map((r) => r.period_peak ?? 0);
const candidates = clocks.filter((c) => !c.known).length;
const canCompare =
  new Set(visits.filter((v) => v.event.score != null).map((v) => v.target))
    .size >= 2;
put(
  "scope",
  d.status +
    " · " +
    tracks.length +
    (tracks.length === 1 ? " detector · " : " detectors · ") +
    d.series.length +
    " series",
);
put(
  "clock",
  s.start_jd +
    " to " +
    s.end_jd +
    " JD" +
    (tracks.length ? " · " + fmt(s.bin_minutes) + " min bins" : ""),
);
put(
  "measure",
  canCompare
    ? links.groups.length + " from " + candidates + " signals"
    : "Insufficient visits",
);
put(
  "config",
  fmt(s.radius_arcsec) +
    " arcsec radius · " +
    d.trials +
    " trials · seed " +
    d.seed +
    " · " +
    s.specification,
);
for (const r of d.series) {
  append("details", "h3", r.target + " · " + r.detector);
  append(
    "details",
    "p",
    r.product + " · " + r.column + " · release " + r.release + " · " + r.notes,
  );
  append(
    "details",
    "p",
    r.timed +
      " timed · " +
      r.untimed +
      " untimed · " +
      r.flagged +
      " flagged · " +
      r.source,
  );
  const missing = Object.keys(r.available).filter((k) => !r.available[k]);
  if (missing.length)
    append("details", "p", "Scores unavailable · " + missing.join(", "));
  if (r.checks?.some((c) => c.status !== "verified"))
    append(
      "details",
      "p",
      "Review FITS check results · " +
        r.checks.map((c) => c.hdu + " " + c.status).join(", "),
    );
}
for (const r of clocks.filter((c) => c.known))
  append(
    "details",
    "p",
    r.id + " · " + r.kind + " · " + r.captured + " · " + r.source,
  );
$("theme").onchange = () =>
  (document.documentElement.dataset.theme = $("theme").value);
$("still").onchange = () =>
  document.documentElement.classList.toggle("still", $("still").checked);
$("guide").onclick = () => $("method").showModal();
$("close").onclick = () => $("method").close();
function focusChart() {
  $(mode).focus();
  $("title").scrollIntoView({ block: "center" });
}
$("top").onclick = focusChart;
function fact(name, v) {
  const block = append("readout", "div", "");
  for (const [tag, message] of [
    ["dt", name],
    ["dd", v],
  ]) {
    const item = document.createElement(tag);
    item.textContent = message;
    block.append(item);
  }
}
for (const [i, r] of tracks.entries()) $("det").add(new Option(r.detector, i));
for (const [i, p] of pairs.entries())
  $("pair").add(new Option(p.fast + " / " + p.slow + " · " + p.state, i));
function layout() {
  chart.replaceChildren();
  $("readout").replaceChildren();
  const width = chart.clientWidth,
    height = chart.clientHeight;
  chart.setAttribute("viewBox", "0 0 " + width + " " + height);
  const left = width > 430 ? 113 : 82,
    right = width - 10,
    space = right - left;
  const text = (x, y, message, anchor = "middle") =>
    mark(chart, "text", { x, y, "text-anchor": anchor }, message);
  const at = (p) => left + space * p;
  return { width, height, left, right, space, text, at };
}
function timeline(t, box) {
  const { left, right, space, text, at } = box,
    i = time[selected],
    n = t.votes.length,
    rows = [
      ["All", t.votes],
      ...Object.entries(t.causes).map(([k, col]) => [labels[k], col]),
    ];
  const groups = Object.keys(t.cells).length;
  put("title", "Simultaneous warnings");
  put(
    "units",
    "Sector " +
      t.sector +
      " · " +
      (t.corrected ? "acquisition time" : "barycentric proxy") +
      " · days from " +
      s.start_jd,
  );
  // Pool to screen columns for display only. Inspection always uses a single bin.
  const stride = Math.ceil(n / space);
  for (const [j, [name, col]] of rows.entries()) {
    const y = 38 + j * 39;
    text(left - 9, y - 5, name, "end");
    line(chart, "M" + left + " " + y + "H" + right);
    let path = "",
      missing = "";
    for (let k = 0; k < n; k += stride) {
      const x = at((k + stride / 2) / n),
        end = Math.min(k + stride, n);
      const value = Math.max(...col.slice(k, end)),
        risk = Math.max(...t.observed.slice(k, end));
      if (value) path += "M" + x + " " + y + "v-" + (27 * value) / groups;
      if (!risk) missing += "M" + x + " " + (y - 3) + "v6";
    }
    line(
      chart,
      path,
      j ? blue : "var(--ink)",
      Math.max(1, ((space * stride) / n) * 0.82),
    );
    line(chart, missing, "var(--border)", Math.max(1, (space * stride) / n));
  }
  const ticks = space < 280 ? 2 : 4;
  for (let k = 0; k <= ticks; k++)
    text(
      at(k / ticks),
      267,
      fmt((((n * k) / ticks) * s.bin_minutes) / 1440, 2),
      k === ticks ? "end" : k ? "middle" : "start",
    );
  const x = at((i + 0.5) / n);
  line(chart, "M" + x + " 5V248", gold, 1.8);
  mark(chart, "circle", {
    cx: x,
    cy: 38 - (27 * t.votes[i]) / groups,
    r: 4,
    fill: gold,
  });
  put(
    "summary",
    "Each row counts sky groups from zero to " +
      groups +
      ". Short marks across the baseline indicate missing coverage. " +
      (stride > 1 ? "Narrow columns show maxima. " : "") +
      "Select a time or use the arrow keys.",
  );
  put("label", t.detector + " · bin " + (i + 1));
  put("stamp", jd((i * s.bin_minutes) / 1440) + " JD");
  fact(
    "Flagged groups",
    t.observed[i] ? t.votes[i] + " of " + t.observed[i] : "No coverage",
  );
  const peers = tracks.filter((r) => r !== t && r.sector === t.sector);
  const sum = (k) => peers.reduce((n, r) => n + r[k][i], 0);
  fact(
    "Other CCDs",
    sum("observed") ? sum("votes") + " of " + sum("observed") : "Unavailable",
  );
  fact("Largest count", t.maximum);
  fact("Peak tail rank", fmt(t.tail?.rank, 4));
  const sel = d.series.filter(
    (r) => r.detector === t.detector && r.bins.includes(i),
  );
  const hits = sel.filter((r) =>
    Object.values(r.triggers).some((a) => a.includes(i)),
  );
  put(
    "notice",
    !t.observed[i]
      ? "No sampled apertures in this bin."
      : !t.tail
        ? "Only one independent sky group. Shared timing is unresolved."
        : "The rank tests this detector’s maximum across all bins. An alert can coincide with a genuine transit.",
  );
  const byCause = new Map();
  for (const r of hits) {
    const why = Object.keys(labels)
      .filter((k) => r.triggers[k].includes(i))
      .map((k) => labels[k])
      .join(", ");
    if (!byCause.has(why)) byCause.set(why, []);
    byCause.get(why).push(r.target);
  }
  put(
    "selection",
    hits.length
      ? [...byCause]
          .map(([k, names]) => k + " · " + names.join(", "))
          .join(" / ")
      : sel.length
        ? "No thresholds crossed in observed rows."
        : "Gap in coverage.",
  );
}
function periods(t, box) {
  const { left, right, space, text, at } = box,
    i = period[selected],
    n = t.periods.length;
  put("title", "Supplied period concentrations");
  put("units", "Fraction of sky groups with a supplied clock · days");
  const row = t.periods[i];
  if (!row) {
    text(box.width / 2, 130, "No clocks on this detector");
    put("label", t.detector);
    put("stamp", "Unavailable");
    put("notice", "Supply candidate periods for this detector.");
    put("summary", "No periods to compare.");
    put("selection", "");
    return;
  }
  const count = t.clock_cells.length;
  for (const [j, name] of ["Selected", "Other CCDs"].entries()) {
    const y = 104 + 119 * j;
    text(left - 9, y - 30, name, "end");
    line(chart, "M" + left + " " + y + "H" + right);
    if (j && !row.other_cells) {
      text(at(0.5), y - 30, "Unavailable");
      continue;
    }
    for (const [idx, p] of t.periods.entries()) {
      const x = at((idx + 0.5) / n),
        score = j ? p.others / p.other_cells : p.count / count;
      line(
        chart,
        "M" + x + " " + y + "v-" + score * 84,
        idx === i ? gold : blue,
        Math.min(16, (space / n) * 0.63),
      );
    }
  }
  line(chart, "M" + at((i + 0.5) / n) + " 9V236", gold, 1.5, "3 4");
  const step = Math.max(1, Math.ceil((68 * n) / space));
  t.periods.forEach((p, j) => {
    if (j % step === 0) text(at((j + 0.5) / n), 259, axis(p.days, 3));
  });
  put(
    "summary",
    "Ordered by period with equal spacing. Each bar counts a group once within a factor of 1.005. The two rows run from zero to 100%.",
  );
  put("label", t.detector);
  put("stamp", fmt(row.days, 7) + " days");
  fact("Selected", row.count + " of " + count);
  fact(
    "Other CCDs",
    row.other_cells ? row.others + " of " + row.other_cells : "Unavailable",
  );
  fact(
    "Excess",
    row.excess == null ? "—" : fmt(row.excess * 100, 1) + " points",
  );
  fact("Peak tail rank", fmt(t.period_tail?.rank, 4));
  put(
    "notice",
    t.period_tail
      ? "Peak rank compares all supplied periods and detectors in the sector. A concentration can be astrophysical."
      : "No other detector with supplied periods in this sector.",
  );
  const members = t.clock_cells.flat();
  put(
    "selection",
    "Signals here · " +
      (clocks
        .filter(
          (c) =>
            !c.known &&
            members.includes(c.target) &&
            Math.abs(Math.log(row.days / c.period_days)) <= Math.log(1.005),
        )
        .map((c) => c.id)
        .join(", ") || "none at this period"),
  );
}
function comparison(box) {
  const { width, left, right, text, at } = box,
    p = pairs[pairIndex];
  put("title", "Predicted centres");
  put("units", "Barycentric time · days from " + s.start_jd);
  if (!p) {
    text(width / 2, 135, "No pair to compare");
    put("label", "Clock evidence");
    put("stamp", "Unavailable");
    put("notice", "Supply at least two clocks including a candidate.");
    put("selection", "");
    put("summary", "No predicted links.");
    return;
  }
  const fast = byId.get(p.fast),
    slow = byId.get(p.slow);
  for (const [j, c] of [fast, slow].entries()) {
    const y = 76 + j * 118;
    text(left - 8, y + 4, j ? "Longer" : "Shorter", "end");
    line(chart, "M" + left + " " + y + "H" + right);
    for (let k = Math.ceil(-c.day / c.period_days); ; k++) {
      const day = c.day + k * c.period_days;
      if (day >= s.span) break;
      const x = at(day / s.span),
        featured = p.common.some((pair) => pair[j] === k);
      line(
        chart,
        "M" + x + " " + (y - 25) + "v50",
        featured ? gold : blue,
        featured ? 3 : 1.5,
      );
      if (featured) mark(chart, "circle", { cx: x, cy: y, r: 4, fill: gold });
    }
  }
  text(left, 258, "0", "start");
  text(at(0.5), 258, fmt(s.span / 2));
  text(right, 258, fmt(s.span), "end");
  put(
    "summary",
    "Ticks are predictions. Circles mark qualifying dips in both signals used for this pair. Change the pair with the slider.",
  );
  put(
    "label",
    p.edge
      ? "Direct candidate link"
      : p.reference
        ? "Reference comparison"
        : "Pair comparison",
  );
  put("stamp", cap(p.state));
  fact("Sky distance", fmt(p.arcsec, 2) + "″");
  fact("Nearest ratio", p.multiple + " to 1");
  fact("Period mismatch", fmt(p.period_difference_min, 3) + " min");
  fact(
    "Timing test",
    p.worst
      ? fmt(p.worst.offset_min, 2) + " / ±" + fmt(p.worst.limit_min, 2) + " min"
      : "Unavailable",
  );
  const measured = [p.fast, p.slow].every((id) =>
    visits.some((v) => v.id === id && v.event.score != null),
  );
  fact(
    "Common dips",
    measured && p.state === "compatible" ? p.common.length : "Unavailable",
  );
  const axis = p.axes.filter((a) => a.shared_row || a.shared_column);
  fact(
    "Detector alignment",
    axis
      .map(
        (a) =>
          a.detector +
          (a.shared_row ? " row" : "") +
          (a.shared_column ? " column" : ""),
      )
      .join(", ") || (p.axes.length ? "None" : "Unknown"),
  );
  put(
    "notice",
    p.same_target
      ? "Same target. Distinct signals stay separate."
      : p.edge
        ? "Proximity and repeated dips support a possible copy. Check the family audit."
        : p.state === "compatible"
          ? "Timing alone cannot identify a source. A chance alignment remains possible."
          : "No family assigned. Check the errors, baseline and alternate clocks.",
  );
  put(
    "selection",
    [fast, slow]
      .map(
        (c) =>
          c.id +
          " · " +
          c.target +
          " · " +
          fmt(c.period_days, 7) +
          " d" +
          (c.known ? " · " + c.kind + " · " + c.source : ""),
      )
      .join("   /   "),
  );
}

function paint() {
  const box = layout(),
    t = tracks[selected];
  const max =
    mode === "pairs"
      ? pairs.length - 1
      : mode === "time"
        ? t.votes.length - 1
        : t.periods.length - 1;
  cursor.max = Math.max(0, max);
  cursor.value =
    mode === "pairs"
      ? pairIndex
      : mode === "time"
        ? time[selected]
        : period[selected];
  cursor.disabled = max < 1;
  $("prev").disabled = +cursor.value === 0;
  $("next").disabled = +cursor.value >= max;
  $("pair").value = pairIndex;
  $("det").value = selected;
  $("detLabel").hidden = mode === "pairs";
  $("pairLabel").hidden = mode !== "pairs" || !pairs.length;
  $("peak").hidden = mode === "pairs";
  $("peak").disabled = mode === "time" ? t.peak == null : !t?.periods.length;
  for (const id of ["time", "period", "pairs"]) {
    $(id).disabled = id === "pairs" ? !pairs.length : !tracks.length;
    $(id).setAttribute("aria-pressed", mode === id);
  }
  if (mode === "time") timeline(t, box);
  else if (mode === "period") periods(t, box);
  else comparison(box);
  cursor.setAttribute(
    "aria-valuetext",
    mode === "pairs" && pairs.length
      ? pairs[pairIndex].fast + " and " + pairs[pairIndex].slow
      : $("stamp").textContent,
  );
}
function move(i) {
  cursor.value = i;
  if (mode === "pairs") pairIndex = +cursor.value;
  else if (mode === "time") time[selected] = +cursor.value;
  else period[selected] = +cursor.value;
  paint();
}
for (const id of ["time", "period", "pairs"])
  $(id).onclick = () => {
    mode = id;
    paint();
  };
$("det").onchange = () => {
  selected = +$("det").value;
  paint();
};
$("pair").onchange = () => move(+$("pair").value);
$("peak").onclick = () =>
  move(mode === "time" ? tracks[selected].peak : tracks[selected].period_peak);
cursor.oninput = () => move(cursor.value);
$("prev").onclick = () => move(+cursor.value - 1);
$("next").onclick = () => move(+cursor.value + 1);
chart.onclick = (e) => {
  if (mode === "pairs" || cursor.disabled) return;
  const rect = chart.getBoundingClientRect(),
    left = rect.width > 430 ? 113 : 82;
  move(
    Math.floor(
      ((e.clientX - rect.left - left) / (rect.width - left - 10)) *
        (+cursor.max + 1),
    ),
  );
};
function windowEvidence() {
  const v = visits[$("visit").value],
    e = v.event;
  put("state", cap(v.state) + " · " + v.target);
  put(
    "depth",
    jd(e.day) +
      " JD TDB · " +
      (e.depth == null
        ? "Depth unavailable"
        : fmt(e.depth, 0) + " ppm · score " + fmt(e.score)) +
      " · " +
      e.usable +
      " of " +
      e.rows +
      " cadences usable",
  );
  put(
    "warning",
    "Triggers · " +
      (e.triggers.join(", ") || (e.rows ? "none observed" : "no coverage")) +
      " · quality mask " +
      (e.quality_or == null ? "—" : "0x" + e.quality_or.toString(16)),
  );
  put(
    "controls",
    v.quiet +
      " quiet controls of " +
      v.controls.length +
      " tested. " +
      v.controls
        .map(
          (c) =>
            jd(c.day) +
            " JD · " +
            (c.triggers.join(", ") || c.status) +
            (c.depth == null ? "" : " · " + fmt(c.depth, 0) + " ppm"),
        )
        .join(" / "),
  );
  $("near").replaceChildren();
  for (const bit of e.bits)
    append(
      "near",
      "p",
      "Quality " +
        bit.value +
        (bit.name ? " · " + bit.name : "") +
        " · " +
        bit.count +
        " cadences",
    );
  const record = d.series.find(
    (r) => r.target === v.target && r.detector === v.detector,
  );
  append(
    "near",
    "p",
    record.product + " · release " + record.release + " · " + record.notes,
  );
  if (e.rows && Object.keys(e.peaks).length < 4)
    append(
      "near",
      "p",
      "Some diagnostic scores are unavailable in this window.",
    );
  for (const [k, r] of Object.entries(e.peaks))
    append(
      "near",
      "p",
      labels[k] + " · " + fmt(r.score) + " at cadence " + r.cadence,
    );
  const byTrigger = new Map();
  for (const p of v.peers) {
    const category =
      (p.same_detector ? "Same CCD" : "Other CCD") +
      (p.nearby ? " · nearby" : "") +
      " · " +
      (p.rows ? p.triggers.join(", ") || "no trigger" : "no coverage") +
      (p.shared_bits.length
        ? " · common bits " + p.shared_bits.join(", ")
        : "");
    if (!byTrigger.has(category)) byTrigger.set(category, []);
    byTrigger.get(category).push(p.target);
  }
  for (const [description, targets] of byTrigger)
    append("near", "p", description + " · " + targets.join(", "));
  if (!v.peers.length) append("near", "p", "No peer comparison available.");
  $("locate").disabled = v.peak == null;
}
$("window").hidden = !visits.length;
if (visits.length) {
  for (const [i, v] of visits.entries())
    $("visit").add(
      new Option(v.id + " · cycle " + v.cycle + " · " + v.state, i),
    );
  $("visit").selectedIndex = Math.max(
    0,
    visits.findIndex((v) => v.state === "shared warning"),
  );
  $("visit").onchange = windowEvidence;
  $("locate").onclick = () => {
    const v = visits[$("visit").value];
    selected = tracks.findIndex((t) => t.detector === v.detector);
    time[selected] = v.peak;
    mode = "time";
    paint();
    focusChart();
  };
  windowEvidence();
}
put(
  "association",
  links.groups.length
    ? links.groups.map((g) => g.join(" + ")).join(" / ")
    : canCompare
      ? "No complete family"
      : "Two measured targets required",
);
const shifts = links.shifts;
put(
  "chance",
  shifts.eligible
    ? shifts.groups.any_count +
        " of " +
        d.trials +
        " shifted fields also yielded a family. Coincidence is possible. No parent assigned."
    : "No eligible cross-target pairs for the shift control. No accidental-link rate inferred.",
);
for (const [i, p] of pairs.entries()) {
  if (p.state !== "compatible" || $("links").children.length >= 4) continue;
  const action = append(
    "links",
    "button",
    p.fast +
      " / " +
      p.slow +
      (p.edge ? " · direct" : p.nearby ? " · nearby" : " · distant"),
  );
  action.onclick = () => {
    mode = "pairs";
    pairIndex = i;
    paint();
    focusChart();
  };
}
if (pairs.length > 4)
  append(
    "null",
    "p",
    "Use Clocks to inspect all " +
      pairs.length +
      " pairs, including timing mismatches.",
  );
if (links.bridges.length)
  append(
    "null",
    "p",
    "Unresolved chain · " +
      links.bridges.map((a) => a.join(" / ")).join(", ") +
      ". Missing direct links prevent a family.",
  );
if (shifts.eligible)
  for (const k of ["alignments", "edges", "groups"]) {
    const item = shifts[k];
    append(
      "null",
      "p",
      cap(k) +
        " · " +
        item.observed +
        " observed · " +
        fmt(item.mean, 3) +
        " shifted mean · rank " +
        fmt(item.rank, 4),
    );
  }
append(
  "null",
  "p",
  "One phase offset per target preserves its listed signals. Timing shifts condition on supplied periods, positions and measured cycle labels. They do not simulate a fresh search.",
);
paint();
new ResizeObserver(paint).observe(chart);
