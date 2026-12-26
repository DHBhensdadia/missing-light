"use strict";
const $ = (id) => document.getElementById(id),
  data = JSON.parse($("data").textContent),
  plan = data.plan;
const tabs = ["Orbits", "Passbands", "Velocities", "Imaging", "Physics"],
  positions = new Map(),
  small = matchMedia("(max-width:600px)");
let tab = tabs[0],
  orbit = 0,
  visit = 0,
  companion = 0,
  residual = false;
const fmt = (x, n = 2) => (x == null ? "—" : Number(x).toFixed(n)),
  pm = (v, e, n = 2) => fmt(v, n) + (e == null ? "" : " ± " + fmt(e, n)),
  pct = (v) => fmt(v * 100, 1) + "%";
function el(tag, label = "", cls = "") {
  const e = document.createElement(tag);
  e.textContent = label;
  if (cls) e.className = cls;
  return e;
}
const p = (t, c = "meta") => el("p", t, c),
  h = (t) => el("h3", t);
function list(rows) {
  const out = el("dl", "", "facts");
  for (const [name, value] of rows) {
    const r = el("div");
    r.append(el("dt", name), el("dd", value));
    out.append(r);
  }
  return out;
}
function split(left, right) {
  const wrap = el("div", "", "spread"),
    a = el("section"),
    b = el("section", "", "panel");
  a.append(el("h2", left));
  b.append(el("h2", right));
  wrap.append(a, b);
  $("study").replaceChildren(wrap);
  return [a, b];
}
function flags(root, items) {
  for (const item of items) root.append(p(item, "warn"));
}
function go(view) {
  tab = view;
  render();
  const button = $("tabs").children[tabs.indexOf(view)];
  button.focus({ preventScroll: true });
  $("tabs").scrollIntoView({ block: "nearest" });
}
function links(root, ...names) {
  const box = el("div", "", "links");
  for (const name of names) {
    const btn = el("button", name + " →");
    btn.onclick = () => go(name);
    box.append(btn);
  }
  root.append(box);
}
function choice(root, key, active, name, value, note, onClick) {
  const btn = el("button", "", "rule"),
    head = el("span", "", "read");
  head.append(el("strong", name), el("span", value, "value"));
  btn.append(head, el("span", note, "meta"));
  btn.id = key;
  btn.setAttribute("aria-pressed", active);
  btn.onclick = () => {
    onClick();
    render();
    ($(key) || $("mode")).focus({ preventScroll: true });
  };
  root.append(btn);
}
function mark(parent, kind, attrs, txt = "") {
  const node = document.createElementNS("http://www.w3.org/2000/svg", kind);
  for (const [key, value] of Object.entries(attrs))
    node.setAttribute(key, value);
  node.textContent = txt;
  parent.append(node);
  return node;
}
// Continuous prediction and observations have separate marks. Segments never bridge gaps.
function plot(
  root,
  {
    key,
    note,
    points,
    lines,
    domain,
    read,
    initial = 0,
    flip = false,
    gaps = false,
    onPick = null,
  },
) {
  const box = el("div", "", "plot"),
    W = small.matches ? 356 : 684,
    H = small.matches ? 255 : 292,
    L = 64,
    R = W - 12,
    T = 12,
    B = H - 39;
  const svg = mark(box, "svg", {
    viewBox: "0 0 " + W + " " + H,
    role: "img",
    "aria-label": note + " Select a measurement for exact values.",
  });
  const ys = points
    .flatMap((d) =>
      d.y == null ? [] : [d.y - (d.err || 0), d.y + (d.err || 0)],
    )
    .concat(
      lines.flatMap((s) => s.map((a) => a[1])),
      0,
    );
  const high = Math.max(...ys),
    low = Math.min(...ys),
    pad = Math.max(0.01, (high - low) * 0.08);
  const X = (x) => L + ((R - L) * (x - domain[0])) / (domain[1] - domain[0]);
  const Y = (y) =>
    T +
    ((B - T) * (flip ? y - low + pad : high - y + pad)) /
      (high - low + 2 * pad);
  const rule = (x1, y1, x2, y2, color = "line", dash = "") =>
    mark(svg, "line", {
      x1,
      y1,
      x2,
      y2,
      stroke: "var(--" + color + ")",
      "stroke-dasharray": dash,
    });
  const label = (x, y, t, anchor = "end") =>
    mark(svg, "text", { x, y, "text-anchor": anchor }, t);
  if (gaps)
    for (const s of lines)
      mark(svg, "rect", {
        x: X(s[0][0]),
        y: T,
        width: X(s.at(-1)[0]) - X(s[0][0]),
        height: B - T,
        fill: "var(--data)",
        opacity: 0.095,
      });
  for (let i = 0; i <= 4; i++) {
    const v = low + ((high - low) * i) / 4;
    if (i === 0 || high > low) {
      rule(L, Y(v), R, Y(v));
      label(
        L - 8,
        Y(v) + 4,
        Math.abs(v) > 99999
          ? v.toExponential(1)
          : fmt(v, high - low < 1 ? 2 : high - low < 20 ? 1 : 0),
      );
    }
    const t = domain[0] + ((domain[1] - domain[0]) * i) / 4;
    label(
      X(t),
      B + 23,
      fmt(t, domain[1] - domain[0] > 10 ? 0 : 2),
      i === 0 ? "start" : i === 4 ? "end" : "middle",
    );
  }
  if (!flip) rule(L, Y(0), R, Y(0), "border", "3 4");
  for (const s of lines)
    mark(svg, "polyline", {
      points: s.map(([x, y]) => X(x) + "," + Y(y)).join(" "),
      stroke: "var(--accent)",
      "stroke-width": 2,
      fill: "none",
    });
  for (const d of points) {
    if (d.y == null) continue;
    const x = X(d.x),
      y = Y(d.y);
    if (d.err) rule(x, Y(d.y + d.err), x, Y(d.y - d.err), "border");
    mark(svg, "circle", {
      cx: x,
      cy: y,
      r: points.length < 60 ? 3.5 : 2.2,
      fill: "var(--data)",
    });
  }
  const hair = rule(0, T, 0, B, "accent", "4 3"),
    dot = mark(svg, "circle", {
      r: 6.5,
      fill: "none",
      stroke: "var(--ink)",
      "stroke-width": 1.7,
    });
  const slider = el("input"),
    out = el("output", "", "value");
  slider.id = "sample";
  slider.type = "range";
  slider.min = 0;
  slider.max = points.length - 1;
  slider.value = positions.get(key) ?? initial;
  slider.setAttribute("aria-label", gaps ? "Companion trial" : "Measurement");
  out.htmlFor.add("sample");
  const show = () => {
    const i = Number(slider.value),
      d = points[i];
    positions.set(key, i);
    hair.setAttribute("transform", "translate(" + X(d.x) + " 0)");
    dot.setAttribute("cx", X(d.x));
    dot.setAttribute("cy", Y(d.y ?? 0));
    dot.setAttribute("visibility", d.y == null ? "hidden" : "visible");
    out.textContent = read(d, i);
    slider.setAttribute("aria-valuetext", out.textContent);
    if (onPick) onPick(i);
  };
  slider.oninput = show;
  svg.onclick = (e) => {
    const r = svg.getBoundingClientRect(),
      cx = ((e.clientX - r.left) * W) / r.width,
      cy = ((e.clientY - r.top) * H) / r.height;
    const dist = (d) => Math.hypot(cx - X(d.x), d.y == null ? 0 : cy - Y(d.y));
    slider.value = points.reduce(
      (j, d, i) => (dist(d) < dist(points[j]) ? i : j),
      0,
    );
    show();
  };
  show();
  box.append(slider, out);
  root.append(p(note, "graphNote"), box);
}
function velocityPlot(root, v) {
  if (!v.samples.length) {
    root.append(p("No single-line velocities for this orbit.", "call"));
    return;
  }
  plot(root, {
    key: "vel",
    note: "Velocity in m/s by orbital phase · points with errors after removing instrument and activity terms. Line shows the fitted stellar motion.",
    points: v.samples.map((r) => ({
      x: r.phase,
      y: r.corrected_ms,
      err: r.error_ms,
    })),
    lines: [v.curve.map((y, i) => [i / (v.curve.length - 1), y])],
    domain: [0, 1],
    read: (d, i) => {
      const r = v.samples[i];
      return (
        r.instrument +
        " · " +
        r.id +
        " · " +
        r.bjd_tdb +
        " BJD TDB · phase " +
        fmt(d.x, 4) +
        " · " +
        pm(d.y, d.err) +
        " m/s · residual " +
        fmt(r.residual_ms) +
        " m/s"
      );
    },
  });
}
function curve(root, f) {
  const v = f.visits[visit],
    t = data.tables[visit],
    xs = t.times.map((x) => x - v.shift_min),
    y = residual ? v.residual_ppm : v.observed_ppm;
  const segments = [];
  let run = [];
  if (!residual)
    for (const [i, x] of xs.entries()) {
      if (i && x - xs[i - 1] > (3 * plan.visits[visit].exposure_s) / 60) {
        if (run.length) segments.push(run);
        run = [];
      }
      run.push([x, v.model_ppm[i]]);
    }
  if (run.length) segments.push(run);
  plot(root, {
    key: "v" + visit,
    note:
      (residual ? "Residual" : "Flux") +
      " in ppm by minutes from conjunction · " +
      (residual
        ? "observed minus fitted"
        : "detrended points and exposure-averaged model"),
    points: xs.map((x, i) => ({ x, y: y[i] })),
    lines: segments,
    domain: [xs[0], xs.at(-1)],
    initial: xs.reduce((j, t, i) => (Math.abs(t) < Math.abs(xs[j]) ? i : j), 0),
    read: (d, i) =>
      "Cadence " +
      t.cadences[i] +
      " · " +
      fmt(d.x, 3) +
      " min · observed " +
      fmt(v.observed_ppm[i], 1) +
      " ppm · model " +
      fmt(v.model_ppm[i], 1) +
      " ppm · residual " +
      fmt(v.residual_ppm[i], 1) +
      " ppm",
  });
}
const orbitName = (r) =>
  r.cycles +
  " cycles · e " +
  fmt(r.e, 3) +
  (r.e ? " · ω " + fmt(r.omega_deg, 1) + "°" : "");
function orbits(f) {
  const [a, b] = split(
    f.velocity.samples.length
      ? "Stellar motion"
      : "Transit at " + f.visits[visit].mission,
    "Across the gap",
  );
  a.append(p(orbitName(f) + " · " + fmt(f.period_days, 8) + " days", "mini"));
  if (f.velocity.samples.length) velocityPlot(a, f.velocity);
  else curve(a, f);
  a.append(
    h("Selected solution"),
    list([
      ["Conjunction · BJD TDB", f.epoch],
      ["Period · days", pm(f.period_days, f.period_error_days, 8)],
      ["Photometry χ²", fmt(f.chi2 - (f.velocity.chi2 || 0))],
      ["Velocity χ²", fmt(f.velocity.chi2)],
      ["Total χ² / dof", fmt(f.chi2) + " / " + f.dof],
    ]),
  );
  links(a, "Passbands", "Velocities", "Physics");
  const close = data.fits.filter((x) => x.delta <= 9).length;
  b.append(
    p(
      !data.fits[0].converged
        ? "The leading fit did not converge. Inspect the measurements before interpreting its parameters."
        : close === 1
          ? "One leading solution in this search."
          : close +
            " solutions within Δχ² 9. The cycle count or orbit may be ambiguous.",
      "call",
    ),
    p(
      data.fits.length > 1
        ? "Select an orbit to rephase the same measurements. Smaller Δχ² indicates a closer fit."
        : "One orbit tested on the supplied windows.",
    ),
  );
  data.fits.forEach((r, i) =>
    choice(
      b,
      "orbit" + i,
      i === orbit,
      orbitName(r),
      "Δχ² " + fmt(r.delta, 3),
      fmt(r.period_days, 8) +
        " d · " +
        (r.converged ? "local fit" : "fit unsettled"),
      () => (orbit = i),
    ),
  );
  for (const s of data.skipped) b.append(p(s.cycles + " cycles · " + s.reason));
  const checks = orbit ? f.flags : data.flags;
  if (checks.length) {
    b.append(h("Checks for this orbit"));
    flags(b, checks);
  }
  b.append(h("Time baseline"));
  for (const v of f.visits)
    b.append(
      p(
        v.mission +
          " · " +
          v.band +
          " · cycle " +
          v.cycle +
          " · " +
          fmt(v.shift_min) +
          " min correction",
      ),
    );
}

function bands(f) {
  const v = f.visits[visit],
    s = plan.visits[visit],
    t = data.tables[visit];
  const [a, b] = split(v.mission + " · " + v.band, "Shared geometry");
  const toggle = el("button", residual ? "Show transit" : "Show residuals");
  toggle.id = "residual";
  toggle.onclick = () => {
    residual = !residual;
    render();
    $("residual").focus({ preventScroll: true });
  };
  a.append(p(v.id + " · " + s.bjd_tdb + " BJD TDB", "mini"));
  curve(a, f);
  a.append(
    toggle,
    h("Coverage"),
    list([
      ["Before / core / after", v.counts.join(" / ")],
      ["Retained / excluded", t.times.length + " / " + t.excluded],
      ["Exposure", s.exposure_s + " s"],
      ["Limb q₁, q₂", s.limb_q.join(", ")],
      ["Host light supplied", pm(s.share, s.share_sigma, 3)],
      ["Host light fitted", pct(v.share)],
      ["Model depth", fmt(v.depth_ppm, 1) + " ppm"],
    ]),
  );
  flags(a, v.flags);
  b.append(
    p(
      "Each depth scale compares the measured loss with the shared orbit in that band. A scale of one matches the prediction at the supplied light fraction.",
    ),
  );
  for (const [i, r] of f.visits.entries())
    choice(
      b,
      "visit" + i,
      i === visit,
      r.mission + " · " + r.band,
      pm(r.scale, r.scale_error, 3),
      r.id + " · cycle " + r.cycle,
      () => (visit = i),
    );
  b.append(h("Passband comparison"));
  flags(b, f.colours.flags);
  if (!f.colours.pairs.length)
    b.append(p("Need two measured filters to check colour."));
  for (const c of f.colours.pairs)
    b.append(
      p(
        c.first +
          " − " +
          c.second +
          " · " +
          pm(c.difference, c.error, 3) +
          " · " +
          fmt(c.z, 1) +
          " σ",
        "value",
      ),
    );
  b.append(
    p(
      "These contrasts hold geometry fixed. Activity, limb profiles or contamination can change them. Agreement alone cannot identify the host.",
      "call",
    ),
  );
  links(b, "Imaging", "Physics");
}
function velocities(f) {
  const v = f.velocity,
    [a, b] = split("Doppler measurements", "Spectroscopic checks");
  a.append(p(orbitName(f), "mini"));
  velocityPlot(a, v);
  if (v.samples.length) {
    a.append(
      list([
        ["Fitted K", pm(v.amplitude_ms, v.error_ms) + " m/s"],
        ["Signed estimate", fmt(v.signed_ms) + " m/s"],
        ["Without activity correction", fmt(v.without_activity_ms) + " m/s"],
        ["Orbital information retained", pct(v.leverage)],
        ["Largest phase gap", pct(v.gap)],
        ["Improvement in χ²", fmt(v.chi2_gain)],
      ]),
    );
    a.append(h("Velocity terms"));
    for (const r of v.offsets)
      a.append(
        p(
          r.instrument +
            " · " +
            r.term +
            " · " +
            fmt(r.value, 3) +
            (r.term === "offset"
              ? " m/s"
              : " m/s per unit at " + fmt(r.centre, 3)),
        ),
      );
  }
  flags(b, v.flags);
  const star = plan.star;
  if (star) {
    b.append(
      h(star.spectral_type),
      p(star.source),
      list([
        ["Expected log g", pm(data.gravity.predicted, data.gravity.error, 3)],
        ["Spectroscopic log g", star.logg ? pm(...star.logg) : "Unavailable"],
        ["Difference in σ", fmt(data.gravity.z)],
      ]),
    );
    if (Math.abs(data.gravity.z) >= 4)
      b.append(p("Spectroscopic gravity tension", "call"));
  }
  for (const inst of plan.instruments) {
    const e = v.extremes.find((x) => x.instrument === inst.name);
    b.append(
      h(inst.name),
      p(inst.source),
      list([
        ["Single lines", e?.count || 0],
        [
          "Double lines",
          inst.observations.filter((x) => x.lines === "double").length,
        ],
        [
          "Uncertain",
          inst.observations.filter((x) => x.lines === "uncertain").length,
        ],
        ["Within-instrument span", e ? fmt(e.span_ms) + " m/s" : "—"],
        ["Span in σ", fmt(e?.significance)],
        ["Jitter", inst.jitter_ms + " m/s"],
        ["Activity proxy", inst.proxy ?? "None"],
      ]),
    );
  }
  b.append(
    p(
      "Only single-line measurements enter the orbit fit. Sparse sampling can miss large velocity excursions. Stellar activity can resemble orbital motion.",
      "call",
    ),
  );
  links(b, "Physics");
}
function imageStudy() {
  const m = data.imaging,
    s = plan.imaging;
  const [a, b] = split("Contrast limits", "Trial companion");
  if (!m) {
    a.append(p("No high-resolution imaging limits supplied."));
    b.append(p("Unseen neighbours remain untested."));
    links(b, "Passbands");
    return;
  }
  const rows = m.trials;
  function pick(i) {
    companion = i;
    $("select").selectedIndex = i;
    const v = rows[i];
    b.replaceChildren(
      el("h2", v.name),
      p(v.status, "reading"),
      list([
        ["Separation", fmt(v.arcsec, 3) + " arcsec"],
        ["Companion Δmag", fmt(v.delta_mag)],
        ["Local limit", fmt(v.limit_mag)],
        ["Initial weight", fmt(v.weight, 3)],
        ["Remaining weight", fmt(v.remaining, 3)],
      ]),
      h("Could this source supply the lost light?"),
      p(
        v.can_mimic == null
          ? "Unknown transit-band contrast"
          : v.can_mimic
            ? "Enough light in the two-source model"
            : "Too faint even for a total eclipse",
        "hi",
      ),
      p(
        s.signal_band +
          " · observed " +
          fmt(s.depth_ppm, 1) +
          " ppm · possible maximum " +
          fmt(v.max_depth_ppm, 1) +
          " ppm",
      ),
      p(
        "These trials assume equal aperture throughput. Unknown colours and incomplete detection leave residual possibilities. The weights describe the supplied population.",
        "call",
      ),
    );
    links(b, "Passbands");
  }
  a.append(p(s.source + " · " + s.band, "mini"));
  plot(a, {
    key: "image",
    note: "Δmag by separation in arcseconds · fainter downward. Shading marks measured radii. Missing colours have a cursor only.",
    points: rows.map((v) => ({ x: v.arcsec, y: v.delta_mag })),
    lines: s.segments,
    flip: true,
    gaps: true,
    onPick: pick,
    domain: [
      0,
      Math.max(...rows.map((v) => v.arcsec), s.segments.at(-1).at(-1)[0]) *
        1.04,
    ],
    initial: companion,
    read: (_, i) =>
      rows[i].name +
      " · " +
      fmt(rows[i].arcsec, 3) +
      " arcsec · " +
      rows[i].status,
  });
  a.append(
    h("Population after a non-detection"),
    list([
      ["Completeness above threshold", pct(s.completeness)],
      ["Untested weight", pct(m.uncovered / m.total)],
      ["Remaining weight", pct(m.remaining / m.total)],
      ["Still potentially bright enough", pct(m.possible / m.total)],
    ]),
  );
}
function physics(f) {
  const [a, b] = split("Companion properties", "Orbital geometry");
  const r = data.physical;
  if (orbit !== 0) {
    a.append(
      p("Alternative orbit", "reading"),
      p(
        "Physical estimates are considered only for the leading solution. Compare its evidence before interpreting any mass.",
      ),
    );
    flags(a, f.flags);
    choice(
      a,
      "leading",
      false,
      "Show leading orbit",
      orbitName(data.fits[0]),
      "Return to the first solution",
      () => (orbit = 0),
    );
  } else if (!r) {
    a.append(p("Withheld", "reading"));
    flags(a, data.flags);
  } else {
    a.append(
      p(pm(r.mass_earth, r.errors[0]) + " M⊕", "reading"),
      list([
        ["Radius", pm(r.radius_earth, r.errors[1], 3) + " R⊕"],
        ["Bulk density", pm(r.density_g_cm3, r.errors[2], 3) + " g/cm³"],
        ["Scaled axis difference", pm(r.axis_difference, r.axis_error, 3)],
      ]),
    );
  }
  a.append(
    p(
      "Local error estimates depend on the nominated host, stellar measurements, tested orbits and noise model. No independent confirmation is implied.",
      "call",
    ),
  );
  links(a, "Velocities", "Passbands");
  b.append(
    p(orbitName(f), "mini"),
    list([
      ["Period · days", pm(f.period_days, f.period_error_days, 8)],
      ["Inclination", fmt(f.inclination_deg, 3) + "°"],
      ["Radius ratio", pm(f.radius_ratio, f.errors[2], 5)],
      ["Impact at conjunction", pm(f.impact, f.errors[3], 4)],
      ["Scaled axis", pm(f.scaled_axis, f.errors[4], 3)],
    ]),
  );
  if (plan.star) {
    const s = plan.star;
    b.append(
      h("Adopted host · " + s.spectral_type),
      p(s.source),
      list([
        [
          "Identification",
          s.host_verified ? "Supplied as verified" : "Unverified",
        ],
        ["Solar masses", pm(s.mass_sun, s.mass_sigma, 3)],
        ["Solar radii", pm(s.radius_sun, s.radius_sigma, 3)],
      ]),
    );
  } else b.append(p("No stellar constraints supplied."));
}
function render() {
  const f = data.fits[orbit];
  for (const node of $("tabs").children)
    node.setAttribute("aria-pressed", node.textContent === tab);
  $("mode").selectedIndex = orbit;
  $("assumptions").hidden = tab === "Imaging";
  const labels =
    tab === "Passbands"
      ? f.visits.map((x) => x.id + " · " + x.band)
      : tab === "Imaging" && data.imaging
        ? data.imaging.trials.map((x) => x.name)
        : [];
  $("selection").hidden = !labels.length;
  $("select").replaceChildren(...labels.map((name, i) => new Option(name, i)));
  $("select").selectedIndex = tab === "Passbands" ? visit : companion;
  $("lead").textContent =
    tab === "Imaging"
      ? "Imaging coverage"
      : orbit
        ? "Selected alternative"
        : "Companion mass";
  $("verdict").textContent =
    tab === "Imaging"
      ? data.imaging
        ? plan.imaging.band + " band"
        : "Unavailable"
      : orbit
        ? fmt(f.period_days, 7) + " days"
        : data.physical
          ? "Conditional"
          : "Withheld";
  ({
    Orbits: orbits,
    Passbands: bands,
    Velocities: velocities,
    Imaging: imageStudy,
    Physics: physics,
  })[tab](f);
  if (
    tab !== "Imaging" &&
    tab !== "Orbits" &&
    (!f.converged || !f.covariance)
  ) {
    $("study")
      .querySelector("h2")
      .after(
        p(
          "Exploratory fit only. Local uncertainties are unavailable for this geometry.",
          "call",
        ),
      );
  }
}
document.title = plan.target + " · Joint orbit";
$("title").textContent = plan.target;
$("stage").textContent = "Joint orbit · " + plan.kind + " · BJD TDB";
$("context").textContent =
  plan.visits.length +
  " visits · " +
  plan.instruments.length +
  " spectrographs · " +
  data.fits.length +
  (data.fits.length === 1 ? " orbital solution" : " orbital solutions");
tabs.forEach((name) => {
  const btn = el("button", name);
  btn.onclick = () => go(name);
  $("tabs").append(btn);
});
data.fits.forEach((v, i) => $("mode").add(new Option(orbitName(v), i)));
$("mode").onchange = () => {
  orbit = $("mode").selectedIndex;
  render();
};
$("select").onchange = () => {
  if (tab === "Passbands") visit = $("select").selectedIndex;
  else {
    companion = $("select").selectedIndex;
    positions.set("image", companion);
  }
  render();
};
$("theme").onchange = () =>
  (document.documentElement.dataset.theme = $("theme").value);
$("reset").onclick = () => {
  visit = orbit = companion = 0;
  tab = tabs[0];
  positions.clear();
  residual = false;
  $("origin").open = false;
  render();
};
$("receipts").append(p("Study SHA-256 · " + data.input_sha256, "small"));
data.tables.forEach((t, i) =>
  $("receipts").append(
    p(
      plan.visits[i].id +
        " · " +
        t.observation +
        " · table SHA-256 " +
        t.table_sha256,
      "small",
    ),
  ),
);
$("receipts").append(
  p(
    "See result.json for the original study, trial fits, covariance and rejected alternatives. Keep these files private.",
  ),
);
small.addEventListener("change", () => {
  const id = document.activeElement.id;
  render();
  if (id) $(id)?.focus({ preventScroll: true });
});
render();
