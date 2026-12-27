// Coordinates always come from the saved scientific result. Keep the same
// source row selected when moving between absolute time, phase and residuals.
function signalPlots(ui) {
  const { block, field, group, shorten, chart } = ui;
  const fmt = (v, n = 3) =>
    v == null
      ? "—"
      : Number(v).toLocaleString("en-US", {
          maximumFractionDigits: n,
          useGrouping: false,
        });
  const pct = (v) => fmt(v * 100, 1) + "%";
  const key = (d, r) => d.sectors[r.sector].revision + "/" + r.row;
  function draw(parent, label, height) {
    const g = chart(parent, label, 820, height);
    const svg =
      parent.querySelector(".chartWindow:last-of-type svg") ||
      [...parent.querySelectorAll("svg")].at(-1);
    svg.classList.add("signalArt");
    const line = (x1, y1, x2, y2, cls = "guide") =>
      g("line", { x1, y1, x2, y2, class: cls });
    const text = (x, y, txt, a = "start", cls = "") =>
      g("text", { x, y, "text-anchor": a, class: cls }, String(txt));
    const dot = (x, y, r, cls = "datum") =>
      g("circle", { cx: x, cy: y, r, class: cls });
    const box = (x, y, w, h, cls) =>
      g("rect", { x, y, width: Math.max(w, 0.4), height: h, class: cls });
    const pick = (fn) => {
      svg.classList.add("pickable");
      svg.addEventListener("click", (e) => {
        const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(
          svg.getScreenCTM().inverse(),
        );
        fn(p.x, p.y);
      });
    };
    return { g, svg, line, text, dot, box, pick };
  }
  function span(values) {
    let lo = Infinity,
      hi = -Infinity;
    for (const v of values)
      if (Number.isFinite(v)) {
        lo = Math.min(lo, v);
        hi = Math.max(hi, v);
      }
    if (!Number.isFinite(lo)) return [0, 1];
    return lo === hi ? [lo - 1, hi + 1] : [lo, hi];
  }
  const scale =
    ([a, b], x, y) =>
    (v) =>
      x + ((v - a) / (b - a)) * (y - x);
  const nearest = (items, dist) =>
    items.reduce((a, b) => (dist(b) < dist(a) ? b : a));
  function track(parent, label, count, id, active, onChange) {
    const s = field(parent, id, label, String(active), "range");
    s.min = 0;
    s.max = Math.max(0, count - 1);
    s.step = 1;
    s.value = active;
    s.disabled = count <= 1;
    s.oninput = () => onChange(Number(s.value));
    return s;
  }
  function ledger(parent, d) {
    const detail = block(parent, "nativeReading");
    detail.setAttribute("aria-live", "polite");
    return (r, tag = "") => {
      detail.replaceChildren();
      if (!r) {
        detail.append(node("strong", tag || "No exposure in this interval."));
        return;
      }
      const s = d.sectors[r.sector];
      detail.append(
        node(
          "strong",
          (tag ? tag + " · " : "") + "Cadence " + r.cadence + " · row " + r.row,
        ),
        node("span", s.name + " / " + shorten(s.revision)),
        node(
          "div",
          "Native " + r.native + " · " + s.clock + " → " + r.jd + " JD TDB",
        ),
        node(
          "div",
          "Original " +
            r.native_flux +
            " · " +
            fmt(r.ppm, 2) +
            " ± " +
            fmt(r.sigma, 2) +
            " ppm · " +
            fmt(s.exposure_s, 6) +
            " s",
        ),
      );
    };
  }
  // The top track records exposure intervals, including gaps between separate visits.
  function visits(plot, d, y) {
    const x = scale([0, d.span || 1], 64, 795);
    plot.line(64, y, 795, y);
    const bands = [];
    for (const r of d.rows) {
      const w = d.sectors[r.sector].exposure_s / 172800;
      const a = x(r.day - w),
        b = x(r.day + w);
      const last = bands.at(-1);
      if (last && a - last[1] < 0.35) last[1] = b;
      else bands.push([a, b]);
    }
    for (const [a, b] of bands) plot.box(a, y - 3, b - a, 6, "observed");
    return x;
  }
  function cursor(plot, x, y) {
    const ring = plot.dot(0, 0, 7, "anchor");
    ring.setAttribute("visibility", "hidden");
    return (v, w) => {
      if (v == null || w == null) {
        ring.setAttribute("visibility", "hidden");
        return;
      }
      ring.setAttribute("cx", x(v));
      ring.setAttribute("cy", y(w));
      ring.setAttribute("visibility", "visible");
    };
  }
  // A single time axis owns measured integrations, fitted averages and residuals.
  function profile(parent, d, indices, center, width, fit, focus, id) {
    if (!indices.length) {
      parent.append(node("p", "No measured samples in this window."));
      return;
    }
    const rows = indices.map((i) => d.rows[i]),
      h = rows.map((r) => (r.day - center) * 24);
    const residual = fit?.residuals;
    const plot = draw(
      parent,
      "Relative flux in ppm by hours from trial centre. Bars span integrations." +
        (residual ? " Normalized residuals below." : ""),
      residual ? 337 : 246,
    );
    const { text, line, dot, box } = plot;
    const bound = Math.max(width * 2.04, ...h.map(Math.abs));
    const x = scale([-bound, bound], 65, 794);
    const [lo, hi] = span([...rows.map((r) => r.ppm), ...(fit?.model || [])]);
    const y = scale([lo, hi], 190, 43);
    const maxRes = residual ? Math.max(1, ...residual.map(Math.abs)) : 1;
    const yr = scale([-maxRes, maxRes], 318, 252);
    for (const at of [lo, (lo + hi) / 2, hi]) {
      line(65, y(at), 794, y(at));
      text(55, y(at) + 5, fmt(at, 0), "end");
    }
    text(65, 23, "Flux · ppm");
    text(794, 23, "Midpoint ± integration / 2", "end");
    const bands = [
      [-2, -1],
      [-0.3, 0.3],
      [1, 2],
    ];
    for (let i = 0; i < 3; i++) {
      const [a, b] = bands[i].map((v) => x(v * width));
      box(a, 33, b - a, 166, i === 1 ? "trialBand" : "sideBand");
      line(a, 33, b, 33, i === 1 ? "marker" : "baselineMark");
    }
    for (const at of [-bound, 0, bound])
      text(
        x(at),
        221,
        fmt(at, 2) + " h",
        at < 0 ? "start" : at > 0 ? "end" : "middle",
      );
    if (residual) {
      line(65, yr(0), 794, yr(0));
      text(65, 245, "Residuals · ±" + fmt(maxRes, 2) + " σ");
    }
    for (const c of fit?.contacts?.times || [])
      if (c) line(x(c.offset_h), 36, x(c.offset_h), 198, "contactMark");
    for (const [j, r] of rows.entries()) {
      const half = d.sectors[r.sector].exposure_s / 7200;
      line(x(h[j] - half), y(r.ppm), x(h[j] + half), y(r.ppm), "exposure");
      dot(x(h[j]), y(r.ppm), 2);
      if (residual) {
        line(
          x(h[j] - half),
          y(fit.model[j]),
          x(h[j] + half),
          y(fit.model[j]),
          "marker",
        );
        dot(x(h[j]), yr(residual[j]), 2.5, "residual");
      }
    }
    const move = cursor(plot, x, y),
      bottom = residual ? cursor(plot, x, yr) : null;
    const exact = ledger(parent, d);
    function choose(index) {
      const r = rows[index];
      move(h[index], r.ppm);
      if (bottom) bottom(h[index], residual[index]);
      focus.gap = null;
      focus.key = key(d, r);
      slider.value = index;
      slider.setAttribute("aria-valuetext", "Cadence " + r.cadence);
      exact(r, residual ? "Residual " + fmt(residual[index], 2) + " σ" : "");
    }
    let active = rows.findIndex((r) => key(d, r) === focus.key);
    if (active < 0) active = h.indexOf(nearest(h, Math.abs));
    const slider = track(
      parent,
      "Inspect exposure",
      rows.length,
      id,
      active,
      choose,
    );
    plot.pick((at) =>
      choose(h.indexOf(nearest(h, (v) => Math.abs(x(v) - at)))),
    );
    choose(active);
  }
  return {
    fmt,
    pct,
    key,
    draw,
    scale,
    span,
    track,
    ledger,
    visits,
    nearest,
    cursor,
    profile,
  };
}
