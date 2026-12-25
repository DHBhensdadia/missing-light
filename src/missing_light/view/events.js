"use strict";
const $ = (id) => document.getElementById(id),
  d = JSON.parse($("data").textContent);
const put = (id, text) => ($(id).textContent = text),
  end = d.hour.at(-1);
const spacing = d.hour.slice(1).map((x, i) => x - d.hour[i]);
const limit = Math.max(
  0.25,
  4 * [...spacing].sort((a, b) => a - b)[Math.floor(spacing.length / 2)],
);
const gaps = spacing.flatMap((width, i) =>
  width > limit ? [{ left: d.hour[i], width }] : [],
);
put(
  "holes",
  gaps.length
    ? gaps.length +
        (gaps.length === 1 ? " gap over " : " gaps over ") +
        fixed(limit, 2) +
        " h between midpoints · hatched on both tracks"
    : "",
);
function fixed(value, digits = 3) {
  return Number(value).toFixed(digits);
}
const label = { sequence: "Sequence", box: "Box" };
function add(parent, tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  parent.append(node);
  return node;
}
function svg(parent, tag, attrs) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs))
    node.setAttribute(key, value);
  parent.append(node);
  return node;
}
function pair(parent, a, b, tag = "span") {
  const line = add(parent, "div", null, "pair");
  add(line, tag, a);
  add(line, tag, b);
}
let current, selected, arm, first, last, focusLine;
const ordered = (key) =>
  [...d.methods[key].events].sort((a, b) => a.hour - b.hour);
function nearest(events, at) {
  return events.reduce(
    (best, candidate) =>
      !best || Math.abs(candidate.hour - at) < Math.abs(best.hour - at)
        ? candidate
        : best,
    null,
  );
}
function lanes() {
  $("lanes").replaceChildren();
  for (const key of ["sequence", "box"]) {
    const track = add($("lanes"), "div", null, "track"),
      events = ordered(key);
    const toggle = add(track, "button", label[key]);
    add(toggle, "span", events.length + (d.methods[key].truncated ? "+" : ""));
    toggle.setAttribute("aria-pressed", arm === key);
    toggle.onclick = () =>
      select(key, nearest(events, selected?.hour ?? 0), toggle);
    const lane = add(track, "div");
    for (const gap of gaps) {
      const hole = add(lane, "span", null, "hole");
      hole.style.left = (100 * gap.left) / end + "%";
      hole.style.width = (100 * gap.width) / end + "%";
      hole.title = fixed(gap.width, 2) + " h between exposures";
    }
    events.forEach((ev, i) => {
      const mark = add(lane, "button", null, "mark");
      mark.setAttribute(
        "aria-label",
        label[key] + " " + (i + 1) + " at JD " + fixed(ev.center, 6),
      );
      mark.title = mark.getAttribute("aria-label");
      mark.setAttribute("aria-pressed", ev === selected);
      mark.style.left = (ev.hour / end) * 100 + "%";
      mark.style.width = "min(24px, 6%)";
      mark.style.setProperty("--size", (100 * ev.hours) / end + "cqi");
      mark.onclick = () => select(key, ev, mark);
    });
  }
}
function showReading() {
  const i = Number($("probe").value);
  const value =
    "JD " +
    fixed(d.origin + d.hour[i] / 24, 7) +
    " · " +
    fixed((d.flux[i] - 1) * 1e6, 1) +
    " ppm · " +
    fixed(d.seconds[i], 1) +
    " s";
  put("reading", value);
  $("probe").setAttribute("aria-valuetext", value);
  const x = focusLine.x(d.hour[i]);
  focusLine.line.setAttribute("x1", x);
  focusLine.line.setAttribute("x2", x);
}
function plot() {
  const host = $("plot");
  host.replaceChildren();
  const h = selected?.hour ?? end / 2;
  const span = selected ? Number($("zoom").value) * selected.hours : end / 2;
  const lo = Math.max(0, h - span),
    hi = Math.min(end, h + span);
  first = d.hour.findIndex((t) => t >= lo);
  last = d.hour.findLastIndex((t) => t <= hi);
  const ppm = d.flux.slice(first, last + 1).map((v) => (v - 1) * 1e6);
  const low = Math.min(-1, ...ppm),
    high = Math.max(1, ...ppm);
  const x = (t) => 2 + (96 * (t - lo)) / (hi - lo) + "%",
    y = (v) => 6 + (88 * (high - v)) / (high - low) + "%";
  const graph = svg(host, "svg", {
    role: "img",
    "aria-label":
      ppm.length +
      " observed samples, " +
      Math.round(low) +
      " to " +
      Math.round(high) +
      " ppm. The slider reads each exposure.",
  });
  if (selected) {
    const a = Math.max(lo, h - selected.hours / 2),
      b = Math.min(hi, h + selected.hours / 2);
    svg(graph, "rect", {
      x: x(a),
      y: 0,
      width: (96 * (b - a)) / (hi - lo) + "%",
      height: "100%",
      fill: "var(--accent)",
      opacity: 0.1,
    });
    for (const t of [a, h, b])
      svg(graph, "line", {
        x1: x(t),
        x2: x(t),
        y1: 0,
        y2: "100%",
        stroke: "var(--accent)",
        "stroke-dasharray": t === h ? "4 5" : "1 5",
      });
  }
  svg(graph, "line", {
    x1: 0,
    x2: "100%",
    y1: y(0),
    y2: y(0),
    stroke: "var(--border)",
  });
  ppm.forEach((v, j) => {
    const time = d.hour[first + j],
      w = d.seconds[first + j] / 7200;
    svg(graph, "line", {
      x1: x(time - w),
      x2: x(time + w),
      y1: y(v),
      y2: y(v),
      stroke: "var(--data)",
      opacity: 0.6,
    });
    svg(graph, "circle", {
      cx: x(time),
      cy: y(v),
      r: ppm.length > 600 ? 1.2 : 2.4,
      fill: "var(--data)",
    });
  });
  focusLine = {
    x,
    line: svg(graph, "line", {
      y1: 0,
      y2: "100%",
      stroke: "var(--ink)",
      "stroke-width": 1.2,
      "pointer-events": "none",
    }),
  };
  put("range", Math.round(low) + " to " + Math.round(high) + " ppm");
  put(
    "caption",
    ppm.length + " measurements · horizontal marks span each exposure",
  );
  $("ticks").replaceChildren();
  for (const t of [lo, (lo + hi) / 2, hi])
    add($("ticks"), "span", fixed(t - h, 2) + " h");
  put(
    "windowTitle",
    selected ? "Hours from proposal" : "Hours from span midpoint",
  );
  const probe = $("probe");
  probe.min = first;
  probe.max = last;
  const old = Number(probe.value);
  probe.value =
    current === selected && old >= first && old <= last
      ? old
      : (selected?.index ?? Math.round((first + last) / 2));
  current = selected;
  showReading();
  host.onclick = (e) => {
    const b = host.getBoundingClientRect();
    const t = lo + ((hi - lo) * ((e.clientX - b.left) / b.width - 0.02)) / 0.96;
    let best = first;
    for (let i = first + 1; i <= last; i++)
      if (Math.abs(d.hour[i] - t) < Math.abs(d.hour[best] - t)) best = i;
    probe.value = best;
    showReading();
  };
}
function bounds(parent, name, unit, values, precision) {
  const [lo, mid, hi] = values;
  const q = add(parent, "div", null, "q");
  const title = add(q, "div", null, "pair");
  add(title, "span", name);
  add(title, "strong", fixed(mid, precision) + " " + unit);
  const line = add(q, "div", null, "barline");
  line.setAttribute("aria-hidden", "true");
  for (const v of [0, 100, hi === lo ? 50 : ((mid - lo) / (hi - lo)) * 100])
    add(line, "i").style.left = v + "%";
  pair(q, fixed(lo, precision), fixed(hi, precision), "small");
}
function detail() {
  const host = $("detail");
  host.replaceChildren();
  const para = (t) => add(host, "p", t, "meta"),
    sub = (t) => add(host, "h3", t);
  add(
    host,
    "div",
    label[arm] + " · " + (arm === "box" ? "template score" : "model logit"),
    "eyebrow",
  );
  if (!selected) {
    add(host, "h2", "No proposals");
    para(
      "No supported window cleared this detector’s threshold. Inspect the observation or compare the other detector. A non-detection cannot rule out a transit.",
    );
    return;
  }
  const p = selected;
  add(host, "h2", "JD " + fixed(p.center, 6));
  para(fixed(p.hours) + " h window · score " + fixed(p.score));
  if (arm === "box") {
    para(
      "The box scan is a timing comparison. Select Sequence to inspect the nearest learned proposal, if available.",
    );
    return;
  }
  const fit = p.estimate;
  if (fit) {
    sub("Rapid estimates");
    bounds(
      host,
      "Centre offset",
      "min",
      fit.center.map((x) => (x - p.center) * 1440),
      1,
    );
    bounds(host, "Total duration", "h", fit.hours, 2);
    bounds(host, "Depth", "ppm", fit.depth_ppm, 1);
    para(
      "Each line has its own scale. The dot marks the median. The calibration target is 90% joint coverage. An independent disk trial with the default seed reached only 82% on supported matches.",
    );
    add(host, "button", "Inspect joint samples").onclick = () => samples(fit);
  } else {
    sub("Rapid estimates withheld");
    para(p.flags.join(" · "));
  }
  if (p.physical) {
    const check = p.physical,
      b = check.best;
    sub("Projected disk check");
    if (!b) {
      para(check.reason);
      return;
    }
    para(
      (b.grazing ? "Grazing" : "Full crossing") +
        " · radius ratio " +
        fixed(b.k) +
        " · impact " +
        fixed(b.impact, 2),
    );
    para(
      "JD " +
        fixed(b.center, 6) +
        " · " +
        fixed(b.hours, 2) +
        " h · " +
        fixed(b.depth_ppm, 0) +
        " ppm",
    );
    para(
      "Improvement over a line Δχ² " +
        fixed(check.delta_chi2, 1) +
        " · opposite geometry costs " +
        fixed(check.alternative.chi2 - b.chi2, 1),
    );
    if (check.delta_chi2 <= 0)
      para("A straight baseline fits at least as well.");
    if (b.boundary) para("Grid boundary reached. Widen the physical search.");
    para(
      "Fixed limb law and undiluted light. Check the host and clock separately.",
    );
  }
}
function select(key, ev, button) {
  const labelToRestore = button?.getAttribute("aria-label");
  arm = key;
  selected = ev;
  $("arm").value = arm;
  const menu = $("event"),
    events = ordered(arm);
  menu.replaceChildren();
  events.forEach((e, i) =>
    menu.add(new Option(i + 1 + " · JD " + fixed(e.center, 6), i)),
  );
  if (!events.length) menu.add(new Option("No proposals", ""));
  menu.disabled = $("zoom").disabled = !events.length;
  if (ev) menu.value = events.indexOf(ev);
  const m = d.methods[arm];
  put(
    "status",
    label[arm] +
      " · " +
      m.evaluated.toLocaleString() +
      " supported windows · threshold " +
      fixed(m.threshold) +
      (m.truncated ? " · only the highest 32 shown" : ""),
  );
  lanes();
  plot();
  detail();
  if (button) {
    const track = $("lanes").children[arm === "box" ? 1 : 0];
    const target = labelToRestore
      ? track.querySelectorAll(".mark")[events.indexOf(ev)]
      : track.querySelector("button");
    target.focus({ preventScroll: true });
  }
}
function modal(title) {
  put("dialogTitle", title);
  const box = $("notes");
  box.replaceChildren();
  $("panel").showModal();
  $("panel").scrollTop = 0;
  return box;
}
function samples(fit) {
  const host = modal("Joint samples");
  add(
    host,
    "p",
    "Each point retains one simulated combination of duration and depth. Centre offsets are measured from the proposal.",
    "meta",
  );
  const a = fit.draws.map((x) => x[1]),
    b = fit.draws.map((x) => x[2]);
  const coord = (x, arr) =>
    (x - Math.min(...arr)) /
    Math.max(1e-10, Math.max(...arr) - Math.min(...arr));
  const graph = svg(host, "svg", {
    role: "img",
    "aria-label":
      "Duration increases to the right, depth increases upward. Values follow below.",
  });
  fit.draws.forEach((r, i) =>
    svg(graph, "circle", {
      cx: 6 + 88 * coord(a[i], a) + "%",
      cy: 94 - 88 * coord(b[i], b) + "%",
      r: 3,
      fill: "var(--data)",
    }),
  );
  add(host, "p", "Duration → · Depth ↑", "meta");
  add(host, "h3", fit.draws.length + " correlated draws");
  for (const [time, width, depth] of fit.draws)
    add(
      host,
      "p",
      fixed((time - selected.center) * 1440, 1) +
        " min · " +
        fixed(width, 2) +
        " h · " +
        fixed(depth, 0) +
        " ppm",
      "mono",
    );
}
$("guide").onclick = () => {
  const box = modal("Method & source");
  const note = (t) => add(box, "p", t),
    heading = (t) => add(box, "h3", t);
  heading("Unfolded measurements");
  note(d.info.source);
  note(
    d.info.id +
      " · JD TDB · " +
      d.info.count +
      " exposures · noise " +
      fixed(d.noise * 1e6, 1) +
      " ppm",
  );
  heading("Two separate searches");
  note(
    "Both scan six window widths around observed times. The sequence model learns shared filters over time bins and coverage. The box score compares a dip to its two wings. Scores use different scales. Each threshold comes from maxima on 100 simulated quiet series. Longer observations offer more chances for false alarms.",
  );
  note(
    "Choose a mark or use the time menu. Switching detectors selects the nearest available proposal. Check its date because it can be a different dip. Tap the plot or use arrow keys on the exposure slider.",
  );
  heading("What the intervals mean");
  note(
    "A trapezoid fit and 32 nearby simulations provide correlated errors. Separate calibration on " +
      d.training.calibration +
      " detected examples targets simultaneous coverage. Intervals depend on detection and simulator assumptions. No probability of a planet is implied.",
  );
  note(
    "The disk check tests constant projected speed with fixed limb darkening and no dilution. It compares a discrete geometry grid with a linear baseline. It cannot uniquely determine orbital parameters.",
  );
  heading("Provenance");
  note("Training seed " + d.seed);
  note("Model " + d.model);
  note("Observation " + d.info.sample);
};
$("close").onclick = () => $("panel").close();
$("theme").onchange = () => {
  const root = document.documentElement;
  root.classList.add("still");
  root.dataset.theme = $("theme").value;
  requestAnimationFrame(() =>
    requestAnimationFrame(() => root.classList.remove("still")),
  );
};
$("probe").oninput = showReading;
$("zoom").onchange = plot;
$("arm").onchange = () =>
  select($("arm").value, nearest(ordered($("arm").value), selected?.hour ?? 0));
$("event").onchange = () => select(arm, ordered(arm)[Number($("event").value)]);
put("target", d.info.target);
put("source", d.info.source);
put(
  "span",
  d.info.count.toLocaleString() +
    " exposures · " +
    fixed(end / 24, 2) +
    " days",
);
for (const h of [0, end / 2, end])
  add($("axis"), "span", fixed(h / 24, 2) + " d");
$("reset").onclick = () => {
  current = undefined;
  $("zoom").selectedIndex = 0;
  select("sequence", d.methods.sequence.events[0] ?? null);
};
$("reset").onclick();
