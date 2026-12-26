"use strict";
const $ = (id) => document.getElementById(id),
  val = (id) => $(id).value;
const d = JSON.parse($("data").textContent),
  blind = d.mode === "blind";
const cases = blind ? d.cards : d.rows.filter((r) => r.arm);
const pct = (x) => (x == null ? "—" : (100 * x).toFixed(1) + "%"),
  fmt = (x, n = 2) => (x == null ? "—" : x.toFixed(n));
const set = (id, value) => ($(id).textContent = value),
  show = (id, yes) => ($(id).hidden = !yes);
const listen = (id, fn) => ($(id).onclick = fn);
function node(tag, value = "") {
  const n = document.createElement(tag);
  n.textContent = value;
  return n;
}
function options(id, items) {
  $(id).replaceChildren(...items.map(([key, v]) => new Option(v, key)));
}
function facts(id, items) {
  $(id).replaceChildren(
    ...items.map(([k, v]) => {
      const row = node("div");
      row.append(node("dt", k), node("dd", v));
      return row;
    }),
  );
}
function table(id, title, columns, rows, diag = false) {
  const t = node("table");
  t.createCaption().textContent = title;
  const head = t.createTHead().insertRow();
  columns.forEach((k) => head.append(node("th", k)));
  const body = t.createTBody();
  rows.forEach((row, j) => {
    const tr = body.insertRow();
    row.forEach((x, i) => {
      const cell = node(i ? "td" : "th", x);
      if (diag && i === j + 1) cell.className = "diagonal";
      tr.append(cell);
    });
  });
  $(id).replaceChildren(t);
}
const votes = [...document.querySelectorAll("input[name=verdict]")];
const fresh = (c) => ({
  ticket: c.ticket,
  verdict: "",
  reason: "",
  confidence: "",
  access: "private",
  bin: 15,
  include: false,
});
let draft = blind ? cases.map(fresh) : [],
  index = 0,
  dirty = false;
function valid(a, c) {
  return (
    votes.some((v) => v.value === a.verdict) &&
    ["low", "medium", "high"].includes(a.confidence) &&
    ["team", "private", "public"].includes(a.access) &&
    Number.isInteger(a.bin) &&
    c.loss_ppm[a.bin] != null &&
    typeof a.reason === "string" &&
    a.reason.trim() !== "" &&
    a.reason.length <= 600 &&
    !/\p{C}|\p{Zl}|\p{Zp}|[^\S ]/u.test(a.reason)
  );
}
function active() {
  const c = cases[index];
  return blind ? c : c?.profile;
}
function mark(parent, tag, attrs, txt = "") {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  n.textContent = txt;
  parent.append(n);
  return n;
}
function trace() {
  const c = active();
  if (!c) return;
  const data = c.loss_ppm,
    vals = data.filter((x) => x != null),
    bin = Number(val("sample"));
  const lo = Math.min(-c.noise_ppm, ...vals) - c.noise_ppm,
    hi = Math.max(c.noise_ppm, ...vals) + c.noise_ppm;
  const x = (i) => 20 + 16 * i,
    y = (v) => 43 + (164 * (v - lo)) / (hi - lo);
  $("trace").replaceChildren();
  const svg = mark($("trace"), "svg", {
    viewBox: "0 0 520 250",
    role: "img",
    "aria-label":
      "Folded brightness loss. Vertical strokes show one bin noise. Missing measurements leave gaps.",
  });
  function line(x1, y1, x2, y2, stroke, width = 1, dash = "none") {
    mark(svg, "line", {
      x1,
      y1,
      x2,
      y2,
      stroke,
      "stroke-width": width,
      "stroke-dasharray": dash,
    });
  }
  function label(u, v, txt, color = "var(--dim)") {
    mark(
      svg,
      "text",
      { x: u, y: v, "text-anchor": "middle", style: "fill:" + color },
      txt,
    );
  }
  mark(svg, "rect", {
    x: x(10),
    y: 35,
    width: 160,
    height: 180,
    fill: "var(--plane)",
  });
  for (const i of [0, 5, 10, 15, 20, 25, 30]) {
    line(x(i), 35, x(i), 215, "var(--line)");
    label(x(i), 236, fmt((i - 15) / 10, 1));
  }
  line(20, y(0), 500, y(0), "var(--border)", 1, "4 4");
  let path = "",
    gap = true;
  data.forEach((v, i) => {
    if (v === null) {
      gap = true;
      label(x(i), 209, "×");
      return;
    }
    line(
      x(i),
      y(v - c.noise_ppm),
      x(i),
      y(v + c.noise_ppm),
      "var(--border)",
      1.3,
    );
    path += (gap ? "M" : "L") + x(i) + " " + y(v);
    gap = false;
    mark(svg, "circle", { cx: x(i), cy: y(v), r: 3.5, fill: "var(--data)" });
  });
  mark(svg, "path", {
    d: path,
    fill: "none",
    stroke: "var(--data)",
    "stroke-width": 1.7,
  });
  if (!blind) {
    const [a, b] = cases[index].pair.map((e) => e.body.bin);
    for (const i of new Set([a, b])) {
      label(x(i), 21, a === b ? "A+B" : i === a ? "A" : "B", "var(--ink)");
      line(x(i), 28, x(i), 215, "var(--dim)", 1, "3 3");
    }
  }
  line(x(bin), 32, x(bin), 218, "var(--accent)", 2);
  if (data[bin] != null)
    mark(svg, "circle", {
      cx: x(bin),
      cy: y(data[bin]),
      r: 6.2,
      fill: "var(--base)",
      stroke: "var(--accent)",
      "stroke-width": 2.4,
    });
  const reading =
    bin +
    " · " +
    fmt((bin - 15) / 10, 1) +
    " durations · " +
    (data[bin] === null ? "missing" : fmt(data[bin], 1) + " ppm");
  set("reading", reading);
  $("sample").setAttribute("aria-valuetext", reading);
  set(
    "position",
    "Measured range " +
      fmt(Math.min(...vals), 1) +
      " to " +
      fmt(Math.max(...vals), 1) +
      " ppm. Shaded span · one supplied duration. Strokes · ±" +
      fmt(c.noise_ppm, 1) +
      " ppm. Gaps carry ×.",
  );
  svg.onclick = (e) => {
    const rect = svg.getBoundingClientRect();
    $("sample").value = Math.round(
      (((e.clientX - rect.left) / rect.width) * 520 - 20) / 16,
    );
    move();
  };
}
function rail() {
  $("rail").style.gap = $("case").length > 80 ? "0" : "2px";
  const displayed = [...$("case").options].map((o) => Number(o.value));
  const ready = (i) => (blind ? draft[i].include : cases[i].returned === 2);
  $("rail").replaceChildren(
    ...displayed.map((i) => {
      const m = node("i");
      m.className = i === index ? "active" : ready(i) ? "done" : "";
      return m;
    }),
  );
  set(
    "progress",
    displayed.filter(ready).length +
      " / " +
      displayed.length +
      (blind ? " included" : " paired"),
  );
}
function update() {
  if (!blind) return;
  const a = draft[index],
    enabled = valid(a, cases[index]);
  $("include").disabled = !enabled;
  $("include").checked = a.include;
  set(
    "help",
    !enabled
      ? "Choose a verdict, confidence and measured bin. Give a single-line reason."
      : a.include
        ? "Included. Editing this answer will remove it from the return."
        : "Check the box when the answer is ready.",
  );
  $("case").options[index].text =
    "Profile " + (index + 1) + (a.include ? " · included" : "");
  rail();
}
function edit() {
  const a = draft[index];
  Object.assign(a, {
    reason: val("reason"),
    bin: Number(val("sample")),
    confidence: val("confidence"),
    verdict: votes.find((v) => v.checked)?.value || "",
    access: val("access"),
    include: false,
  });
  dirty = true;
  set("message", "Unsaved changes in this tab.");
  update();
}
function move() {
  trace();
  if (blind) edit();
}
function locked(c) {
  const fit = c.signals.fit;
  set(
    "verdict",
    c.disputed ? "Independent verdicts differ" : "Independent verdicts agree",
  );
  facts("metrics", [
    [
      "Period / duration",
      fmt(c.profile.period_days, 4) + " d / " + fmt(c.profile.hours) + " h",
    ],
    ["Fit / threshold", fmt(fit.score) + " / " + fmt(d.source.threshold)],
    ["Depth", fmt(fit.depth_ppm, 1) + " ± " + fmt(fit.error_ppm, 1) + " ppm"],
    ["External forecast", pct(c.probability)],
    ["Earlier review", c.earlier],
    ["Catalogue host", c.catalogue.host],
    ["Host light fraction", pct(c.catalogue.fraction)],
    ["Reference", c.truth || "Unavailable"],
    [
      "Selection",
      c.arm === "random"
        ? "Random draw"
        : "Rank " + c.rank + " · priority " + fmt(c.signals.priority, 3),
    ],
    [
      "Ambiguity / scarcity",
      fmt(c.signals.ambiguity) + " / " + fmt(c.signals.scarcity),
    ],
    [
      "Model conflict",
      c.probability == null ? "Unavailable" : c.signals.conflict ? "Yes" : "No",
    ],
    [
      "Effort / deadline",
      2 * c.request.minutes + " min · " + (c.request.deadline || "None"),
    ],
    ["Value / urgency", c.request.value + " / " + fmt(c.signals.urgency)],
    ["Input permission", c.request.access],
  ]);
  const list = $("notesList");
  list.replaceChildren();
  for (const [i, e] of [...c.pair, ...c.history].entries()) {
    const a = e.body,
      section = node("article");
    const prefix = i < 2 ? "AB"[i] : e.kind;
    section.append(
      node("h3", prefix + " · " + e.author + " · " + (a.verdict || a.method)),
    );
    const meta = node(
      "p",
      (a.confidence ? "Confidence " + a.confidence + " · " : "") +
        a.access +
        " · " +
        e.recorded.slice(0, 10),
    );
    meta.className = "meta";
    section.append(meta, node("p", a.reason));
    if (a.fit)
      section.append(
        node(
          "p",
          "Alternate depth " +
            fmt(a.fit.depth_ppm, 1) +
            " ± " +
            fmt(a.fit.error_ppm, 1) +
            " ppm · excluded bins " +
            (a.mask.join(", ") || "none"),
        ),
      );
    const btn = node(
      "button",
      "Inspect bin " +
        a.bin +
        " · " +
        fmt(c.profile.loss_ppm[a.bin], 1) +
        " ppm",
    );
    btn.onclick = () => {
      $("sample").value = a.bin;
      trace();
      $("sample").focus();
    };
    section.append(btn);
    list.append(section);
  }
  set(
    "resolution",
    c.history.some((e) => e.kind === "adjudication")
      ? "The adjudication is separate. Original verdicts remain in the agreement counts."
      : c.disputed
        ? "Open disagreement. Adjudication requires a separate author and reason."
        : "No adjudication recorded.",
  );
}
function inspect() {
  index = $("case").selectedIndex < 0 ? -1 : Number(val("case"));
  const c = cases[index];
  const complete = blind || c?.returned === 2;
  $("prev").disabled = $("case").selectedIndex <= 0;
  $("next").disabled = $("case").selectedIndex >= $("case").length - 1;
  show("pending", !complete);
  show("study", complete);
  rail();
  if (!complete) {
    set(
      "pending",
      c
        ? c.id +
            " · " +
            c.arm +
            " · " +
            c.returned +
            " / 2 received. Verdicts and automated evidence remain sealed. " +
            2 * c.request.minutes +
            " planned minutes."
        : "No cases in this selection.",
    );
    return;
  }
  if (blind) {
    const a = draft[index];
    $("sample").value = a.bin;
    votes.forEach((v) => (v.checked = v.value === a.verdict));
    $("confidence").value = a.confidence;
    $("access").value = a.access;
    $("reason").value = a.reason;
    update();
  } else {
    $("sample").value = c.pair[0].body.bin;
    locked(c);
    set("topic", c.target + " · " + c.arm);
  }
  const f = active();
  set(
    "context",
    "Period " +
      fmt(f.period_days, 4) +
      " d · duration " +
      fmt(f.hours) +
      " h · " +
      fmt(f.cadence, 0) +
      " s exposures",
  );
  trace();
}
function filter() {
  const test = val("filter");
  const opts = cases.flatMap((c, i) =>
    blind
      ? [[i, "Profile " + (i + 1)]]
      : test === "all" ||
          c.arm === test ||
          (test === "pending" && c.returned < 2) ||
          (test === "disputed" && c.disputed)
        ? [[i, i + 1 + " · " + c.id + " · " + c.arm]]
        : [],
  );
  options("case", opts);
  if (blind)
    draft.forEach((a, i) => {
      if (a.include) $("case").options[i].text += " · included";
    });
  $("case").disabled = !opts.length;
  inspect();
}
function saveFile(value, filename) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(value)], { type: "application/json" }),
  );
  const a = node("a");
  a.href = url;
  a.download = filename;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function saveDraft() {
  saveFile(
    {
      mode: "draft",
      batch: d.batch,
      check: d.check,
      reviewer: d.reviewer,
      draft,
    },
    "draft-" + d.batch + ".json",
  );
  set(
    "message",
    "Private draft download requested. Keep this file on your device.",
  );
  dirty = false;
}
async function resume() {
  const file = $("file").files[0];
  if (!file) return;
  try {
    if (file.size > 4194304) throw Error();
    const p = JSON.parse(await file.text());
    if (
      p.mode !== "draft" ||
      p.batch !== d.batch ||
      p.reviewer !== d.reviewer ||
      p.check !== d.check ||
      !Array.isArray(p.draft) ||
      p.draft.length !== cases.length ||
      p.draft.some(
        (a, i) =>
          !a ||
          a.ticket !== cases[i].ticket ||
          !["", "low", "medium", "high"].includes(a.confidence) ||
          !["", "candidate", "reject", "uncertain"].includes(a.verdict) ||
          !["private", "team", "public"].includes(a.access) ||
          typeof a.reason !== "string" ||
          a.reason.length > 600 ||
          !Number.isInteger(a.bin) ||
          a.bin < 0 ||
          a.bin > 30 ||
          typeof a.include !== "boolean" ||
          (a.include && !valid(a, cases[i])),
      )
    )
      throw Error();
    if (
      dirty &&
      !window.confirm(
        "Replace the unsaved work in this tab with the selected draft?",
      )
    )
      return;
    draft = p.draft;
    dirty = false;
    filter();
    set("message", "Draft restored. Check included answers before returning.");
  } catch {
    set(
      "message",
      "Cannot resume. Choose the private draft for this assignment.",
    );
  } finally {
    $("file").value = "";
  }
}
function showDialog(title, notes, download = false) {
  set("dialogTitle", title);
  $("notes").replaceChildren(...notes.map((t) => node("p", t)));
  show("download", download);
  $("panel").showModal();
}
function preview() {
  const answers = draft.flatMap((a, i) =>
    a.include && valid(a, cases[i])
      ? [
          {
            ticket: a.ticket,
            verdict: a.verdict,
            reason: a.reason.trim(),
            bin: a.bin,
            confidence: a.confidence,
            access: a.access,
          },
        ]
      : [],
  );
  if (!answers.length) {
    set("message", "Include at least one completed answer first.");
    return;
  }
  showDialog(
    answers.length === 1
      ? "Confirm 1 answer"
      : "Confirm " + answers.length + " answers",
    [
      "Only the listed answers go to the coordinator. Once imported they cannot be replaced. Save your private draft separately.",
      ...answers.map(
        (a) =>
          "Profile " +
          (cases.findIndex((c) => c.ticket === a.ticket) + 1) +
          " · " +
          a.verdict +
          " · bin " +
          a.bin +
          " · " +
          a.confidence +
          " · " +
          a.access +
          " · " +
          a.reason,
      ),
    ],
    true,
  );
  listen("download", () => {
    saveFile(
      {
        mode: "return",
        reviewer: d.reviewer,
        batch: d.batch,
        check: d.check,
        answers,
      },
      "return-" + d.batch + ".json",
    );
    $("panel").close();
    set(
      "message",
      "Return download requested. Send only the return file to the coordinator.",
    );
  });
}

function response() {
  const arms = Object.entries(d.arms);
  for (const [name, s] of arms) {
    const track = node("div"),
      bar = node("span");
    bar.style.width = 100 * (s.response || 0) + "%";
    track.append(bar);
    $("bars").append(
      node(
        "p",
        name +
          " · " +
          s.paired +
          " of " +
          s.invited +
          " paired · " +
          pct(s.response),
      ),
      track,
    );
  }
  const comparisons = [
    ["One answer", (s) => s.one],
    ["No answers", (s) => s.neither],
    ["Minutes assigned", (s) => s.minutes],
    ["Both candidate", (s) => s.paired_candidates],
    ["Possible yield", (s) => s.candidate_bounds?.map(pct).join(" – ") || "—"],
    ["Either uncertain", (s) => s.uncertain],
    ["Model conflicts", (s) => s.model_conflicts],
    ["Agreement", (s) => pct(s.agreement.observed)],
    ["Cohen’s κ", (s) => fmt(s.agreement.kappa)],
    ["Disputes / h", (s) => fmt(s.disagreements_per_hour)],
  ];
  table(
    "rates",
    "Counts use paired returns unless stated.",
    ["Measure", "Random", "Targeted"],
    comparisons.map(([key, get]) => [key, ...arms.map(([, s]) => get(s))]),
  );
  const a = d.agreement;
  table(
    "matrix",
    d.plan.reviewers[0] + " in rows · " + d.plan.reviewers[1] + " in columns",
    ["Verdict", ...a.labels],
    a.labels.map((k, i) => [k, ...a.counts[i]]),
    true,
  );
  set(
    "agreement",
    a.same +
      " / " +
      a.n +
      " agree · " +
      pct(a.observed) +
      " observed · " +
      pct(a.chance) +
      " by chance · Cohen’s κ " +
      (a.kappa == null ? "undefined" : fmt(a.kappa, 3)),
  );
  set(
    "limits",
    "The random draw covered " +
      pct(d.allocation.random_fraction) +
      " of eligible cases before targeting. Yield bounds count missing pairs first as no joint candidates, then as all joint candidates. They describe invitations only. Selective response can bias either sample.",
  );
  $("arm").onchange = mix;
  mix();
}
function mix() {
  const s = d.arms[val("arm")];
  table(
    "mix",
    "Share of each group by observing conditions",
    ["Regime", "Eligible", "Invited", "Paired"],
    Object.entries(s.regimes).map(([k, v]) => [
      k,
      pct(v.eligible_share),
      pct(v.invited_share),
      pct(v.paired_share),
    ]),
  );
  set(
    "fraction",
    Object.entries(s.regimes)
      .map(([k, v]) => k + " " + v.paired + "/" + v.invited)
      .join(" · ") +
      " paired per invited. Faint starts at magnitude 12 and crowded at 20% contamination.",
  );
}
function outside() {
  const excluded = d.rows.filter((r) => r.excluded === val("why"));
  options(
    "unseen",
    excluded.map((r, i) => [i, r.id]),
  );
  $("why").disabled = $("unseen").disabled = !excluded.length;
  $("unseen").onchange = () => {
    const r = excluded[Number(val("unseen"))];
    if (!r) {
      set("absent", "Every case was assigned.");
      return;
    }
    set("absent", r.id + " · " + r.excluded + " · outside both samples.");
    facts("detailsOutside", [
      ["Product", r.product],
      ["Regime", r.regime],
      ["Paired cost", 2 * r.request.minutes + " min"],
      ["Priority rank", r.rank ?? "—"],
      ["Value", r.request.value],
      ["Input permission", r.request.access],
      ["Deadline", r.request.deadline || "None"],
    ]);
  };
  $("unseen").onchange();
}
const sections = { queue: "cases", bias: "response", excluded: "outside" };
function navigate(key) {
  for (const [k, s] of Object.entries(sections)) {
    show(s, k === key);
    $(k).setAttribute("aria-pressed", String(k === key));
  }
}
for (const id of ["form", "transfer"]) show(id, blind);
for (const id of ["paired", "support", "filterLabel", "nav"]) show(id, !blind);
const method = [
  "The horizontal scale is time in supplied durations from the predicted centre. Positive loss runs down. The dashed horizontal guide marks zero. Strokes show the supplied bin noise, which may be correlated.",
  "Choose a measured bin to anchor the interpretation. A folded dip alone cannot identify a planet. Use uncertain for inconclusive evidence.",
];
if (blind) {
  set("stage", "Individual assessment · " + d.reviewer);
  set(
    "subtitle",
    "Inspect each folded signal in isolation. Record a reason before moving on. You can return a subset.",
  );
  set(
    "footer",
    "Assignment " +
      d.batch +
      " · Keep drafts private. Only send your return file.",
  );
  method.push(
    "This form contains a shuffled subset of profile measurements. Keep the file with the designated reviewer. Work independently until the coordinator has both answers.",
    "Assignment check · " + d.check,
  );
  $("form").onsubmit = (e) => e.preventDefault();
  for (const input of [...votes, $("confidence"), $("access")])
    input.onchange = edit;
  $("reason").oninput = edit;
  $("include").onchange = () => {
    draft[index].include = $("include").checked;
    dirty = true;
    update();
    set("message", "Unsaved changes in this tab.");
  };
  listen("draft", saveDraft);
  listen("load", () => $("file").click());
  $("file").onchange = resume;
  listen("send", preview);
  window.addEventListener("beforeunload", (e) => {
    if (dirty) {
      e.preventDefault();
      e.returnValue = true;
    }
  });
} else {
  const { plan: p, allocation: a, source: s } = d;
  set("stage", "Private coordinator · " + s.kind + " · " + s.date);
  set("title", "Paired signal review");
  set(
    "subtitle",
    s.name +
      " · " +
      a.eligible +
      " eligible · " +
      a.order.length +
      " / " +
      p.limit +
      " places · " +
      a.minutes +
      " / " +
      p.minutes +
      " assigned minutes",
  );
  set(
    "footer",
    "Private snapshot · plan date " +
      p.as_of +
      " · Rebuild the report after each import.",
  );
  method.push(
    "Allocation order is frozen. A and B follow the planned reviewer order. Select a note to inspect its bin. Pending cases withhold judgements and model output.",
    "Seed " +
      p.seed +
      " · " +
      p.random +
      " uniformly sampled first. Targets rank by model conflict, ambiguity, rarity, urgency and value per paired minute. Filters apply only to targets.",
    "Products · " +
      (p.products.join(", ") || "all") +
      " · due by " +
      (p.due_by || "any date") +
      " · minimum value " +
      p.minimum_value +
      " · minimum ambiguity " +
      p.min_ambiguity,
    "Fit · " +
      s.method +
      " · threshold " +
      s.threshold +
      " · release SHA-256 " +
      s.sha256,
    "Campaign · " + d.campaign,
  );
  options("filter", [
    ["all", "All allocated"],
    ["pending", "Awaiting pair"],
    ["disputed", "Disagreements"],
    ["random", "Random"],
    ["targeted", "Targeted"],
  ]);
  $("filter").onchange = filter;
  for (const key of Object.keys(sections)) listen(key, () => navigate(key));
  options(
    "why",
    Object.entries(d.excluded).map(([k, v]) => [k, k + " · " + v]),
  );
  $("why").onchange = outside;
  response();
  outside();
  navigate("queue");
}
$("theme").onchange = () => {
  const root = document.documentElement;
  root.classList.add("still");
  root.dataset.theme = val("theme");
  requestAnimationFrame(() =>
    requestAnimationFrame(() => root.classList.remove("still")),
  );
};
listen("guide", () => showDialog("Method & source", method));
listen("dismiss", () => $("panel").close());
$("case").onchange = inspect;
for (const [id, step] of [
  ["prev", -1],
  ["next", 1],
])
  listen(id, () => {
    $("case").selectedIndex += step;
    inspect();
  });
$("sample").oninput = move;
listen("reset", () => {
  if (!blind) {
    $("filter").value = "all";
    $("arm").value = "random";
    mix();
    $("why").selectedIndex = 0;
    outside();
    navigate("queue");
  }
  filter();
});
filter();
