"use strict";
const el = (id) => document.getElementById(id),
  put = (id, v) => (el(id).textContent = v);
const d = JSON.parse(el("data").textContent),
  { info, scene, photometry: p, audit, joint, centroid } = d,
  { nx, ny, identity } = info,
  stars = scene.stars,
  root = document.documentElement;
const f = (v, n = 2) => (Number.isFinite(v) ? v.toFixed(n) : "—"),
  pct = (v) => (Number.isFinite(v) ? f(v * 100, 3) + "%" : "—"),
  pair = (v, k = 1, n = 3) => (v ? v.map((a) => f(a * k, n)).join(", ") : "—"),
  range = (r, k = 1) =>
    r ? f(r[1] * k) + " (" + f(r[0] * k) + " – " + f(r[2] * k) + ")" : "—";
function facts(id, items) {
  el(id).replaceChildren(
    ...items
      .filter((a) => a[1] != null)
      .map(([term, v]) => {
        const box = document.createElement("div"),
          t = document.createElement("dt"),
          a = document.createElement("dd");
        t.textContent = term;
        a.textContent = v;
        box.append(t, a);
        return box;
      }),
  );
}
function choices(id, items, index = 0) {
  const select = el(id);
  select.replaceChildren(...items.map((s, i) => new Option(s, i)));
  select.disabled = items.length < 2;
  select.selectedIndex = index;
}
const aperture = p.apertures[0];
put(
  "context",
  (info.simulated ? "Simulation" : "TESS") +
    " · Sector " +
    identity.SECTOR +
    " · TIC " +
    identity.TICID,
);
put(
  "clock",
  info.mid_jd +
    " BJD TDB · " +
    f(info.hours, 3) +
    " h duration · " +
    f(d.clock.period_days, 6) +
    " d period",
);
put(
  "measure",
  aperture ? pct(aperture.depth) + " ± " + pct(aperture.error) : "Unavailable",
);
put("support", p.event + " event · " + p.controls + " control exposures");
put("verdict", d.verdict);
const event = d.layers[0],
  names = ["Missing light", "Fundamental", "First harmonic"];
put(
  "event",
  (event?.near.length
    ? "Within fit radius · " + event.near.join(", ") + ". "
    : "") + "Uncatalogued host remains possible.",
);
choices(
  "host",
  stars.map((a) => a.id),
);
choices(
  "layer",
  event
    ? d.layers.map(
        (a, i) =>
          names[i] + (i ? " · " + f(d.variability_hours / i, 3) + " h" : ""),
      )
    : ["No fit"],
);
choices(
  "x",
  Array.from({ length: nx }, (_, i) => i),
  Math.floor(nx / 2),
);
choices(
  "y",
  Array.from({ length: ny }, (_, i) => i),
  Math.floor(ny / 2),
);
for (const id of ["probe", "frame", "ramp", "mode"]) el(id).hidden = !event;
if (!event) el("mode").parentElement.hidden = true;
facts("provenance", [
  ["Field", scene.inputs.source + " · " + scene.inputs.captured],
  ["Gaussian σ", scene.inputs.sigma + " px"],
  ["Alignment error", scene.inputs.alignment + " px"],
  [
    "Clock error",
    d.clock.epoch_error_min +
      " min · " +
      d.clock.period_error_s +
      " s per cycle",
  ],
  ["Control model", audit?.terms.join(", ")],
  ["Outside pointing range", audit ? String(audit.extrapolation) : null],
  ["Variability", audit?.frequency],
  ["Possible track samples", p.tracks.length],
  ["Draw seed", scene.seed],
  ["Input SHA-256", d.study],
  ["Stamp SHA-256", info.sha256],
]);
const layer = () => d.layers[+el("layer").value],
  active = () => +el("host").value;
const colour = (name) =>
  getComputedStyle(root)
    .getPropertyValue("--" + name)
    .trim();
function surface(id, w, h) {
  const node = el(id),
    r = Math.max(2, window.devicePixelRatio);
  node.width = Math.round(w * r);
  node.height = Math.round(h * r);
  const g = node.getContext("2d");
  g.scale(r, r);
  g.font = "12px monospace";
  g.textBaseline = "middle";
  return g;
}
function paint() {
  if (!event) return;
  const m = layer(),
    kind = el("mode").value,
    z = kind === "reference" ? d.reference : m[kind],
    signed =
      (!m.harmonic && ["image", "residual"].includes(kind)) ||
      (kind === "reference" && z.some((x) => x < 0));
  const max = Math.max(1e-12, ...z.map(Math.abs)),
    mono = el("theme").value === "mono";
  function fill(v) {
    const t = Math.sqrt(Math.abs(v) / max);
    if (mono) {
      const a = signed ? 127 + Math.sign(v) * 123 * t : 245 - 235 * t;
      return "rgb(" + [a, a, a] + ")";
    }
    const start = [22, 33, 47],
      end = v < 0 ? [101, 200, 255] : [255, 181, 106];
    return "rgb(" + start.map((s, i) => Math.round(s + t * (end[i] - s))) + ")";
  }
  const size = Math.max(160, el("frame").clientWidth),
    u = (size - 44) / nx,
    h = u * ny + 42,
    g = surface("map", size, h);
  const x = (i) => 28 + (i + 0.5) * u,
    y = (j) => 12 + (ny - 0.5 - j) * u;
  g.fillStyle = colour("dim");
  g.textAlign = "center";
  for (let i = 0; i < nx; i += Math.ceil(25 / u)) g.fillText(i, x(i), h - 13);
  for (let i = 0; i < ny; i += Math.ceil(18 / u)) g.fillText(i, 12, y(i));
  g.beginPath();
  g.rect(28, 12, nx * u, ny * u);
  g.clip();
  z.forEach((v, i) => {
    const a = x(i % nx) - u / 2,
      b = y(Math.floor(i / nx)) - u / 2;
    g.fillStyle = v == null ? colour("shade") : fill(v);
    g.fillRect(a, b, u + 0.5, u + 0.5);
    if (v == null) {
      g.strokeStyle = colour("dim");
      g.beginPath();
      g.moveTo(a, b);
      g.lineTo(a + u, b + u);
      g.stroke();
    }
  });
  function trace(draw, dash = []) {
    g.beginPath();
    draw();
    g.setLineDash(dash);
    g.strokeStyle = "#080e18";
    g.lineWidth = 3.6;
    g.stroke();
    g.strokeStyle = "white";
    g.lineWidth = 1.45;
    g.stroke();
    g.setLineDash([]);
  }
  const [dx, dy] = m.harmonic && kind !== "reference" ? [0, 0] : audit.shift;
  stars.forEach((s, j) => {
    const a = x(s.x + dx),
      b = y(s.y + dy);
    if (active() !== j) trace(() => g.arc(a, b, 5, 0, 2 * Math.PI));
  });
  const a = stars[active()],
    side = Math.min(22, u * 0.72);
  trace(() =>
    g.rect(x(a.x + dx) - side / 2, y(a.y + dy) - side / 2, side, side),
  );
  if (m.sky_deg) {
    const [col, row] = m.position,
      X = x(col + dx),
      Y = y(row + dy);
    trace(() => {
      g.moveTo(X - 7, Y);
      g.lineTo(X + 7, Y);
      g.moveTo(X, Y - 7);
      g.lineTo(X, Y + 7);
    });
    trace(() => g.arc(X, Y, m.radius * u, 0, 2 * Math.PI), [3, 2]);
  }
  const i = +el("x").value,
    j = +el("y").value,
    v = z[j * nx + i];
  trace(() => g.rect(x(i) - u / 2 + 1, y(j) - u / 2 + 1, u - 2, u - 2), [2, 4]);
  put("value", v == null ? "Missing" : f(v, 3) + " e⁻/s");
  const ramp = surface("ramp", 200, 8);
  for (let k = 0; k < 200; k++) {
    ramp.fillStyle = fill(max * (signed ? (2 * k) / 199 - 1 : k / 199));
    ramp.fillRect(k, 0, 1, 8);
  }
  put("low", signed ? f(-max) : "0");
  put("high", f(max));
  put(
    "unitsNote",
    "e⁻/s · square-root scale · " +
      (signed ? "negative to positive" : "amplitude from zero"),
  );
}
function plot(id, t, values, errors, fold) {
  const node = el(id);
  node.hidden = !values?.length;
  if (node.hidden) return;
  const w = node.clientWidth,
    h = node.clientHeight,
    g = surface(id, w, h);
  const span = fold
    ? info.hours * 2.5
    : Math.max(info.hours, ...t.map(Math.abs));
  const top = Math.max(...values.map((v, i) => v + errors[i])),
    bottom = Math.min(...values.map((v, i) => v - errors[i]));
  const x = (v) => 53 + ((v / span + 1) * (w - 70)) / 2,
    y = (v) => 12 + ((top - v) / Math.max(1e-12, top - bottom)) * (h - 47);
  g.fillStyle = colour("shade");
  g.fillRect(
    x(-info.hours / 2),
    5,
    x(info.hours / 2) - x(-info.hours / 2),
    h - 32,
  );
  g.fillStyle = colour("dim");
  g.textAlign = "right";
  for (const v of [top, bottom]) g.fillText(f(v, fold ? 3 : 1), 49, y(v), 48);
  g.textAlign = "center";
  for (const v of [-span, 0, span])
    g.fillText(v === 0 ? "0 h" : f(v, 1), x(v), h - 10);
  g.strokeStyle = colour("border");
  g.fillStyle = colour("data");
  t.forEach((v, i) => {
    const Y = values[i],
      e = errors[i];
    g.beginPath();
    g.moveTo(x(v), y(Y + e));
    g.lineTo(x(v), y(Y - e));
    g.stroke();
    g.beginPath();
    g.arc(x(v), y(Y), 1.75, 0, 2 * Math.PI);
    g.fill();
  });
}
function surveys() {
  return d.ground.filter((c) => c.id === stars[active()].id);
}
function ground() {
  const c = surveys()[+el("band").value],
    b = c?.best;
  el("survey").hidden = !c;
  put("check", c?.status ?? "No resolved series");
  put(
    "coverage",
    c
      ? c.left +
          " before · " +
          c.in_event +
          " in event · " +
          c.right +
          " after · " +
          c.covered_cycles +
          " cycles sampled in event"
      : "No constraint for this star.",
  );
  plot("phase", c?.phase_h, c?.flux, c?.errors, true);
  el("orbit").hidden = !c;
  put("sampling", "");
  if (c) {
    const bins = c.phase_bins,
      w = el("orbit").clientWidth,
      g = surface("orbit", w, 32),
      step = w / bins.length;
    const max = Math.max(...bins);
    bins.forEach((count, i) => {
      g.fillStyle = colour(count ? "data" : "border");
      const height = count ? Math.max(5, (28 * count) / max) : 2;
      g.fillRect(step * i, 30 - height, step - 1, height);
    });
    g.fillStyle = colour("accent");
    g.fillRect(w / 2 - 1, 0, 2, 32);
    put(
      "sampling",
      "Full orbit · " +
        bins.filter(Boolean).length +
        " / " +
        bins.length +
        " phase bins sampled · event at centre",
    );
  }
  put(
    "match",
    !c
      ? ""
      : (b
          ? "Best box · " +
            pct(b.depth) +
            " ± " +
            pct(b.error) +
            " loss · " +
            f(b.width_h, 3) +
            " h wide · " +
            f(b.offset_h * 60, 1) +
            " min offset. "
          : "") +
          (c.expected != null ? "Expected " + pct(c.expected) + ". " : "") +
          c.samples +
          " total · " +
          f(c.resolution) +
          "″ resolution · " +
          c.captured +
          ". A non-detection is inconclusive.",
  );
}
function update() {
  const i = active(),
    s = stars[i],
    m = layer(),
    test = centroid?.tests[i],
    geo = d.geometry[i],
    source = joint?.sources[i];
  put(
    "reading",
    !m
      ? p.status
      : (m.harmonic ? "Periodic variability only" : "Event fit") +
          " · " +
          m.status +
          (m.sky_deg
            ? " · (" + pair(m.position) + ") ± " + f(m.radius, 3) + " px"
            : " · position withheld"),
  );
  put("title", s.id + " · " + (m ? names[m.harmonic].toLowerCase() : "no fit"));
  put(
    "note",
    !m
      ? "No spatial comparison."
      : m.harmonic
        ? (m.near.length ? "Overlaps " + m.near.join(", ") + ". " : "") +
          "Variation alone cannot identify the eclipse source. Event diagnostics remain below."
        : (s.motion_missing ? "Proper motion unknown. " : "") +
          (m.sky_deg
            ? "Overlap is conditional on the response model."
            : "Interpret the diagnostics below with caution."),
  );
  const comp = m?.photocentres[i];
  facts("location", [
    ["Star · column, row", pair([s.x, s.y])],
    ["Free fit · RA, Dec (°)", m?.sky_deg ? pair(m.sky_deg, 1, 6) : "withheld"],
    ["Separation · px", m?.sky_deg ? f(comp.offset, 3) : "—"],
    ["Scaled Δχ² at star", m?.sky_deg ? f(comp.delta_chi2) : "—"],
    ["Fit variance factor", m ? f(m.variance_factor) : null],
  ]);
  facts("centroid", [
    ["Observed", pair(centroid?.observed, 1000, 2)],
    ["Standard errors", pair(centroid?.error, 1000, 2)],
    ["Predicted", pair(test?.expected, 1000, 2)],
    [
      "Comparison",
      centroid?.status === "indistinguishable"
        ? centroid.status
        : test?.expected
          ? test.within
            ? "within envelope"
            : "outside envelope"
          : "unavailable",
    ],
  ]);
  put(
    "assume",
    geo.inputs
      ? "Same aperture depth · impact " +
          f(d.impact) +
          " · " +
          geo.valid +
          " / 2048 feasible draws"
      : "Geometry withheld · same aperture depth",
  );
  facts("consequence", [
    ["Required loss (%)", range(geo.required, 100)],
    ["Radius (Earth radii)", range(geo.radius_earth)],
    ["Density ratio", range(geo.density_ratio)],
  ]);
  put(
    "caveat",
    "Geometry · " +
      geo.state +
      ". Light budget · " +
      (s.budgets[0]?.status ?? "unavailable") +
      ".",
  );
  put("joint", s.id + " · " + (joint?.status ?? "no joint fit"));
  put(
    "quality",
    source
      ? "e⁻/s · event shaded · condition " +
          f(joint.condition) +
          " · median reduced χ² " +
          f(joint.median_chi2)
      : "Individual fluxes withheld.",
  );
  plot("curve", joint?.hours, source?.flux, source?.error, false);
  put(
    "leak",
    source
      ? (source.depth == null
          ? "Depth withheld. "
          : "Apparent depth " + pct(source.depth) + ". ") +
          (stars.length > 1
            ? "Largest neighbour response " +
              pct(source.max_cross_talk) +
              " under registration and width shifts. "
            : "Only one catalogue star. ") +
          (joint.median_chi2 > 9
            ? "Large residuals. Treat extraction as unreliable."
            : "This comparison assumes a complete field.")
      : "",
  );
  paint();
  ground();
}
function selectStar() {
  choices(
    "band",
    surveys().map((c) => c.source + " · " + c.band),
  );
  update();
}
el("guide").onclick = () => el("method").showModal();
el("close").onclick = () => el("method").close();
el("still").onchange = () =>
  root.classList.toggle("still", el("still").checked);
el("theme").onchange = () => {
  root.dataset.theme = el("theme").value;
  update();
};
el("band").onchange = ground;
el("host").onchange = selectStar;
el("layer").onchange = update;
for (const id of ["mode", "x", "y"]) el(id).onchange = paint;
el("map").onclick = (e) => {
  const rect = el("map").getBoundingClientRect(),
    u = (rect.width - 44) / nx;
  const x = Math.floor((e.clientX - rect.left - 28) / u),
    y = ny - 1 - Math.floor((e.clientY - rect.top - 12) / u);
  if (x >= 0 && x < nx && y >= 0 && y < ny) {
    el("x").value = x;
    el("y").value = y;
    paint();
  }
};
el("reset").onclick = () => {
  for (const id of ["host", "layer", "mode"]) el(id).selectedIndex = 0;
  el("x").value = Math.floor(nx / 2);
  el("y").value = Math.floor(ny / 2);
  selectStar();
  el("host").focus();
};
window.addEventListener("resize", update);
selectStar();
