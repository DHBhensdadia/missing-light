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
