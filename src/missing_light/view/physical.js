"use strict";
const $ = (id) => document.getElementById(id),
  put = (id, v) => ($(id).textContent = v);
const d = JSON.parse($("data").textContent),
  clock = d.clock,
  a = d.assumptions;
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

const accent = "var(--accent)",
  blue = "var(--data)",
  dim = "var(--dim)",
  ink = "var(--ink)";
const range = (r, p = 3) =>
  r
    ? fmt(r[1], p) + " (" + fmt(r[0], p) + " – " + fmt(r[2], p) + ")"
    : "Unavailable";
function pair(id, name, value) {
  const node = append(id, "div", "");
  for (const [tag, label] of [
    ["dt", name],
    ["dd", value],
  ]) {
    const cell = document.createElement(tag);
    cell.textContent = label;
    node.append(cell);
  }
}
function options(id, names, index = 0) {
  const sel = $(id);
  sel.replaceChildren();
  sel.disabled = names.length < 2;
  if (!names.length) names = ["Unavailable"];
  names.forEach((label, i) => sel.add(new Option(label, i)));
  sel.selectedIndex = Math.max(0, Math.min(names.length - 1, index));
}
let host, fit, path, visit, info, cross, scaleX;
const chart = $("chart"),
  cursor = $("cursor");
const visits = d.events.filter((e) => e.rows),
  byIndex = new Map(d.rows.map((r) => [r.index, r]));
put("target", d.target + " · " + a.band);
put(
  "clock",
  fmt(clock.period_days, 7) +
    " d · " +
    clock.origin +
    " clock · " +
    visits.length +
    " of " +
    d.events.length +
    " cycles usable",
);
for (const e of d.events)
  append(
    "coverage",
    "p",
    "Cycle " +
      e.cycle +
      " · " +
      e.status +
      " · " +
      (e.mid_jd || e.predicted_jd) +
      " JD TDB" +
      (e.rows
        ? " · " +
          fmt(e.offset_min) +
          " min offset · " +
          fmt(e.noise_scale) +
          "× noise"
        : ""),
  );
if (!d.events.length) put("coverage", "No predicted transits in this window.");
for (const [id, button] of [
  ["method", "guide"],
  ["speed", "openSpeed"],
  ["orbit", "openOrbit"],
  ["depth", "openDepth"],
]) {
  $(button).onclick = () => $(id).showModal();
  $(id).querySelector("button").onclick = () => $(id).close();
}
$("theme").onchange = () =>
  (document.documentElement.dataset.theme = $("theme").value);
function provenance() {
  put("source", "");
  append("source", "h3", host.name + " · " + a.state + " flux");
  append(
    "source",
    "p",
    "Fixed host fraction " +
      fmt(host.fraction, 5) +
      " · " +
      clock.epoch +
      " JD TDB · " +
      fmt(clock.hours, 5) +
      " h trial",
  );
  if (host.star) {
    const s = host.star;
    append(
      "source",
      "p",
      "TIC " + s.tic + " · " + s.solution + " · " + s.reference,
    );
    for (const name of ["mass", "radius", "luminosity", "density"]) {
      const r = s.estimates[name];
      if (r)
        append(
          "source",
          "p",
          cap(name) + " in solar units · " + range([r.low, r.value, r.high], 5),
        );
    }
    append("source", "code", s.sha256);
  }
  if (host.limb)
    append(
      "source",
      "p",
      host.limb.reference +
        " · q₁ " +
        host.limb.q1.join(" ± ") +
        " · q₂ " +
        host.limb.q2.join(" ± "),
    );
  append("source", "p", "Input fingerprints · SHA-256 · " + d.version);
  append("source", "code", d.specification);
  if (a.sha256) append("source", "code", a.sha256);
  for (const s of d.sectors) {
    append(
      "source",
      "p",
      s.name + " · " + s.column + " · " + fmt(s.exposure_s, 3) + " s",
    );
    append("source", "code", s.source);
  }
}
function compare() {
  const items = a.hosts.flatMap((h) =>
    h.fits.map((f) => [
      h.name + " · " + f.prior,
      f.intervals.k,
      f.orbit.radius_earth,
    ]),
  );
  const lo = Math.min(...items.map((x) => x[1][0])),
    hi = Math.max(...items.map((x) => x[1][2]));
  const x = (v) => 14 + (352 * (v - lo)) / (hi - lo || 1);
  for (const [label, k, r] of items) {
    const row = append("ranges", "div", "");
    row.className = "estimate";
    const name = document.createElement("p");
    name.textContent = label;
    row.append(name);
    const svg = mark(row, "svg", {
      viewBox: "0 0 380 30",
      "aria-hidden": "true",
    });
    line(svg, "M14 15H366");
    line(svg, "M" + x(k[0]) + " 15H" + x(k[2]), blue, 3);
    mark(svg, "circle", {
      cx: x(k[1]),
      cy: 15,
      r: 5,
      fill: accent,
      stroke: "var(--base)",
    });
    const name2 = document.createElement("p");
    name2.textContent =
      "k " +
      range(k, 5) +
      (r ? " · " + range(r, 2) + " R⊕" : " · No absolute scale");
    row.append(name2);
  }
}
function orbit() {
  const o = fit.orbit;
  put("sizes", "");
  put("energy", "");
  for (const [label, values, prec] of [
    ["Radius ratio", fit.intervals.k, 5],
    ["Companion · R⊕", o.radius_earth, 2],
    ["Scaled axis · R★", fit.intervals.axis, 2],
    ["Circular inclination · °", o.inclination_deg, 2],
    ["Kepler axis · au", o.axis_au, 6],
    ["Circular density · kg/m³", o.circular_kg_m3, 1],
    ["Stellar density · kg/m³", o.stellar_kg_m3, 1],
    ["Geometric probability", o.geometric_probability, 5],
    ["Irradiation · S⊕", o.flux_earth, 2],
  ])
    pair("sizes", label, range(values, prec));
  if (o.density_source)
    append(
      "energy",
      "p",
      "Stellar comparison from " +
        o.density_source +
        ". Geometry assumes isotropic orientations.",
    );
  if (o.orientation_weights)
    append(
      "energy",
      "p",
      "For transiting injections only, weight once by " +
        fmt(o.orientation_weights.transiting, 5) +
        ". Isotropic trials keep unit weight. Instrument sensitivity is separate.",
    );
  if (o.equilibrium) {
    append("energy", "h3", "Equilibrium · full heat redistribution");
    for (const row of o.equilibrium)
      append(
        "energy",
        "p",
        "Bond albedo " + fmt(row.albedo) + " · " + range(row.kelvin, 1) + " K",
      );
    append(
      "energy",
      "p",
      "Ideal energy balance. Surface temperature remains unknown.",
    );
  } else
    append(
      "energy",
      "p",
      "Absolute scales and energy require suitable stellar estimates with uncertainties and a detached orbit.",
    );
  if (o.warnings.length)
    append(
      "energy",
      "p",
      o.warnings.join(" · ") +
        ". Check host, dilution and orbital assumptions.",
    );
}
function speed() {
  put("region", "");
  const o = fit.orbit,
    s = o.eccentric;
  append("region", "p", "Speed ratio · " + range(o.speed));
  if (!s || !s.compatible) {
    append(
      "region",
      "p",
      s
        ? "No compatible cells on the tested grid. Check stellar assumptions."
        : "Requires stellar density or mass and radius with uncertainties, short transits and sufficiently detached, nearly edge-on orbits.",
    );
    return;
  }
  append(
    "region",
    "p",
    "Shaded angles match the central 95% speed range. Empty cells include untested geometries.",
  );
  const svg = mark($("region"), "svg", {
    viewBox: "0 0 332 200",
    role: "img",
    "aria-label": "Compatible eccentricity by periastron angle",
  });
  for (const e of [0, 0.3, 0.6, 0.9]) {
    line(svg, "M38 " + (155 - e * 160) + "h288");
    mark(
      svg,
      "text",
      { x: 31, y: 159 - e * 160, "text-anchor": "end", "font-size": 12 },
      fmt(e, 1),
    );
  }
  for (const row of s.rows)
    for (const w of row.omega_deg)
      mark(svg, "rect", {
        x: 38 + 0.8 * w,
        y: 153 - 160 * row.e,
        width: 4,
        height: 4,
        fill: blue,
      });
  for (const w of [0, 90, 180, 270])
    mark(svg, "text", { x: 38 + w * 0.8, y: 175, "font-size": 12 }, w + "°");
  mark(
    svg,
    "text",
    { x: 175, y: 195, "text-anchor": "middle", "font-size": 12 },
    "Planet periastron angle",
  );
  append(
    "region",
    "p",
    "Eccentricity tested up to " +
      fmt(s.rows.at(-1).e, 3) +
      ". Compatibility-weighted mean with a flat prior " +
      fmt(s.flat_mean, 3) +
      " · low-e prior " +
      fmt(s.low_mean, 3) +
      ". The speed alone leaves multiple directions possible.",
  );
  const lab = append("region", "label", "Inspect eccentricity ");
  const sel = document.createElement("select");
  lab.append(sel);
  for (const row of s.rows) sel.add(new Option(fmt(row.e, 3)));
  const caption = append("region", "p", "");
  sel.onchange = () => {
    const row = s.rows[sel.selectedIndex];
    caption.textContent =
      "Compatible angles · " +
      (row.omega_deg.length ? row.omega_deg.join("°, ") + "°" : "None");
  };
  sel.selectedIndex = s.rows.findIndex((r) => r.omega_deg.length);
  sel.onchange();
}
function predict() {
  put("result", "");
  const r = fit.prediction;
  if (r) {
    append(
      "result",
      "p",
      "Hold out cycle " +
        r.held_out.cycle +
        " · measured scale " +
        fmt(r.held_out.scale, 3) +
        " ± " +
        fmt(r.held_out.sigma, 3),
    );
    for (const name of ["constant", "variable"]) {
      const v = r[name];
      append(
        "result",
        "p",
        cap(name) +
          " · " +
          fmt(v.mean, 3) +
          " ± " +
          fmt(v.sigma, 3) +
          " · " +
          fmt(v.z) +
          " σ · log score " +
          fmt(v.log_score),
      );
    }
    append(
      "result",
      "p",
      "Higher log scores favour better predictions. The shared training shape excludes this visit. Timing and trend use each visit's own data. A depth change can also reflect activity or contamination.",
    );
  } else
    append(
      "result",
      "p",
      "Prediction needs at least three complete visits and a supported training fit.",
    );
  append("result", "h3", "Selected path · all visits");
  for (const v of path.visits)
    append(
      "result",
      "p",
      "Cycle " +
        v.cycle +
        " · depth scale " +
        fmt(v.scale, 3) +
        " ± " +
        fmt(v.sigma, 3) +
        " · residual RMS " +
        fmt(v.rms_ppm, 1) +
        " ppm · lag " +
        fmt(v.lag),
    );
}

function inspect() {
  const i = Number(cursor.value),
    m = path.model,
    t = visit.hours[i],
    r = byIndex.get(info.rows[0] + i);
  const phase = (2 * Math.PI * t) / m.period_h,
    x = m.axis * Math.sin(phase),
    y = -m.b * Math.cos(phase);
  const disk = $("disk");
  disk.replaceChildren();
  const gradient = mark(mark(disk, "defs", {}), "radialGradient", {
    id: "limb",
  });
  for (let i = 0; i <= 40; i++) {
    const rad = i / 40,
      l = 1 - Math.sqrt(1 - rad ** 2);
    mark(gradient, "stop", {
      offset: rad,
      "stop-color": accent,
      "stop-opacity": 1 - m.u[0] * l - m.u[1] * l * l,
    });
  }
  const unit = 86;
  mark(disk, "circle", {
    cx: 0,
    cy: 0,
    r: unit,
    fill: "url(#limb)",
    stroke: accent,
    "stroke-width": 0.7,
  });
  line(disk, "M-111 0h222M0 -111v222", dim, 0.6, "2 5");
  let orbit = "";
  for (let j = -144; j <= 144; j += 2) {
    const px = j / unit;
    if (Math.abs(px) > m.axis) continue;
    orbit +=
      (orbit ? "L" : "M") +
      j +
      " " +
      -unit * m.b * Math.sqrt(1 - (px / m.axis) ** 2);
  }
  line(disk, orbit, "var(--base)", 2.5);
  line(disk, orbit, blue, 1.1, "4 3");
  if (Math.abs(x) * unit < 146 && Math.abs(y) * unit < 126) {
    mark(disk, "circle", {
      cx: x * unit,
      cy: y * unit,
      r: m.k * unit,
      fill: "var(--base)",
      stroke: blue,
      "stroke-width": 1.3,
    });
  } else
    mark(
      disk,
      "text",
      { x: 0, y: 125, "text-anchor": "middle", "font-size": 15 },
      x < 0 ? "← Before crossing" : "After crossing →",
    );
  put(
    "position",
    "Separation " +
      fmt(Math.hypot(x, y), 3) +
      " R★ · " +
      (Math.hypot(x, y) < 1 + m.k ? "in transit" : "outside"),
  );
  const observed = visit.residual_ppm[i] - visit.loss_ppm[i];
  put(
    "stamp",
    fmt(t, 3) +
      " h · " +
      fmt(observed, 1) +
      " ppm · residual " +
      fmt(visit.residual_ppm[i], 1) +
      " ppm",
  );
  put(
    "readout",
    r.jd +
      " JD TDB · cadence " +
      r.cadence +
      " · " +
      fmt(visit.exposure_h[i] * 3600, 2) +
      " s",
  );
  cursor.setAttribute("aria-valuetext", $("stamp").textContent);
  cross.setAttribute("transform", "translate(" + scaleX(t) + " 0)");
}
function draw() {
  if (!visit || $("fit").hidden) return;
  const w = chart.clientWidth,
    h = chart.clientHeight;
  if (!w) return;
  chart.setAttribute("viewBox", "0 0 " + w + " " + h);
  chart.replaceChildren();
  const t = visit.hours,
    r = visit.residual_ppm,
    model = visit.loss_ppm.map((x) => -x),
    data = model.map((x, i) => x + r[i]);
  const left = w < 380 ? 62 : 76,
    right = w - 14,
    span = t.at(-1) - t[0];
  scaleX = (x) => left + ((x - t[0]) * (right - left)) / span;
  const txt = (x, y, s, anchor = "end") =>
    mark(chart, "text", { x, y, "text-anchor": anchor }, s);
  function panel(title, top, bottom, y, lineValues) {
    const high = Math.max(0, ...y, ...lineValues),
      low = Math.min(0, ...y, ...lineValues);
    const sy = (v) =>
      bottom - ((bottom - top) * (v - low)) / Math.max(0.00001, high - low);
    txt(1, top - 14, title, "start");
    for (const v of [high, low]) {
      line(chart, "M" + left + " " + sy(v) + "H" + right);
      txt(left - 9, sy(v) + 4, axis(v, 0));
    }
    if (low < 0 && high > 0)
      line(chart, "M" + left + " " + sy(0) + "H" + right, dim, 1, "2 5");
    y.forEach((v, i) =>
      mark(chart, "circle", {
        cx: scaleX(t[i]),
        cy: sy(v),
        r: w < 450 ? 1.65 : 2.25,
        fill: blue,
        opacity: 0.84,
      }),
    );
    line(
      chart,
      lineValues
        .map((v, i) => (i ? "L" : "M") + scaleX(t[i]) + " " + sy(v))
        .join(""),
      accent,
      2,
    );
  }
  panel("Relative flux · ppm", 29, h * 0.55, data, model);
  panel("Residual · ppm", h * 0.55 + 48, h - 32, r, []);
  const step = 10 ** Math.floor(Math.log10(span / 4));
  const ticks = [step, 2 * step, 5 * step, 10 * step].find(
    (v) => span / v <= 5,
  );
  for (
    let j = Math.ceil(t[0] / ticks);
    j <= Math.floor(t.at(-1) / ticks);
    j++
  ) {
    const x = scaleX(j * ticks);
    if (x < w - 24) txt(x, h - 6, fmt(j * ticks, 4) + "h", "middle");
  }
  cross = mark(chart, "g", {});
  line(cross, "M0 22V" + (h - 25), ink, 1.2, "3 3");
  inspect();
}
chart.onclick = (event) => {
  const x = event.clientX - chart.getBoundingClientRect().left;
  cursor.value = visit.hours.reduce(
    (a, t, i) =>
      Math.abs(scaleX(t) - x) < Math.abs(scaleX(visit.hours[a]) - x) ? i : a,
    0,
  );
  inspect();
};
function chooseVisit() {
  const i = $("cycle").selectedIndex;
  if (info !== visits[i]) {
    info = visits[i];
    const hours = path.visits[i].hours;
    cursor.max = hours.length - 1;
    cursor.value = hours.reduce(
      (a, t, j) => (Math.abs(t) < Math.abs(hours[a]) ? j : a),
      0,
    );
  }
  visit = path.visits[i];
  draw();
}
function choosePath() {
  path = fit.paths[$("path").selectedIndex];
  const m = path.model;
  put("parameters", "");
  put("chord", path.label + " crossing");
  for (const [name, value] of [
    ["Radius ratio", fmt(m.k, 5)],
    ["Impact · R★", fmt(m.b, 4)],
    ["Axis · R★", fmt(m.axis, 3)],
    ["Duration · h", fmt(m.hours, 3)],
    ["u₁, u₂", m.u.map((v) => fmt(v, 3)).join(", ")],
  ])
    pair("parameters", name, value);
  const notes = [...fit.warnings, ...fit.orbit.warnings];
  if (host.prior_sensitive) notes.push("Radius sensitive to limb prior");
  if (path.delta_chi2 > 9) notes.unshift("Selected path fits poorly");
  put(
    "notice",
    notes.join(" · ") || "Conditional on the chosen clock and flux fraction.",
  );
  chooseVisit();
  predict();
}
function chooseLaw() {
  fit = host.fits[$("law").selectedIndex];
  $("fit").hidden = !fit;
  if (!fit) {
    put("basis", "No supported fit");
    put("measure", "Withheld");
    put("signal", "");
    put(
      "notice",
      visits.length
        ? "Signal weak or incompatible with these assumptions."
        : "No complete transit with a baseline on both sides.",
    );
    options("path", []);
    return;
  }
  const r = fit.intervals.k;
  put("basis", "Radius ratio · all paths");
  put("measure", fmt(r[1], 5));
  put("signal", fmt(r[0], 5) + " – " + fmt(r[2], 5) + " · central 68%");
  options(
    "path",
    fit.paths.map((p) => p.label + " · " + fmt(p.delta_chi2, 2)),
  );
  choosePath();
  orbit();
  speed();
}
function chooseHost() {
  host = a.hosts[$("host").selectedIndex];
  provenance();
  options(
    "law",
    host.fits.map((f) => cap(f.prior)),
    $("law").selectedIndex,
  );
  chooseLaw();
}
options(
  "host",
  a.hosts.map((h) => h.name),
  a.hosts.findIndex((h) => h.fits.length),
);
options(
  "cycle",
  visits.map((e) => "Cycle " + e.cycle),
);
$("host").onchange = chooseHost;
$("law").onchange = chooseLaw;
$("cycle").onchange = () => {
  if (fit) chooseVisit();
};
$("path").onchange = choosePath;
cursor.oninput = inspect;
new ResizeObserver(draw).observe(chart);
compare();
chooseHost();
