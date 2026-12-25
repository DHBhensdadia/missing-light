"use strict";
const $ = (id) => document.getElementById(id);
const put = (id, value) => ($(id).textContent = value);
const D = JSON.parse($("data").textContent);
const { info: I, frames: F, scene: S, photometry: P } = D;
const NX = I.nx,
  NY = I.ny;
const fmt = (n, d = 1) =>
  Number.isFinite(n)
    ? (Math.abs(n) < 0.5 * Math.pow(10, -d) ? 0 : n).toLocaleString("en-US", {
        maximumFractionDigits: d,
      })
    : "—";
const ppm = (n) => fmt(n * 1e6, 0);
const pct = (n) => fmt(100 * n, 2) + "%";
const pair = (p, d = 3) =>
  p ? p.map((x) => fmt(x, d)).join(", ") : "unavailable";
const band = (q, show = pct) =>
  q
    ? show(q[1]) + "  (" + show(q[0]) + " to " + show(q[2]) + ")"
    : "unavailable";
const options = (id, values) =>
  values.forEach((v, k) => $(id).add(new Option(v, k)));
const num = (id) => Number($(id).value);
const add = (id, value) => {
  const p = document.createElement("p");
  p.textContent = value;
  $(id).append(p);
};
const list = (id, items) => {
  $(id).replaceChildren();
  for (const [key, value] of items) {
    const block = document.createElement("div"),
      dt = document.createElement("dt"),
      dd = document.createElement("dd");
    dt.textContent = key;
    dd.textContent = value;
    block.append(dt, dd);
    $(id).append(block);
  }
};
const ident = I.identity;
put(
  "context",
  (I.simulated ? "Simulation" : "TIC " + ident.TICID) +
    " · Sector " +
    ident.SECTOR +
    " · Camera " +
    ident.CAMERA +
    " / CCD " +
    ident.CCD,
);
put(
  "span",
  "BJD " +
    I.mid_jd +
    " TDB · " +
    fmt(I.hours, 4) +
    " h · " +
    NX +
    " × " +
    NY +
    " pixels",
);
options("mask", I.masks);
options(
  "star",
  S.stars.map((a) => a.id),
);
options(
  "x",
  Array.from({ length: NX }, (_, i) => i),
);
options(
  "y",
  Array.from({ length: NY }, (_, i) => i),
);
$("cursor").max = F.length - 1;
$("cursor").value = I.center;
const gaps = F.flatMap((f, k) => (f.state !== "usable" ? [k] : []));
const crossings = F.flatMap((f, k) => (f.track ? [k] : []));
$("gap").disabled = !gaps.length;
$("trail").hidden = !crossings.length;
$("raw").disabled = !P.apertures.length;
$("raw").checked = $("raw").disabled;
$("sky").disabled = !I.sky.length;
const color = (k) =>
  getComputedStyle(document.documentElement)
    .getPropertyValue("--" + k)
    .trim();
function prepare(id) {
  const canvas = $(id),
    w = canvas.clientWidth,
    h = canvas.clientHeight,
    scale = Math.min(3, devicePixelRatio || 1);
  canvas.width = Math.round(w * scale);
  canvas.height = Math.round(h * scale);
  const c = canvas.getContext("2d");
  c.scale(scale, scale);
  return { c, w, h };
}
function plotBox(w, h) {
  const step = Math.min(w / NX, h / NY);
  return { step, l: (w - NX * step) / 2, t: (h - NY * step) / 2 };
}
function tone(value, limit, signed) {
  const z =
    Math.asinh(
      (50 * (signed ? Math.abs(value) : Math.max(value, 0))) / (limit || 1),
    ) / Math.asinh(50);
  const mono = $("theme").value === "mono";
  const low = mono ? [18, 18, 18] : [11, 17, 26];
  const high = mono
    ? [250, 250, 250]
    : signed
      ? value > 0
        ? [255, 184, 97]
        : [106, 210, 255]
      : [255, 244, 212];
  return (
    "rgb(" +
    low.map((v, i) => Math.round(v + z * (high[i] - v))).join(",") +
    ")"
  );
}
function plate(id, values, frame) {
  const { c, w, h } = prepare(id),
    { step: l, l: ox, t: oy } = plotBox(w, h);
  const mask = new Set(D.masks[num("mask")]),
    signed = id === "diff";
  const xy = (k) => [ox + (k % NX) * l, oy + (NY - 1 - Math.floor(k / NX)) * l];
  const at = (x, y) => [ox + (x + 0.5) * l, oy + (NY - 0.5 - y) * l];
  c.fillStyle = "#0b111a";
  c.fillRect(0, 0, w, h);
  if (values.every((v) => v === null)) {
    c.textAlign = "center";
    c.fillStyle = "white";
    c.font = "13px system-ui";
    c.fillText("No data", w / 2, h / 2);
    return;
  }
  const line = (a, b, x, y) => {
    c.moveTo(a, b);
    c.lineTo(x, y);
  };
  values.forEach((v, k) => {
    const [x, y] = xy(k);
    if (v === null) {
      c.beginPath();
      line(x + 1, y + 1, x + l - 1, y + l - 1);
      line(x + 1, y + l - 1, x + l - 1, y + 1);
      c.strokeStyle = "#8091a4";
      c.lineWidth = 1;
      c.stroke();
      return;
    }
    c.fillStyle = tone(v, D.scale[+signed], signed);
    c.fillRect(x + 0.4, y + 0.4, l - 0.8, l - 0.8);
    if (signed && $("theme").value === "mono" && v !== 0) {
      c.fillStyle = Math.abs(v) > D.scale[+signed] * 0.22 ? "black" : "white";
      c.textAlign = "center";
      c.font = Math.min(13, l * 0.8) + "px system-ui";
      c.fillText(v < 0 ? "−" : "+", x + l / 2, y + l * 0.68);
    }
  });
  c.beginPath();
  for (const k of mask) {
    const [x, y] = xy(k);
    if (k % NX === 0 || !mask.has(k - 1)) line(x, y, x, y + l);
    if (k % NX === NX - 1 || !mask.has(k + 1)) line(x + l, y, x + l, y + l);
    if (!mask.has(k + NX)) line(x, y, x + l, y);
    if (!mask.has(k - NX)) line(x, y + l, x + l, y + l);
  }
  const ink = (value, width = 1.7) => {
    c.strokeStyle = "#090b10";
    c.lineWidth = width + 2;
    c.stroke();
    c.strokeStyle = value;
    c.lineWidth = width;
    c.stroke();
  };
  const mono = $("theme").value === "mono";
  ink(mono ? "white" : "#ffbf80");
  if ($("sky").checked) {
    c.beginPath();
    for (const k of I.sky) {
      const [x, y] = xy(k);
      c.rect(x + l * 0.3, y + l * 0.3, l * 0.4, l * 0.4);
    }
    c.setLineDash([2, 2]);
    ink("#eee", 1);
    c.setLineDash([]);
  }
  if ($("marks").checked) {
    S.stars.forEach((a, i) => {
      const [x, y] = at(
        a.x + (frame?.shift[0] ?? 0),
        a.y + (frame?.shift[1] ?? 0),
      );
      if (x < ox || x > w - ox || y < oy || y > h - oy) return;
      const selected = i === num("star");
      c.beginPath();
      c.arc(x, y, Math.max(3, l * (selected ? 0.4 : 0.21)), 0, Math.PI * 2);
      if (selected) c.setLineDash([4, 2]);
      ink(mono ? "white" : "#8fe5ff", selected ? 2 : 1);
      c.setLineDash([]);
    });
    if (frame?.centroid) {
      const [x, y] = at(...frame.centroid),
        r = 6;
      c.beginPath();
      line(x - r, y, x + r, y);
      line(x, y - r, x, y + r);
      ink("white", 1.6);
    }
  }
  if (frame?.track) {
    const [x, y] = at(...frame.track);
    c.beginPath();
    c.moveTo(x, y - 8);
    c.lineTo(x + 8, y + 6);
    c.lineTo(x - 8, y + 6);
    c.closePath();
    ink("white");
  }
  const [x, y] = xy(num("x") + NX * num("y"));
  c.beginPath();
  c.rect(x + 2, y + 2, l - 4, l - 4);
  ink("white", 1.4);
}
const start = F[0].hours,
  end = F.at(-1).hours;
function trace() {
  const { c, w, h } = prepare("trace"),
    j = num("mask"),
    a = P.apertures[j];
  const ys = F.map((f, i) => ($("raw").checked ? f.sums[j] : a.curve[i]));
  const valid = ys.filter(Number.isFinite);
  const lo = valid.length ? Math.min(...valid) : 0,
    hi = valid.length ? Math.max(...valid) : 1;
  const X = (t) =>
    8 + (end === start ? 0.5 : (t - start) / (end - start)) * (w - 16);
  const Y = (n) => h - 20 - ((n - lo) / (hi - lo || 1)) * (h - 40);
  c.fillStyle = color("surface");
  c.fillRect(0, 0, w, h);
  c.fillStyle = color("shade");
  c.fillRect(X(-I.hours / 2), 0, X(I.hours / 2) - X(-I.hours / 2), h);
  c.fillStyle = color("data");
  ys.forEach((v, i) => {
    const x = X(F[i].hours);
    if (v === null || F[i].state !== "usable") {
      c.fillRect(x - 1, h - 8, 2, 6);
      if (v === null) return;
    }
    const y = Y(v);
    c.beginPath();
    c.arc(x, y, 2, 0, 2 * Math.PI);
    c.fill();
  });
  const i = num("cursor"),
    x = X(F[i].hours);
  c.fillStyle = color("accent");
  c.fillRect(x - 1, 0, 2, h);
  if (ys[i] !== null) {
    c.beginPath();
    c.arc(x, Y(ys[i]), 5, 0, 2 * Math.PI);
    c.fill();
  }
  put(
    "axis",
    fmt(start, 2) +
      " to " +
      fmt(end, 2) +
      " h · " +
      (valid.length ? fmt(lo) + " to " + fmt(hi) + " e−/s" : "No flux") +
      " · Lower ticks mark exclusions",
  );
}
function paint() {
  const i = num("cursor"),
    f = F[i],
    m = num("mask"),
    k = num("x") + NX * num("y");
  const diff = f.flux.map((v, n) =>
    v === null || P.reference[n] === null ? null : P.reference[n] - v,
  );
  plate("ref", P.reference, null);
  plate("frame", f.flux, f);
  plate("diff", diff, f);
  trace();
  const reading = (v, e) =>
    v === null
      ? "Unavailable"
      : fmt(v, 2) +
        (Number.isFinite(e) && e >= 0 ? " ± " + fmt(e, 2) : "") +
        " e−/s";
  put("median", reading(P.reference[k], P.reference_error[k]));
  put("reading", reading(f.flux[k], f.errors[k]));
  put(
    "loss",
    reading(
      diff[k],
      f.errors[k] > 0 && P.reference_error[k] !== null
        ? Math.hypot(f.errors[k], P.reference_error[k])
        : null,
    ),
  );
  put(
    "pixel",
    (D.masks[m].includes(k) ? "In aperture" : "Outside aperture") +
      (I.sky.includes(k) ? " · Sky" : ""),
  );
  put("position", "ICRS " + pair(I.coordinates[k], 6) + "°");
  put(
    "key",
    "Select a pixel in any view. Outline = aperture." +
      ($("marks").checked
        ? " Dashed ring = selected star · Cross = centroid."
        : "") +
      " Fixed asinh intensity from 0 to " +
      fmt(D.scale[0]) +
      " e−/s. Difference ±" +
      fmt(D.scale[1]) +
      " e−/s · " +
      ($("theme").value === "mono" ? "Signed cells" : "Amber loss, blue gain") +
      ".",
  );
  put(
    "clock",
    f.cadence === null
      ? "No exposure at centre"
      : "Cadence " + f.cadence + " · " + fmt(f.hours, 4) + " h",
  );
  put(
    "state",
    f.state +
      " · " +
      f.region +
      (f.time === null ? "" : " · BTJD " + fmt(f.time, 7)) +
      " · Sum " +
      reading(f.sums[m], f.sigma[m]),
  );
  $("cursor").setAttribute(
    "aria-valuetext",
    $("clock").textContent + " " + $("state").textContent,
  );
  $("gap").disabled = !gaps.some((k) => k !== i);
  $("prev").disabled = i === 0;
  $("next").disabled = i === F.length - 1;
  put(
    "location",
    "Pipeline centroid " +
      pair(f.centroid) +
      " px · Pointing " +
      pair(f.shift) +
      " px · Background " +
      fmt(f.sky) +
      " e−/s per pixel" +
      (f.track
        ? " · △ Moving peak " +
          pair(f.track) +
          " px · Excess in mask " +
          fmt(f.track_source[m]) +
          " e−/s · In sky pixels " +
          fmt(f.track_sky) +
          " e−/s"
        : ""),
  );
}
function summary() {
  const j = num("mask"),
    a = P.apertures[j],
    s = S.stars[num("star")],
    b = s.budgets[j],
    balance = S.budgets[j];
  put(
    "measure",
    a ? ppm(a.depth) + " ± " + ppm(a.error) + " ppm" : "Unavailable",
  );
  put(
    "sample",
    P.event +
      " in event · " +
      P.controls +
      " controls · " +
      P.common +
      " common",
  );
  put("name", s.id);
  put(
    "origin",
    (s.on_stamp ? "On stamp" : "Outside stamp") +
      " · " +
      fmt(s.separation, 2) +
      "″ separation · ΔT " +
      fmt(s.contrast, 2) +
      " mag" +
      (s.motion_missing
        ? " · Motion unknown"
        : " · Propagated " + fmt(s.moved_arcsec, 3) + "″"),
  );
  list("fraction", [
    ["Reference x, y", pair([s.x, s.y]) + " px"],
    ["Local peak distance", fmt(s.peak_distance, 2) + " px"],
    ["Light captured", band(b?.throughput)],
    ["Share of aperture", band(b?.fraction)],
    ["Residual (e−/s)", band(balance?.unexplained, fmt)],
    ["Scene balance", balance?.status ?? P.status],
  ]);
  const verdict = b?.status ?? "No loss estimate";
  put("claim", verdict[0].toUpperCase() + verdict.slice(1));
  put(
    "interpretation",
    "Required loss assumes this star alone faded. Intervals show 95% of draws. " +
      (S.stars[0].on_stamp
        ? "No host assigned."
        : "Intended target outside stamp.") +
      (P.tracks.length ? " A moving excess may bias the comparison." : "") +
      (b?.fraction?.[2] > 1
        ? " Shares above 100% indicate model or calibration tension."
        : "") +
      (b?.required?.[1] < 0 ? " Negative loss means brightening." : ""),
  );
  list("test", [
    ["Required loss", band(b?.required)],
    ["Predicted depth (ppm)", band(b?.expected, ppm)],
    [
      "Measured − predicted (ppm)",
      j === 0 ? "Reference mask" : band(b?.mismatch, ppm),
    ],
    ["Without pointing model", a ? ppm(a.raw_depth) + " ppm" : "—"],
    ["Pointing test", a?.correction.reason ?? "—"],
  ]);
  put(
    "comparison",
    a
      ? "Predictions transfer the pipeline loss to each mask assuming " +
          s.id +
          " dimmed. Uncertainty on the change includes shared measurements."
      : P.status,
  );
  document.querySelectorAll("#options tr").forEach((row, k) => {
    const item = P.apertures[k];
    row.classList.toggle("chosen", j === k);
    row.querySelector("button").setAttribute("aria-pressed", j === k);
    row.lastChild.textContent = band(s.budgets[k]?.expected, ppm);
    row.children[1].textContent = item
      ? ppm(item.depth) + " ± " + ppm(item.error)
      : "—";
    row.children[2].textContent = item
      ? ppm(item.delta) + " ± " + ppm(item.delta_error)
      : "—";
  });
  const audit = a?.correction;
  $("motion").replaceChildren();
  add(
    "motion",
    "Pipeline centroid change after control fit (pixels) " +
      pair(P.centroid_shift, 5) +
      ". This motion is never used to remove a dip.",
  );
  if (audit?.linear_mae !== undefined)
    add(
      "motion",
      "Held-out median error " +
        fmt(audit.linear_mae, 3) +
        " → " +
        fmt(audit.motion_mae, 3) +
        " e−/s. " +
        (audit.applied ? "Applied " : "Tested ") +
        audit.predictors.join(", ") +
        ". " +
        (audit.omitted ?? ""),
    );
  if (!P.tracks.length)
    add(
      "motion",
      "No qualifying moving peak. Faint or slow objects may remain.",
    );
  P.tracks.forEach((t) =>
    add(
      "motion",
      t.points.length +
        " positions over " +
        fmt(t.length, 2) +
        " px · RMS " +
        fmt(t.rms, 2) +
        " px · " +
        (t.in_masks[j] ? "Crosses this aperture" : "Clear of this aperture") +
        " · " +
        (t.in_sky === null
          ? "No sky mask"
          : t.in_sky
            ? "Crosses sky pixels"
            : "Clear of sky pixels") +
        ". A bright source in a sky sample can mimic dimming. No second background subtraction is applied.",
    ),
  );
}

function go(i) {
  $("cursor").value = i;
  paint();
}
function pickStar() {
  const s = S.stars[num("star")];
  if (s.on_stamp) {
    $("x").value = Math.round(s.x);
    $("y").value = Math.round(s.y);
  }
  summary();
  paint();
}
function chooseMask(j) {
  $("mask").value = j;
  summary();
  paint();
}
I.masks.forEach((name, j) => {
  const row = $("options").insertRow(),
    head = document.createElement("th"),
    b = document.createElement("button");
  head.scope = "row";
  b.textContent = name;
  b.onclick = () => {
    chooseMask(j);
    $("mask").focus();
  };
  head.append(b);
  row.append(head);
  for (let n = 0; n < 3; n++) row.insertCell();
});
$("mask").onchange = () => chooseMask(num("mask"));
$("star").onchange = pickStar;
for (const id of ["sky", "marks", "raw", "x", "y"]) $(id).onchange = paint;
$("cursor").oninput = paint;
$("prev").onclick = () => go(num("cursor") - 1);
$("next").onclick = () => go(num("cursor") + 1);
$("event").onclick = () => go(I.center);
$("gap").onclick = () => go(gaps.find((k) => k > num("cursor")) ?? gaps[0]);
$("trail").onclick = () =>
  go(crossings.find((k) => k > num("cursor")) ?? crossings[0]);
for (const id of ["ref", "frame", "diff"])
  $(id).onclick = (e) => {
    const { step, l, t } = plotBox(e.target.clientWidth, e.target.clientHeight);
    const x = Math.floor((e.offsetX - l) / step),
      y = NY - 1 - Math.floor((e.offsetY - t) / step);
    if (x >= 0 && x < NX && y >= 0 && y < NY) {
      $("x").value = x;
      $("y").value = y;
      paint();
    }
  };
$("trace").onclick = (e) => {
  const t =
    start +
    ((end - start) * (e.offsetX - 8)) / Math.max(1, e.target.clientWidth - 16);
  const best = F.reduce((a, b) =>
    Math.abs(a.hours - t) < Math.abs(b.hours - t) ? a : b,
  );
  if (Math.abs(best.hours - t) > I.identity.TIMEDEL * 12 && F.length > 1) {
    put("state", "No exposure at this time. Selection unchanged.");
    return;
  }
  go(F.indexOf(best));
};
$("theme").onchange = () => {
  document.documentElement.dataset.theme = $("theme").value;
  paint();
};
$("still").onchange = () =>
  document.documentElement.classList.toggle("still", $("still").checked);
$("guide").onclick = () => $("dialog").showModal();
$("close").onclick = () => $("dialog").close();
add(
  "source",
  S.inputs.source + " · " + S.inputs.captured + " · epoch " + fmt(I.epoch, 4),
);
add(
  "source",
  "Gaussian σ " +
    fmt(S.inputs.sigma, 3) +
    " px · T zero point " +
    fmt(S.inputs.zero_point, 3) +
    " · " +
    S.draws +
    " draws · seed " +
    S.seed,
);
add(
  "source",
  "Release " +
    ident.DATA_REL +
    " · " +
    ident.PROCVER +
    " · " +
    I.untimed +
    " untimed rows · " +
    P.sap_samples +
    " common SAP comparisons · maximum absolute discrepancy " +
    fmt(P.sap_max_ppm, 4) +
    " ppm",
);
add(
  "source",
  "Pipeline crowding " +
    fmt(I.crowding, 4) +
    " · throughput " +
    fmt(I.throughput, 4),
);
for (const [label, file] of [
  ["Pixels", I],
  ["SAP", I.light],
])
  if (file)
    add(
      "source",
      label +
        " SHA-256 " +
        file.sha256 +
        " · " +
        file.checks.map((c) => c.hdu + " " + c.status).join(" · "),
    );
add("source", "Study SHA-256 " + I.study);
window.addEventListener("resize", paint);
$("x").value = Math.floor(NX / 2);
$("y").value = Math.floor(NY / 2);
pickStar();
