"use strict";
const $ = (id) => document.getElementById(id),
  data = JSON.parse($("data").textContent),
  plan = data.plan,
  small = matchMedia("(max-width:600px)"),
  positions = new Map(),
  tabs = ["Occurrence", "Radii", ...(data.forecast ? ["Seasons"] : [])],
  names = [...plan.groups.map((g) => g.name), "Parent mixture"],
  samples = [...data.strata, data.population],
  period = plan.period_days,
  radius = plan.radius_earth,
  n = period.length - 1,
  m = radius.length - 1,
  metrics = [
    "Planets per 100 stars",
    "Effective stars",
    "Allocated detections",
  ];
let tab = tabs[0],
  group = 0,
  col = 0,
  row = plan.gap_index,
  metric = 0,
  season = 0,
  cohort = 0,
  sum = false;
/* @SERIES@ */
function menu(id, name, items, i, set) {
  const select = $(id);
  $(id === "mode" ? "assumptions" : "selection").hidden = !items.length;
  $(id + "Name").textContent = name;
  select.replaceChildren(...items.map((s, j) => new Option(s, j)));
  select.selectedIndex = i;
  select.onchange = () => {
    set(select.selectedIndex);
    render();
  };
}
function headline(label, value) {
  $("lead").textContent = label;
  $("verdict").textContent = value;
}

const num = (x) => Number(x.toPrecision(3)).toString(),
  band = (v, k = 1) =>
    v
      ? num(v[1] * k) + "  [" + num(v[0] * k) + " – " + num(v[2] * k) + "]"
      : "Withheld",
  edge = (x) => Number(x.toPrecision(5)),
  edges = (axis, i) => edge(axis[i]) + "–" + edge(axis[i + 1]),
  days = (i) => edges(period, i) + " d",
  size = (i) => edges(radius, i) + " R⊕",
  density = (s) => (sum ? s.marginal : s.profiles[col]),
  ordinal = (id, container) => {
    const target = $(id);
    target.focus({ preventScroll: true });
    if (container) {
      const box = container.getBoundingClientRect(),
        item = target.getBoundingClientRect();
      const fixed = container.querySelector(".legend").offsetWidth;
      if (item.left < box.left + fixed + 5 || item.right > box.right - 5)
        container.scrollLeft +=
          item.left - box.left - fixed - (box.width - fixed - item.width) / 2;
    }
  };
function intervalTrack(v, lo, hi) {
  const track = el("span", "", "track");
  track.setAttribute("aria-hidden", true);
  const pos = (x) => (100 * (x - lo)) / (hi - lo) + "%";
  if (lo < 0) track.classList.add("signed");
  if (v) {
    const range = el("span", "", "range"),
      dot = el("span", "", "dot");
    range.style.left = pos(v[0]);
    range.style.width = pos(v[2] - v[0] + lo);
    dot.style.left = pos(v[1]);
    track.append(range, dot);
  }
  return track;
}
function readCell(c) {
  return [c.rate?.map((x) => 100 * x), c.effective_stars, c.assigned][metric];
}
function matrix(a, s) {
  const outer = el("div", "", "atlas"),
    field = el("div", "", "cells");
  outer.id = "atlas";
  field.style.gridTemplateColumns =
    "minmax(5.6rem,auto) repeat(" + n + ",minmax(5.1rem,1fr))";
  const ceiling = Math.max(
    0,
    ...samples.flatMap((d) => d.cells.map((c) => readCell(c)?.[1] || 0)),
  );
  field.append(el("span", "Radius · R⊕", "legend"));
  for (let i = 0; i < n; i++) field.append(el("span", days(i), "legend"));
  for (let j = m - 1; j >= 0; j--) {
    field.append(el("span", edges(radius, j), "legend"));
    for (let i = 0; i < n; i++) {
      const v = readCell(s.cells[i * m + j]),
        active = j === row && i === col;
      const key = "cell-" + i + "-" + j,
        button = el("button", v ? num(v[1]) : "—", "tile");
      button.id = key;
      button.tabIndex = active ? 0 : -1;
      button.setAttribute("aria-pressed", active);
      button.setAttribute(
        "aria-label",
        [days(i), size(j), metrics[metric], band(v)].join(" · "),
      );
      if (v) {
        button.style.setProperty(
          "--amount",
          (ceiling ? (100 * v[1]) / ceiling : 0) + "%",
        );
      } else button.classList.add("empty");
      function choose(x, y) {
        if (x < 0 || x >= n || y < 0 || y >= m) return;
        const scroll = outer.scrollLeft;
        col = x;
        row = y;
        render();
        $("atlas").scrollLeft = scroll;
        ordinal("cell-" + x + "-" + y, $("atlas"));
      }
      button.onclick = () => choose(i, j);
      button.onkeydown = (e) => {
        const shift = {
          ArrowRight: [1, 0],
          ArrowLeft: [-1, 0],
          ArrowUp: [0, 1],
          ArrowDown: [0, -1],
        }[e.key];
        if (shift) {
          e.preventDefault();
          choose(i + shift[0], j + shift[1]);
        }
      };
      field.append(button);
    }
  }
  outer.append(field);
  a.append(
    outer,
    p(
      "Bar length shows the median on a shared scale from 0 to " +
        num(ceiling) +
        ". A dash marks unavailable evidence. Select a bin or move with arrow keys.",
      "graphNote",
    ),
  );
}
function occurrence() {
  const s = samples[group],
    g = plan.groups[group],
    idx = col * m + row,
    c = s.cells[idx],
    [a, b] = split(metrics[metric], size(row) + "  ·  " + days(col));
  menu("select", "Measure", g ? metrics : [], metric, (i) => (metric = i));
  const v = readCell(c);
  headline(
    "Selected median · " + metrics[metric].toLowerCase(),
    v ? num(v[1]) : "Withheld",
  );
  a.append(
    p(
      names[group] +
        " · " +
        (g
          ? g.searched.toLocaleString("en") +
            " of " +
            g.eligible.toLocaleString("en") +
            " stars searched"
          : "Standardized by eligible stars"),
    ),
  );
  matrix(a, s);
  b.append(
    p("Planets per 100 stars · central 95%"),
    p(band(c.rate, 100), "reading"),
  );
  if (c.reason) b.append(p(c.reason, "warn"));
  if (g) {
    const pair = g.recovery[idx];
    b.append(
      list([
        ["Primary host · weighted", num(c.primary)],
        ["Host mixture · weighted", num(c.hosts)],
        ["Allocated count", band(c.assigned)],
        ["Joint recoveries", pair ? pair.join(" / ") : "Untested"],
        ["Transit probability", band(c.geometry, 100) + " %"],
        [
          "Orientation",
          g.conditioning === "isotropic"
            ? "Included in injections"
            : "Applied once",
        ],
        ["Effective stars", band(c.effective_stars)],
      ]),
      p(
        "A zero count retains an upper tail. Uncertain hosts and sizes move objects between bins.",
      ),
    );
  } else {
    b.append(
      p(
        "Each group contributes its parent share in every draw. Missing calibration in any group withholds the mixture.",
      ),
    );
  }
  a.append(h("Same bin across samples"));
  samples.forEach((item, i) =>
    choice(
      a,
      "sample-" + i,
      i === group,
      names[i],
      band(item.cells[idx].rate, 100),
      i === plan.groups.length
        ? "Combined · per 100 stars"
        : pct(item.weight) + " of parent · per 100 stars",
      () => {
        group = i;
        metric = 0;
      },
    ),
  );
  links(b, "Radii");
  requestAnimationFrame(() => {
    const field = $("atlas");
    if (field && field.scrollLeft === 0 && col > 0) {
      const tile = $("cell-" + col + "-" + row);
      if (
        tile &&
        tile.getBoundingClientRect().right > field.getBoundingClientRect().right
      )
        field.scrollLeft =
          tile.offsetLeft - field.querySelector(".legend").offsetWidth - 12;
    }
  });
}
function score(root, name, v, note) {
  const line = el("div", "", "score");
  line.append(
    el("div", name, "label"),
    intervalTrack(v, -1, 1),
    el("div", band(v), "digits"),
    p(note, "graphNote"),
  );
  root.append(line);
}
function radii() {
  const s = samples[group],
    profile = density(s),
    g = plan.groups[group],
    peak = Math.max(
      0,
      ...samples.flatMap((d) => density(d).density.map((v) => v?.[2] || 0)),
    ),
    [a, b] = split("Radius profile", "Could selection make this dip?");
  menu(
    "select",
    "Period",
    [...period.slice(0, -1).map((_, i) => days(i)), "All periods"],
    sum ? n : col,
    (i) => {
      sum = i === n;
      if (!sum) col = i;
    },
  );
  headline(
    "Corrected contrast · " + size(plan.gap_index),
    profile.contrast ? num(profile.contrast[1]) : "Withheld",
  );
  a.append(
    p(names[group] + " · planets per star per unit ln R"),
    p(
      "Median and central 95% · 0 to " + num(peak) + " across samples",
      "graphNote",
    ),
  );
  for (let j = 0; j < m; j++) {
    const v = profile.density[j],
      btn = el("button", "", "strip");
    btn.id = "radius-" + j;
    btn.setAttribute("aria-pressed", row === j);
    btn.append(
      el("span", size(j)),
      intervalTrack(v, 0, peak),
      el("span", band(v), "digits"),
    );
    if (j === plan.gap_index) btn.firstChild.append(el("span", "  ◇", "model"));
    btn.onclick = () => {
      row = j;
      render();
      ordinal(btn.id);
    };
    a.append(btn);
  }
  a.append(
    h("Selected radius · " + size(row)),
    list(
      samples.map((sample, i) => [
        names[i],
        band(density(sample).density[row]),
      ]),
    ),
  );
  if (!sum) links(a, "Occurrence");
  else
    a.append(
      p(
        "Summed densities require every period. Choose a period to inspect the contributing bins.",
      ),
    );
  b.append(
    p(
      "◇ marks the preset bin. Contrast compares its density with the mean of its neighbours, divided by their sum. Positive values indicate a dip. The midpoint is zero.",
    ),
  );
  score(
    b,
    "After correction",
    profile.contrast,
    "−1 excess   ·   0 level   ·   +1 deficit",
  );
  if (!profile.contrast)
    b.append(
      p(
        "Contrast needs calibrated neighbours and at least 30 allocated detections across the three bins in each contributing group.",
        "warn",
      ),
    );
  const control = s.controls?.[col];
  if (!g || sum) {
    b.append(
      p(
        "Choose a stellar group and a single period for the forward experiment.",
        "warn",
      ),
    );
    return;
  }
  if (control.reason) {
    b.append(p(control.reason, "warn"));
    return;
  }
  b.append(
    h("Smooth population experiment"),
    p(
      "Primary contrast " +
        num(control.observed) +
        " from reliability-weighted counts. Each trial simulates " +
        control.conditioned_count +
        " detections. Fractions show how often the simulated dip was at least this strong.",
    ),
  );
  for (const stage of control.stages)
    score(
      b,
      stage.name,
      stage.contrast,
      stage.fraction === 0
        ? "0 of " + stage.used + " trials"
        : num(stage.fraction * 100) + "% of " + stage.used + " trials",
    );
  b.append(
    p(
      "Assumed ln R scatter " +
        num(g.error_log_sd) +
        " · " +
        pct(g.wrong_host) +
        " assigned a radius scaled by " +
        num(g.radius_factor) +
        ". These are sensitivity checks. They cannot establish a physical gap.",
      "graphNote",
    ),
  );
}
function seasons() {
  const f = plan.forecast,
    ext = f.extensions[season],
    summary = cohort ? data.forecast.cohort[cohort - 1] : data.forecast,
    prediction = summary.extensions[season],
    [a, b] = split("Observing calendar", "Paired yield");
  menu(
    "mode",
    "Visit",
    f.extensions.map((e) => e.name),
    season,
    (i) => (season = i),
  );
  menu(
    "select",
    "Cohort",
    [
      "All systems",
      ...f.cohort.map(
        (c, i) => i + 1 + " · " + c.group + " · " + c.period_days + " d",
      ),
    ],
    cohort,
    (i) => (cohort = i),
  );
  headline("Additional detections · median", num(prediction.gain[1]));
  const start = f.current[0].start,
    last = Math.max(...f.extensions.map((e) => e.blocks.at(-1).end));
  const axis = el("div", "", "bounds");
  axis.append(el("span", "Day " + start), el("span", "Day " + last));
  a.append(p("Shared calendar · gaps retain their duration"), axis);
  for (const [i, visit] of f.extensions.entries()) {
    const line = el("button", "", "visit");
    line.id = "visit-" + i;
    line.setAttribute("aria-pressed", i === season);
    const head = el("span", "", "read");
    head.append(
      el("span", visit.name),
      el("span", "+" + band(summary.extensions[i].gain), "digits"),
    );
    const rail = el("span", "", "track");
    for (const block of [...f.current, ...visit.blocks]) {
      const part = el("span", "", f.current.includes(block) ? "past" : "added");
      part.style.left = ((block.start - start) / (last - start)) * 100 + "%";
      part.style.width =
        ((block.end - block.start) / (last - start)) * 100 + "%";
      if (!block.duty) part.classList.add("empty");
      rail.append(part);
    }
    line.append(head, rail);
    line.onclick = () => {
      season = i;
      render();
      ordinal(line.id);
    };
    a.append(line);
  }
  a.append(
    p(
      "Thin bars mark the current survey. Thick bars mark the added time. Hatching marks lost visits. Values show paired gains and central 95% intervals.",
      "graphNote",
    ),
    h("Exposure ledger"),
  );
  for (const [label, blocks] of [
    ["Current", f.current],
    [ext.name, ext.blocks],
  ])
    a.append(
      list(
        blocks.map((x) => [
          label + " · " + x.start + "–" + x.end + " d",
          x.exposure_min +
            " / " +
            x.cadence_min +
            " min · " +
            pct(x.duty) +
            " · " +
            x.white_ppm +
            " ppm",
        ]),
      ),
    );
  a.append(
    p(
      "Exposure / cadence · independent duty · white noise per frame",
      "graphNote",
    ),
  );
  b.append(
    p(ext.name + " · simulated detections only"),
    p("+" + band(prediction.gain), "reading"),
    list([
      [
        "Systems",
        cohort
          ? f.cohort[cohort - 1].count
          : f.cohort.reduce((a, c) => a + c.count, 0),
      ],
      ["Transiting", band(summary.transiting)],
      ["Current", band(summary.current)],
      ["Extended", band(prediction.total)],
      ["Mean gain", num(prediction.mean_gain)],
      ["Trials with a gain", pct(prediction.any_gain)],
    ]),
    p(
      "The same stars, orientations, phases and initial observations enter both counts. The gain is taken before summarizing each pair.",
    ),
    p(
      "Requires " +
        f.min_events +
        " distinct events and S/N ≥ " +
        f.snr +
        ". Box transits with a shared activity floor per event. Aliases and pipeline losses can reduce real yield.",
      "warn",
    ),
    h("Synthetic systems"),
  );
  const rows = f.cohort.map((c, i) => [
    i + 1 + " · " + c.group + " × " + c.count,
    c.period_days +
      " d · " +
      c.radius_earth +
      " R⊕ · " +
      c.activity_ppm +
      " ppm",
  ]);
  b.append(
    list(cohort ? [rows[cohort - 1]] : rows),
    p("Period · size · activity per event", "graphNote"),
  );
}
function render() {
  Array.from($("tabs").children).forEach((btn, i) =>
    btn.setAttribute("aria-pressed", tab === tabs[i]),
  );
  if (tab === "Seasons") {
    seasons();
    return;
  }
  menu("mode", "Sample", names, group, (i) => {
    group = i;
    if (!plan.groups[group]) metric = 0;
  });
  if (tab === "Occurrence") occurrence();
  else radii();
}
document.title = plan.title + " · Survey populations";
$("title").textContent = plan.title;
$("stage").textContent =
  "Survey populations · " + plan.kind + " · experimental";
$("context").textContent =
  plan.candidates.length.toLocaleString("en") +
  " candidates · " +
  plan.draws +
  " draws · conditional 95% intervals";
for (const t of tabs) {
  const btn = el("button", t);
  btn.onclick = () => go(t);
  $("tabs").append(btn);
}
$("theme").onchange = () =>
  (document.documentElement.dataset.theme = $("theme").value);
$("reset").onclick = () => {
  group = col = metric = season = cohort = 0;
  row = plan.gap_index;
  sum = false;
  tab = tabs[0];
  $("origin").open = false;
  render();
};
$("receipts").append(
  list([
    ["Selection", plan.selection],
    ["Calibration", plan.calibration],
    ["Reliability", plan.reliability],
    ["Genuine count", band(data.allocation.genuine)],
    ["In grid", band(data.allocation.assigned)],
    ["Outside grid", band(data.allocation.outside)],
    ["Random seed", plan.seed],
  ]),
  p("Study SHA-256 · " + data.input_sha256, "small"),
  p(
    "Keep both files private. See result.json for assumptions, all bin summaries and simulated paired counts.",
  ),
);
render();
