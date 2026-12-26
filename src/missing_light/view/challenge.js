"use strict";
const el = (id) => document.getElementById(id),
  put = (id, v) => (el(id).textContent = v);
const {
  forecast: f,
  result: r,
  legacy_replay: replay,
} = JSON.parse(el("data").textContent);
const { models, designs, training: t } = f,
  root = document.documentElement;
let selected = f.primary,
  hidden = false;
const visit = () => +el("plan").value,
  axis = () => +el("axis").value,
  match = () => (r?.index === visit() ? r : null);
const n = (x, p = 2) =>
    Number.isFinite(x)
      ? Math.abs(x) >= 1e6 || (Math.abs(x) > 0 && Math.abs(x) < 0.5 * 10 ** -p)
        ? x.toExponential(2)
        : x.toFixed(p)
      : "—",
  pct = (x) =>
    x == null ? "unavailable" : (x >= 0.99995 ? ">99.99" : n(100 * x, 2)) + "%",
  name = (i) => models[i].name,
  unit = (i) => (i ? "mpx" : "ppm"),
  format = (x, i) => n(x, i ? 3 : 1),
  estimate = (a, e, i) => format(a, i) + " ± " + format(e, i) + " " + unit(i),
  star = (i) => models[i].host;
function facts(id, pairs) {
  el(id).replaceChildren(
    ...pairs
      .filter(([_, v]) => v != null)
      .map(([k, v]) => {
        const row = document.createElement("div"),
          dt = document.createElement("dt"),
          dd = document.createElement("dd");
        dt.textContent = k;
        dd.textContent = v;
        row.append(dt, dd);
        return row;
      }),
  );
}
put(
  "context",
  (f.simulated ? "Simulation" : "Measured field") +
    " · " +
    f.target +
    " · " +
    f.band +
    " band",
);
put(
  "anchor",
  "Sector " +
    t.sector +
    " · " +
    t.mid_jd +
    " BJD TDB · " +
    n(f.period_days, 5) +
    " d period",
);
put("measure", estimate(t.observed[0], Math.sqrt(t.covariance[0][0]), 0));
put("training", "Starting comparison · " + f.ranking.status);
el("plan").replaceChildren(
  ...designs.map((d, i) => new Option(d.visit + " · " + d.mask, i)),
);
el("best").disabled = f.best_design == null;
el("visit").hidden = !r;
facts("provenance", [
  ["Training source", f.source],
  ["Training study SHA-256", f.study],
  ["Training aperture", t.mask],
  ["Quadrature nodes per scenario", f.nodes],
  ["Calibration star", f.sensitivity.star],
  ["Observation source", r?.source],
  ["Observation SHA-256", r?.digest],
  ["Pixel file SHA-256", r?.measurement?.pixels],
  [
    "Model / measured light",
    r?.measurement ? n(r.measurement.model_to_measured, 3) : null,
  ],
]);
const color = (k) =>
  getComputedStyle(root)
    .getPropertyValue("--" + k)
    .trim();
function surface(node) {
  const w = node.clientWidth,
    h = node.clientHeight,
    ratio = Math.max(2, window.devicePixelRatio);
  node.width = Math.round(w * ratio);
  node.height = Math.round(h * ratio);
  const g = node.getContext("2d");
  g.scale(ratio, ratio);
  g.font = "12px monospace";
  g.textBaseline = "middle";
  function line(x1, y1, x2, y2, ink, width = 1, dash = []) {
    g.beginPath();
    g.moveTo(x1, y1);
    g.lineTo(x2, y2);
    g.lineWidth = width;
    g.strokeStyle = color(ink);
    g.setLineDash(dash);
    g.stroke();
    g.setLineDash([]);
  }
  return { g, w, h, line };
}
const lanes = models.map((m, i) => {
  const button = document.createElement("button"),
    title = document.createElement("div"),
    text = document.createElement("span"),
    value = document.createElement("span"),
    canvas = document.createElement("canvas");
  text.textContent = m.name + (m.constraint === 0 ? " · excluded" : "");
  text.className = "name";
  title.className = "choice";
  title.append(text, value);
  canvas.setAttribute("aria-hidden", "true");
  button.append(title, canvas);
  button.onclick = () => {
    selected = i;
    update();
  };
  el("profiles").append(button);
  return { button, canvas, value };
});
function profile(d, obs, j) {
  const means = d.predictions.map((p) => p.mean[j]),
    sigmas = d.predictions.map((p) => p.sigma[j]);
  if (match()?.observed) {
    means.push(match().observed[j]);
    sigmas.push(Math.sqrt(d.covariance[j][j]));
  }
  const low = Math.min(0, ...means.map((m, i) => m - 2 * sigmas[i]));
  const high = Math.max(0, ...means.map((m, i) => m + 2 * sigmas[i]));
  const delta = high - low;
  el("scale").replaceChildren(
    ...[low, (high + low) / 2, high].map((v) => {
      const a = document.createElement("span");
      a.textContent = format(v, j);
      return a;
    }),
  );
  lanes.forEach(({ button, canvas, value }, i) => {
    button.setAttribute("aria-pressed", selected === i);
    const a = means[i],
      s = sigmas[i];
    value.textContent = estimate(a, s, j);
    const { g, w, h, line } = surface(canvas),
      X = (v) => 10 + ((v - low) / delta) * (w - 20),
      mid = h / 2;
    const ink = selected === i ? "accent" : "data";
    line(10, mid, w - 10, mid, "line");
    for (const v of [low, low + delta / 2, high])
      line(X(v), mid - 3, X(v), mid + 3, "border");
    if (obs) {
      const m = obs[j],
        err = sigmas.at(-1);
      g.fillStyle = color("ink");
      g.globalAlpha = 0.12;
      g.fillRect(X(m - err), 1, X(m + err) - X(m - err), h - 2);
      g.globalAlpha = 1;
      line(X(m), 1, X(m), h - 1, "ink", 1.6, [4, 2]);
    }
    line(X(a - s), mid, X(a + s), mid, ink, 2.25);
    for (const v of [a - s, a + s])
      line(X(v), mid - 5, X(v), mid + 5, ink, 1.5);
    g.beginPath();
    g.arc(X(a), mid, 5, 0, Math.PI * 2);
    g.fillStyle = color("surface");
    g.fill();
    g.strokeStyle = color(ink);
    g.lineWidth = 2;
    g.stroke();
  });
}
function calibration(s) {
  put(
    "path",
    s.star + " · one standard deviation is " + n(s.sigma_mag, 3) + " mag",
  );
  const flip = s.change;
  put(
    "reversal",
    flip
      ? "First reversal near " +
          n(flip.delta_mag, 4) +
          " mag (" +
          n(flip.sigma, 3) +
          " σ). " +
          name(flip.winner) +
          " overtakes " +
          name(s.primary) +
          "."
      : s.status === "tied at baseline"
        ? "Two scenarios already share the lead."
        : s.status === "no active rival"
          ? "No active rival to compare."
          : "No sampled reversal within ±3 σ.",
  );
  put(
    "limit",
    s.curve.length
      ? "Above zero, " +
          name(s.primary) +
          " leads. The scan steps by 0.05 σ and refines the first bracket on each side. Narrow reversals can escape detection."
      : "",
  );
  el("sweep").hidden = !s.curve.length;
  if (!s.curve.length) return;
  const pts = [...s.curve, [0, s.log_margin]].sort((a, b) => a[0] - b[0]);
  const { g, w, h, line } = surface(el("sweep")),
    a = Math.min(0, ...pts.map((p) => p[1])),
    b = Math.max(0.01, ...pts.map((p) => p[1]));
  const X = (v) => 12 + ((v + 3) / 6) * (w - 26),
    Y = (v) => 44 + ((b - v) / (b - a)) * (h - 85);
  g.fillStyle = color("dim");
  g.fillText("Log margin  " + n(a, 1) + " to " + n(b, 1), 6, 14, w - 12);
  line(12, Y(0), w - 14, Y(0), "border", 1, [4, 3]);
  line(X(0), 32, X(0), h - 31, "line");
  for (let i = 1; i < pts.length; i++)
    line(
      X(pts[i - 1][0]),
      Y(pts[i - 1][1]),
      X(pts[i][0]),
      Y(pts[i][1]),
      "data",
      2.5,
    );
  if (flip) {
    line(X(flip.sigma), 32, X(flip.sigma), h - 31, "accent", 1.5, [3, 3]);
    g.beginPath();
    g.arc(X(flip.sigma), Y(0), 4.5, 0, Math.PI * 2);
    g.fillStyle = color("accent");
    g.fill();
  }
  g.fillStyle = color("dim");
  g.textAlign = "center";
  for (const t of [-3, 0, 3]) g.fillText(t + "σ", X(t), h - 12);
}
function update() {
  const d = designs[visit()],
    j = axis(),
    test = match(),
    obs = hidden ? null : test?.observed,
    checked = !!obs;
  el("toggle").hidden = !test?.observed;
  put("toggle", hidden ? "Show observation" : "Hide observation");
  const review = hidden && test?.observed;
  const rank = checked ? test.ranking : f.ranking,
    a = models[selected],
    pred = d.predictions[selected],
    pair = d.pairs[0];
  put(
    "phase",
    checked
      ? "Revealed visit"
      : review
        ? "Training comparison"
        : test
          ? "Visit unavailable"
          : "Frozen forecast",
  );
  put("aperture", "Sector " + d.sector + " · " + d.mask);
  put(
    "observation",
    checked
      ? "Measured  " +
          estimate(obs[j], Math.sqrt(d.covariance[j][j]), j) +
          " · planned uncertainty"
      : review
        ? "Measurement hidden for comparison. Scale held fixed."
        : test
          ? "No usable measurement. Training evidence only."
          : r
            ? "Forecast only. The observation belongs to " + r.visit + "."
            : "No later measurement opened.",
  );
  profile(d, obs, j);
  put(
    "key",
    "Open circles and bars show predicted mean ± 1 σ." +
      (checked
        ? " Dashed line and band show the measurement and its planned error."
        : "") +
      " Select a row to inspect its model.",
  );
  put("leverage", d.leverage);
  put(
    "gap",
    pair
      ? name(pair.first) +
          " and " +
          name(pair.second) +
          " differ by " +
          n(pair.depth_gap_ppm, 1) +
          " ppm. Joint separation " +
          n(pair.distance) +
          " noise units." +
          (pair.distance < 2 ? " This plan gives little leverage." : "")
      : "Only one scenario has nonzero prior support.",
  );
  put("title", a.name);
  put("host", a.host + " · " + a.family + (a.constraint ? "" : " · excluded"));
  facts("physics", [
    ["Prior × constraint", n(a.prior, 3) + " × " + n(a.constraint, 3)],
    ["Fitted radius ratio", n(a.k, 4)],
    ["Eclipsed fraction", pct(a.intrinsic)],
    [
      "Captured light share",
      pct(t.fractions[f.hosts.indexOf(a.host)]) + " → " + pct(pred.fraction),
    ],
    ["Training weight", pct(f.ranking.model_mass[selected])],
    ["Updated weight", checked ? pct(rank.model_mass[selected]) : null],
  ]);
  facts(
    "prediction",
    ["Depth", "Column shift", "Row shift"].map((s, i) => [
      s,
      estimate(pred.mean[i], pred.sigma[i], i),
    ]),
  );
  put(
    "score",
    checked
      ? "Visit log score " +
          n(test.individual_scores[selected]) +
          ". " +
          (a.constraint
            ? "Higher favours a closer forecast."
            : "Excluded from the model mixture.")
      : "One standard deviation includes planned noise. Shifts are in millipixels.",
  );
  put("decision", checked ? "After reveal" : "Training evidence");
  put(
    "status",
    rank.assignment ? rank.assignment + " · conditional host" : rank.status,
  );
  put(
    "warning",
    rank.possible_omissions.length
      ? "No host assigned. The measurements still allow an eclipse on " +
          rank.possible_omissions.join(", ") +
          ". Include the missing source in a new comparison."
      : rank.status === "incompatible fit"
        ? "The comparison fails its absolute fit check. Relative weights can still concentrate on one poor explanation."
        : rank.assignment
          ? "The host is supported among the supplied alternatives. The physical cause remains open."
          : "No host assigned. A high relative weight alone cannot establish the source.",
  );
  put(
    "weights",
    (replay ? "Earlier forecast verified. Current host checks applied. " : "") +
      "Results depend on the supplied scenarios. Exclusions below remove one family at a time.",
  );
  const fp = "False positive share";
  facts("odds", [
    ["Prior after constraints", pct(f.prior_fp)],
    [fp, pct(rank.conditional_fp)],
    ...Object.entries(rank.leave_out).map(([k, x]) => [
      "Without " + k,
      rank.inadequate_without.includes(k) ? "no adequate fit" : pct(x),
    ]),
    [
      "Motion alone",
      (checked ? test : f).centroid_only.assignment ?? "unassigned",
    ],
    ["Fixed-loss log score", checked ? n(test.log_score) : null],
    ["Variable-loss log score", checked ? n(test.variable_log_score) : null],
  ]);
  put(
    "omissions",
    (rank.omitted.length
      ? "Missing families · " + rank.omitted.join(", ") + ". "
      : "All four families represented. ") +
      (rank.unmodelled.length
        ? "No active scenario for " + rank.unmodelled.join(", ") + ". "
        : "") +
      (rank.variable_omissions.length
        ? "Changing losses on " +
          rank.variable_omissions.join(", ") +
          " remain possible. "
        : "") +
      (checked && test.variable_log_gain > Math.log(10)
        ? "A changing intrinsic loss scores materially better. "
        : "") +
      "Other causes remain possible.",
  );
  const controls = f.noise.detector_controls;
  facts("noise", [
    [
      "Training Gaussian tail",
      f.noise.gaussian_null_tail === 0
        ? "below numeric range"
        : n(f.noise.gaussian_null_tail, 4),
    ],
    [
      "Visit Gaussian tail",
      checked
        ? test.noise.gaussian_null_tail === 0
          ? "below numeric range"
          : n(test.noise.gaussian_null_tail, 4)
        : null,
    ],
    ["Detector controls", controls ? controls.source : "unavailable"],
    [
      "Control exceedances",
      controls ? controls.exceedances + " / " + controls.trials : null,
    ],
    ["Control rank", controls ? n(controls.rank, 4) : null],
  ]);
  calibration(checked ? test.sensitivity : f.sensitivity);
}
function choose(index) {
  el("plan").value = index;
  update();
}
function reset() {
  hidden = false;
  selected = f.primary;
  el("axis").value = 0;
  choose(r?.index ?? f.best_design ?? 0);
}
el("plan").onchange = update;
el("axis").onchange = update;
el("best").onclick = () => choose(f.best_design);
el("visit").onclick = () => {
  hidden = false;
  choose(r.index);
};
el("toggle").onclick = () => {
  hidden = !hidden;
  update();
};
el("guide").onclick = () => el("method").showModal();
el("close").onclick = () => el("method").close();
el("still").onchange = () =>
  root.classList.toggle("still", el("still").checked);
el("theme").onchange = () => {
  root.dataset.theme = el("theme").value;
  update();
};
el("reset").onclick = () => {
  document.querySelector("details").open = false;
  reset();
  el("plan").focus();
};
window.addEventListener("resize", update);
reset();
