"""Compare local depths at a fixed clock without selecting individual detections."""

import math

import numpy as np

from .activity import Vector
from .contact_fit import profile
from .evidence import Document
from .physical_events import Event


def template(t: Vector, exposure: Vector, width: float, flat: float) -> Vector:
    return profile(t, exposure, np.array([0.0, width, flat, 0.0]))[0]


def _fixed(event: Event) -> Vector:
    return event.t + float(event.info["offset_min"]) / 60


def _estimate(event: Event, width: float, flat: float) -> tuple[float, float]:
    x = template(_fixed(event), event.exp, width, flat)
    a = event.project(x * event.root)
    return -float(a @ (event.root * event.y)), float(a @ a)


def _pooled(rows: list[Document]) -> Document | None:
    if not rows:
        return None
    w = np.array([r["sigma"] ** -2 for r in rows])
    d = np.array([r["depth"] for r in rows])
    depth = float(np.average(d, weights=w))
    sigma = float(w.sum() ** -0.5)
    chi = float(w @ (d - depth) ** 2)
    return dict(
        count=len(rows),
        depth=depth,
        sigma=sigma,
        score=depth / sigma,
        scatter_chi2=chi,
        inflated_sigma=sigma * math.sqrt(max(1, chi / max(1, len(rows) - 1))),
    )


def _parity(rows: list[Document], period: float) -> Document:
    even, odd = [_pooled([r for r in rows if r["cycle"] % 2 == p]) for p in (0, 1)]
    unstable = [r["cycle"] for r in rows if r["cycle_range"] != [r["cycle"]] * 2]
    out = dict(
        period_days=2 * period,
        even=even,
        odd=odd,
        uncertain_cycles=unstable,
        difference=None,
        sigma=None,
        z=None,
    )
    if not unstable and even and odd:
        d = even["depth"] - odd["depth"]
        s = math.hypot(even["inflated_sigma"], odd["inflated_sigma"])
        out.update(difference=d, sigma=s, z=d / s)
    return out


def _omit(rows: list[Document], key: str, value: int, all_rows: Document) -> Document:
    kept = _pooled([r for r in rows if r[key] != value])
    removed = _pooled([r for r in rows if r[key] == value])
    assert removed
    out: Document = dict(
        group=value,
        removed=removed,
        retained=kept,
        expected_score=None,
        contrast_z=None,
        weight=(all_rows["sigma"] / removed["sigma"]) ** 2,
    )
    if kept:
        out.update(
            expected_score=all_rows["depth"] / kept["sigma"],
            contrast_z=(removed["depth"] - kept["depth"])
            / math.hypot(removed["sigma"], kept["sigma"]),
        )
    return out


def measure(
    events: list[Event], width: float, period: float, error: float, rotation: float | None
) -> Document:
    rows: list[Document] = []
    out: Document = dict(
        visits=rows,
        shapes=[],
        pooled=None,
        parity=_parity([], period),
        drop_visit=[],
        drop_sector=[],
    )
    if not events:
        return out
    for scale in (0.85, 1.0, 1.15):
        for flat in (0.0, 0.2, 0.4, 0.6, 0.8, 0.95):
            h = scale * width
            estimates = [_estimate(e, h, flat) for e in events]
            if any(energy <= 0 for _, energy in estimates):
                continue
            xy, xx = np.sum(estimates, axis=0)
            out["shapes"].append(
                dict(
                    hours=h,
                    flat=flat,
                    ingress=(1 - flat) / 2,
                    depth=float(xy / xx),
                    gain=float(max(0, xy) ** 2 / xx),
                )
            )
    if not out["shapes"]:
        return out
    best = max(out["shapes"], key=lambda r: r["gain"])
    h, f = best["hours"], best["flat"]
    for e in events:
        t = _fixed(e)
        xy, xx = _estimate(e, h, f)
        depth = xy / xx
        x = template(t, e.exp, h, f)
        residual = e.project((e.y + depth * x) * e.root)
        # Most positive interior three-sample residual. Descriptive, selected over time.
        inside = np.flatnonzero(x > 0.25)
        bumps = [(float(np.sum(residual[i - 1 : i + 2]) / math.sqrt(3)), i) for i in inside[1:-1]]
        bump, idx = max(bumps, default=(None, None))
        c = e.info["cycle"]
        # The reference epoch stays fixed. A tie at the half-cycle boundary is ambiguous.
        a, b = sorted(c * period / p for p in (period - 3 * error, period + 3 * error))
        rows.append(
            dict(
                cycle=c,
                cycle_range=[math.ceil(a - 0.5), math.floor(b + 0.5)],
                sector=e.info["sector"],
                rows=e.info["rows"],
                rotation_phase=(c * period / rotation) % 1 if rotation else None,
                double_phase=(c % 2) / 2,
                depth=depth,
                sigma=xx**-0.5,
                timing_min=e.info["offset_min"] if e.info["status"] == "aligned" else None,
                bump=bump,
                bump_hour=float(t[idx]) if idx is not None else None,
                hours=t.tolist(),
                residual=residual.tolist(),
            )
        )
    total = _pooled(rows)
    assert total
    out.update(
        best=best,
        pooled=total,
        parity=_parity(rows, period),
        drop_visit=[_omit(rows, "cycle", r["cycle"], total) for r in rows],
        drop_sector=[_omit(rows, "sector", i, total) for i in sorted({r["sector"] for r in rows})],
    )
    return out
