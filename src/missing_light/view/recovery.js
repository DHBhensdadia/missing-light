"use strict";
const $ = (id) => document.getElementById(id);
const report = JSON.parse($("data").textContent);
const { slices, grid, stamp } = report;
const stages = {
  geometry: "Geometry",
  coverage: "Coverage",
  control: "Original",
  cleaning: "Cleaning",
  search: "Search",
  host: "Host",
  classification: "Depth & repeat",
  ranking: "Review limit",
};
const node = (tag, content) => {
  const el = document.createElement(tag);
  if (content != null) el.textContent = content;
  return el;
};
const fmt = (v, digits = 2) => (v == null ? "—" : v.toFixed(digits));
const pct = (v) => fmt(100 * v, 1) + "%";
const ratio = (q) => q.hits + " / " + q.total;
const list = (values) => {
  const dl = node("dl");
  for (const [key, v] of values) {
    const box = node("div");
    box.append(node("dt", key), node("dd", v ?? "—"));
    dl.append(box);
  }
  return dl;
};
const axis = (layer, key) =>
  [...new Set(layer.cells.map((c) => c[key]))].sort((a, b) => a - b);
const coords = (c) => c.period + " d · k " + c.radius;
const labels = (s) => s.star + " · b " + s.impact;
let layer,
  cell,
  draw,
  previous = null;
const marks = new Map(),
  buttons = new Map(),
  paths = [];
for (const s of slices) $("slice").add(new Option(labels(s)));
for (const stage of report.flow) {
  const li = node("li"),
    track = node("i"),
    fill = node("b"),
    count = node("span");
  track.append(fill);
  track.setAttribute("aria-hidden", "true");
  li.append(node("span", stages[stage.stage]), track, count);
  $("path").append(li);
  paths.push({ li, fill, count });
}
$("context").textContent =
  (stamp.simulated ? "Simulated field" : "Measured field") +
  " · Sector " +
  stamp.identity.SECTOR +
  " · injected signals";
$("missing").hidden = report.stars.length > 1;
$("missing").textContent =
  "Only one star is modelled. Host assignments are withheld. Choose Detected / all to see period recovery.";
function paint() {
  const rs = axis(layer, "radius").reverse(),
    ps = axis(layer, "period");
  const map = $("map");
  map.replaceChildren();
  buttons.clear();
  map.style.setProperty("--columns", ps.length);
  map.classList.toggle(
    "compact",
    layer.cells.every((c) => c.draws.length < 100) &&
      ps.every((x) => String(x).length <= 4),
  );
  const header = map.createTHead().insertRow();
  for (const p of ["k", ...ps]) {
    const th = node("th", p);
    th.scope = "col";
    header.append(th);
  }
  const body = map.createTBody();
  const colors = getComputedStyle(document.documentElement);
  const rgb = (key) =>
    colors
      .getPropertyValue(key)
      .trim()
      .slice(1)
      .match(/../g)
      ?.map((x) => parseInt(x, 16)) || [];
  const low = rgb("--low"),
    high = rgb("--high");
  for (const r of rs) {
    const row = body.insertRow(),
      th = node("th", r);
    th.scope = "row";
    row.append(th);
    for (const p of ps) {
      const td = row.insertCell(),
        c = layer.cells.find((c) => c.period === p && c.radius === r);
      if (!c) {
        td.className = "blank";
        td.textContent = "·";
        td.setAttribute("aria-label", "Untested");
        continue;
      }
      const q = c[$("metric").value],
        rate = q.rate;
      const b = node(
        "button",
        q.hits + "/" + q.total + (rate === null ? "⁎" : ""),
      );
      b.type = "button";
      b.setAttribute(
        "aria-label",
        b.textContent +
          ", " +
          coords(c) +
          (rate === null ? ", too few trials" : ""),
      );
      b.title = coords(c) + " · " + ratio(q);
      if (rate == null) b.className = "sparse";
      else {
        b.style.background =
          "color-mix(in srgb, var(--high) " + rate * 100 + "%, var(--low))";
        const luminance = low.reduce((sum, v, i) => {
          const channel = Math.round(v + (high[i] - v) * rate) / 255;
          const linear =
            channel <= 0.04045
              ? channel / 12.92
              : ((channel + 0.055) / 1.055) ** 2.4;
          return sum + [0.2126, 0.7152, 0.0722][i] * linear;
        }, 0);
        b.style.color = luminance > 0.179 ? "#000" : "#fff";
      }
      b.onclick = () => {
        previous = null;
        select(c, c.draws[0]);
      };
      b.onkeydown = (e) => {
        const dx = { ArrowLeft: -1, ArrowRight: 1 }[e.key] || 0,
          dy = { ArrowUp: -1, ArrowDown: 1 }[e.key] || 0;
        if (!dx && !dy) return;
        e.preventDefault();
        let x = td.cellIndex + dx,
          y = row.sectionRowIndex + dy;
        while (body.rows[y]?.cells[x]) {
          const target = body.rows[y].cells[x].querySelector("button");
          if (target) {
            target.focus();
            break;
          }
          x += dx;
          y += dy;
        }
      };
      td.append(b);
      buttons.set(c, b);
    }
  }
}
function mass() {
  const q = cell[$("metric").value];
  $("fraction").textContent =
    ratio(q) + (q.rate == null ? "" : " · " + pct(q.rate));
  $("coordinate").textContent = coords(cell);
  const range = document.querySelector(".range");
  range.hidden = !q.interval;
  if (q.interval) {
    const [lo, hi] = q.interval;
    range.firstElementChild.style.left = 100 * lo + "%";
    range.firstElementChild.style.width = 100 * (hi - lo) + "%";
    range.lastElementChild.style.left = 100 * q.rate + "%";
    $("interval").textContent =
      "95% Wilson interval · " +
      pct(lo) +
      " to " +
      pct(hi) +
      " · phase draws only";
  } else
    $("interval").textContent = q.total
      ? "Too few trials for a rate. At least " +
        report.minimum +
        " are required."
      : "No eligible trials in this cell.";
}
function select(c, d) {
  cell = c;
  for (const [entry, b] of buttons) b.setAttribute("aria-pressed", entry === c);
  $("map")
    .querySelectorAll("th")
    .forEach((th) => th.classList.remove("active"));
  const td = buttons.get(c).parentElement;
  td.parentElement.cells[0].classList.add("active");
  $("map").tHead.rows[0].cells[td.cellIndex].classList.add("active");
  mass();
  marks.clear();
  $("rail").replaceChildren();
  $("draw").replaceChildren();
  for (const a of c.draws) {
    $("draw").add(new Option(a.id + " · " + fmt(a.phase, 5), a.id));
  }
  for (const a of [...c.draws].sort((a, b) => a.phase - b.phase)) {
    const b = node("button");
    b.title = "Phase " + fmt(a.phase, 5) + " · " + a.stop;
    b.setAttribute("aria-label", a.id + " · " + b.title);
    b.classList.toggle("kept", a.stop === "recovered");
    b.onclick = () => {
      previous = null;
      follow(a);
    };
    marks.set(a, b);
    $("rail").append(b);
  }
  follow(d);
}
function reveal(el) {
  const panel = el.closest(".pan,#rail");
  if (!panel) return;
  const b = el.getBoundingClientRect(),
    p = panel.getBoundingClientRect();
  if (b.left < p.left + 64 || b.right > p.right - 4)
    panel.scrollLeft += b.left - p.left - p.width / 2 + b.width / 2;
  if (b.top < p.top + 28 || b.bottom > p.bottom - 5)
    panel.scrollTop += b.top - p.top - p.height / 2 + b.height / 2;
}
function follow(d) {
  draw = d;
  $("draw").value = d.id;
  for (const [a, b] of marks) b.setAttribute("aria-pressed", a === d);
  reveal(marks.get(d));
  reveal(buttons.get(cell));
  const success = d.stop === "recovered";
  $("marker").textContent = "Draw " + d.id + " · φ " + fmt(d.phase, 5);
  $("result").textContent = success
    ? "Reached review"
    : "Stopped at " + stages[d.stop].toLowerCase();
  $("reason").textContent = d.reason;
  let passed = true;
  cell.flow.forEach((step, i) => {
    const { li, fill, count } = paths[i];
    const stop = d.stop === step.stage;
    li.classList.toggle("later", !passed);
    li.classList.toggle("stop", stop);
    count.textContent = step.lost + " / " + step.entered;
    fill.style.width = (100 * step.passed) / cell.draws.length + "%";
    if (stop) passed = false;
  });
  const alt = success ? null : comparison();
  $("compare").hidden = !alt;
  $("back").hidden = !previous;
  const msg = previous
    ? "Compared with " +
      coords(previous.cell) +
      " at phase " +
      fmt(previous.draw.phase, 5) +
      " · " +
      previous.draw.stop +
      "."
    : success
      ? "This is a simulated recovery. A compatible depth cannot establish the cause."
      : alt
        ? "A recovery on this star · " +
          coords(alt.cell) +
          " · phase " +
          fmt(alt.draw.phase, 5) +
          " · b " +
          alt.layer.impact +
          "."
        : "No reviewed injection on this star. Other stars cannot supply a counterexample.";
  $("explain").textContent = msg;
}
function comparison() {
  // Hold the host fixed. Prefer a single altered coordinate, then phase pairing.
  let candidate = null,
    lowest = Infinity;
  for (const s of slices) {
    if (s.star !== layer.star) continue;
    for (const c of s.cells)
      for (const d of c.draws) {
        if (d.stop !== "recovered") continue;
        const delta = Math.abs(draw.phase - d.phase);
        const count =
          Number(delta !== 0) +
          Number(s !== layer) +
          Number(c.period !== cell.period) +
          Number(c.radius !== cell.radius);
        const dist =
          100 * count +
          20 * Number(s !== layer) +
          10 * Number(delta !== 0) +
          Math.abs(Math.log(c.period / cell.period)) +
          Math.abs(Math.log(c.radius / cell.radius)) +
          Math.min(delta, 1 - delta);
        if (dist < lowest) {
          lowest = dist;
          candidate = { layer: s, cell: c, draw: d };
        }
      }
  }
  return candidate;
}
function openLayer(s, c = s.cells[0], d = c.draws[0]) {
  layer = s;
  $("slice").selectedIndex = slices.indexOf(s);
  $("description").textContent =
    "T " +
    fmt(s.mag) +
    " · activity " +
    (s.activity_ppm == null ? "unknown" : s.activity_ppm + " ppm") +
    " · " +
    report.frames +
    " usable exposures";
  paint();
  select(c, d);
}
$("compare").onclick = () => {
  const alt = comparison();
  if (!alt) return;
  previous = { layer, cell, draw };
  openLayer(alt.layer, alt.cell, alt.draw);
  $("back").focus({ preventScroll: true });
};
$("back").onclick = () => {
  const p = previous;
  previous = null;
  openLayer(p.layer, p.cell, p.draw);
  $("compare").focus({ preventScroll: true });
};
$("draw").onchange = () => {
  previous = null;
  follow(cell.draws[$("draw").selectedIndex]);
};
$("slice").onchange = () => {
  previous = null;
  openLayer(slices[$("slice").selectedIndex]);
};
$("metric").onchange = () => openLayer(layer, cell, draw);
$("theme").onchange = () => {
  document.documentElement.dataset.theme = $("theme").value;
  openLayer(layer, cell, draw);
};
$("reset").onclick = () => {
  previous = null;
  $("metric").selectedIndex = 0;
  openLayer(slices[0]);
  $("slice").focus();
};
function panel(title, ...items) {
  $("heading").textContent = title;
  $("details").replaceChildren(...items);
  $("panel").showModal();
  $("panel").scrollTop = 0;
}
$("close").onclick = () => $("panel").close();
$("inspect").onclick = () => {
  const d = draw,
    p = d.peaks?.clean,
    v = p?.vet,
    raw = d.peaks?.raw;
  const facts = [
    ["Injection", d.id + " · " + layer.star],
    ["Period and ratio", coords(cell)],
    ["Phase", fmt(d.phase, 7)],
    [
      "Contact span",
      d.support ? fmt(24 * d.support.duration, 3) + " h" : "No transit",
    ],
    ["Covered cycles", d.support?.cycles.length],
    ["Affected exposures", d.support?.samples],
    ["Intrinsic loss (ppm)", fmt(d.support?.intrinsic_ppm)],
    ["Peak aperture loss (ppm)", fmt(d.aperture_ppm)],
    ["Original forced score", fmt(d.control?.score)],
    [
      "Power after correction",
      d.retained_power == null ? "—" : pct(d.retained_power),
    ],
    ["Raw score", fmt(raw?.score)],
    ["Raw clock", raw?.match],
    ["Corrected score", fmt(p?.score)],
    ["Required score", grid.threshold],
    ["Winning period (d)", fmt(p?.period, 5)],
    ["Clock match", p?.match],
    ["Dim cycles", v?.dips],
    ["Assigned star", v?.host],
    ["Depth screen", v?.cause],
    ["Rank", d.rank ? d.rank.join(" – ") : "—"],
    ["Review places", grid.capacity],
  ];
  const items = [node("p", d.reason), list(facts)];
  if (v?.fits?.length) {
    items.push(
      node("h3", "Difference image"),
      node(
        "p",
        "Fitted loss by star with the formal uncertainty. The model allows one source at a time.",
      ),
    );
    for (const f of v.fits)
      items.push(
        list([
          [f.star, pct(f.depth) + " ± " + pct(f.error)],
          ["Signal / noise", fmt(f.snr)],
          ["Mean squared residual", fmt(f.residual)],
        ]),
      );
  }
  panel("Draw " + d.id, ...items);
};
$("guide").onclick = () => {
  const label = node("label", " Reduce transitions"),
    box = node("input");
  box.type = "checkbox";
  box.checked = document.documentElement.dataset.still === "true";
  box.onchange = () => (document.documentElement.dataset.still = box.checked);
  label.prepend(box);
  panel(
    "Method and source",
    node(
      "p",
      "Each trial removes light from one star in the original pixels. The search sees only the changed measurements. The exposure model uses a uniform circular disk and retains the recorded noise.",
    ),
    node("h3", "Reading the map"),
    node(
      "p",
      "Period and radius ratio k are discrete settings. Impact b is in stellar radii. Dots mark untested pairs. Activity and brightness describe the selected star. Rates condition on this field and uniform phases. Cells share draws.",
    ),
    node(
      "p",
      "Detected means the winning corrected period and epoch matched above threshold. Reviewed also requires host agreement, repeated dips, compatible depth and a queue slot. Eligible excludes geometry, gaps and compromised original controls. The phase trace always shows the full path.",
    ),
    node(
      "p",
      "Each bar shows how many draws in this cell survived the step. The numbers give losses over entries. The comparison keeps the star fixed and prefers fewer changes. A dash means a quantity was unavailable.",
    ),
    list([
      ["Stamp", stamp.identity.TICID],
      ["Field", report.scene_source],
      ["Catalogue", report.scene_date],
      ["Omitted frames", report.excluded],
      ["Common pixels", report.pixels],
      ["Exposure (s)", report.exposure_s],
      [
        "Injection / model width (px)",
        report.inject_sigma + " / " + report.model_sigma,
      ],
      ["Search periods", grid.periods.length],
      ["Box duration (h)", grid.hours],
      ["Score cut", grid.threshold],
      ["Queue size", grid.capacity],
      ["Phase seed", report.seed],
      ["Stamp SHA-256", stamp.sha256],
      ["Plan SHA-256", report.plan],
    ]),
    label,
  );
};
$("budget").onclick = () => {
  const survey = report.survey;
  if (!survey) {
    panel(
      "Survey alerts",
      node(
        "p",
        "No complete null surveys were supplied. The alert budget is unknown.",
      ),
    );
    return;
  }
  const group = node("select"),
    cut = node("select"),
    section = node("div");
  for (const g of survey.groups)
    group.add(
      new Option(g.regime == null ? "Whole sector" : "Regime · " + g.regime),
    );
  for (const e of survey.groups[0].estimates)
    cut.add(new Option("Score ≥ " + e.threshold));
  group.setAttribute("aria-label", "Population");
  cut.setAttribute("aria-label", "Threshold");
  function update() {
    const g = survey.groups[group.selectedIndex],
      e = g.estimates[cut.selectedIndex],
      any = e.unique.any_alert;
    section.replaceChildren(
      list([
        ["Searches per replica", g.searches],
        ["Complete replicas", survey.replicas.length],
        ["Mean raw alerts", fmt(e.raw.mean, 3)],
        ["Mean distinct events", fmt(e.unique.mean, 3)],
        ["Standard error of mean", fmt(e.unique.standard_error, 3)],
        ["Replicas with alerts", ratio(any)],
        ["95% interval for any alert", any.interval.map(pct).join(" – ")],
      ]),
    );
  }
  cut.onchange = group.onchange = update;
  update();
  panel(
    "Survey alerts",
    node("p", survey.source),
    group,
    cut,
    section,
    node(
      "p",
      "Each replica represents the full survey with no planets. Copies of one event count once within the chosen population. Regime totals can overlap. Zero observed alerts still allow risk.",
    ),
  );
};
openLayer(slices[0]);
