"""Keep primary identity separate from the phase order of a pair of eclipses."""

from decimal import Decimal
from math import hypot, sqrt

import numpy as np

from .contact_diagnostics import noise
from .contact_events import estimate
from .contact_fit import Samples, fit, symmetric
from .evidence import Document
from .light_phase import DAY, Curve


def event(c: Curve, n: int, j: int, epoch: Decimal) -> Document:
    mid = (n + (c.phase if j else 0)) * c.period
    width = c.widths[j]
    index = np.flatnonzero(abs(c.t - mid) <= 1.35 * width)
    t = (c.t[index] - mid) * DAY
    y = c.y[index]
    dt = c.exp * DAY
    record: Document = dict(
        cycle=n,
        label="AB"[j],
        expected=format(epoch + Decimal(str(mid)), ".14f"),
        times=t.tolist(),
        ppm=y.tolist(),
        cadences=[c.cadences[k] for k in index],
        reason="Missing baseline or eclipse coverage",
    )
    if len(t) < 14:
        return record
    samples = Samples(t, np.full_like(t, dt), y, np.full_like(t, c.sigma), width * DAY)
    candidate = symmetric(samples)
    triangle = candidate.params[2] < 0.001
    if triangle:
        candidate = fit(samples, candidate.params, grazing=True)
    shift, total, flat, _ = candidate.params
    record["model"] = (y - candidate.residual * c.sigma).tolist()
    inside = abs(t - shift) + dt / 2 < total / 2
    if (
        min(sum(inside), sum(t + dt / 2 < shift - total / 2), sum(t - dt / 2 > shift + total / 2))
        < 3
    ):
        return record
    if (
        not candidate.converged
        or abs(shift) > 0.49 * samples.width
        or not 0.501 * samples.width < total < 1.649 * samples.width
        or flat > 0.979
    ):
        return dict(record, reason="Contact fit on a boundary")
    scale = noise(samples, candidate)
    measurement = estimate(candidate, scale["factor"])
    if measurement is None:
        return dict(record, reason="Unresolved contact uncertainty")
    depth, err, cov = measurement
    timing, duration = np.sqrt(np.diag(cov)[3:5])
    if not (5 * err < depth < 1e6 and timing < 0.25 * total and duration < 0.3 * total):
        return dict(record, reason="Weak or poorly resolved eclipse")
    return dict(
        record,
        reason=None,
        bjd_tdb=format(epoch + Decimal(str(mid + shift / DAY)), ".14f"),
        offset=[float(shift), float(timing)],
        duration=[float(total), float(duration)],
        depth=[depth, err],
        triangle=bool(triangle),
        noise=scale,
        reduced_chi2=candidate.chi / (len(t) - len(candidate.active) - 3),
    )


def combine(values: list[list[float]]) -> list[float] | None:
    if not values:
        return None
    y, s = np.asarray(values).T
    w = 1 / s**2
    mean = float(np.average(y, weights=w))
    factor = max(1.0, float(w @ ((y - mean) ** 2)) / max(len(y) - 1, 1))
    return [mean, sqrt(factor / w.sum())]


def track(c: Curve, epoch: Decimal) -> Document:
    first = int(np.ceil((c.t[0] - 1.35 * c.widths[1]) / c.period - c.phase))
    last = int(np.floor((c.t[-1] + 1.35 * c.widths[0]) / c.period))
    pairs = []
    depth_diffs = []
    for n in range(first, last + 1):
        a, b = [event(c, n, j, epoch) for j in range(2)]
        row: Document = dict(cycle=n, A=a, B=b, contrast=None, phase=None)
        if not a["reason"] and not b["reason"]:
            diff = a["depth"][0] - b["depth"][0]
            error = hypot(a["depth"][1], b["depth"][1])
            phase = c.phase + (b["offset"][0] - a["offset"][0]) / DAY / c.period
            row.update(
                contrast=[diff, error],
                phase=[phase, hypot(a["offset"][1], b["offset"][1]) / DAY / c.period],
            )
            depth_diffs.append(row["contrast"])
        pairs.append(row)
    contrast = combine(depth_diffs)
    verdict = "Need three complete pairs"
    deeper = None
    if contrast and len(depth_diffs) >= 3:
        avg, err = contrast
        if abs(avg) > 3 * err and all(avg * v > 0 for v, _ in depth_diffs):
            deeper = "A" if avg > 0 else "B"
            verdict = deeper + " consistently deeper"
        else:
            verdict = "Depth order uncertain"
    summaries = {}
    for label in ("A", "B"):
        rows = [r[label] for r in pairs if not r[label]["reason"]]
        summaries[label] = dict(
            count=len(rows),
            **{k: combine([v[k] for v in rows]) for k in ("depth", "duration", "offset")},
        )
    return dict(
        pairs=pairs,
        contrast=contrast,
        paired=len(depth_diffs),
        deeper=deeper,
        verdict=verdict,
        summary=summaries,
        phase=combine([r["phase"] for r in pairs if r["phase"]]),
    )
