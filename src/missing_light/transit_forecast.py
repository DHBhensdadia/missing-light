"""Freeze the training ephemeris before measuring a later observing visit."""

import math
from decimal import Decimal

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document
from .periodic_events import visibility
from .transit_fit import depth_at
from .transit_kernel import Series


def covariance(s: Series, fits: list[Document]) -> list[list[float]] | None:
    """Local conditional covariance for (depth, epoch, period) per signal."""
    columns: list[Vector] = []
    for fit in fits:
        columns.append(s.model(fit))
        for key in ("epoch", "period"):
            step = fit["hours"] / 24000
            if key == "period":
                step /= 1 + s.data.span / fit["period"]
            plus = s.model({**fit, key: fit[key] + step})
            minus = s.model({**fit, key: fit[key] - step})
            columns.append((plus - minus) * (fit["depth_ppm"] / (2 * step)))
    design = s.center(np.column_stack(columns)) * np.sqrt(s.weight)[:, None]
    scale = np.linalg.norm(design, axis=0)
    if np.min(scale) < 1e-12:
        return None
    scaled = design / scale
    if np.linalg.cond(scaled) > 1e6:
        return None
    result = np.linalg.inv(scaled.T @ scaled) / np.outer(scale, scale)
    return [[float(v) for v in row] for row in result]


def freeze(s: Series, result: Document) -> Document | None:
    signals = result["signals"]
    if not signals or signals[0]["score"] < 3 or signals[0]["cycles"] < 3:
        return None
    cov = covariance(s, signals)
    clocks = []
    for i, fit in enumerate(signals):
        k = i * 3 + 1
        timing = None if cov is None else [row[k : k + 2] for row in cov[k : k + 2]]
        clocks.append(
            dict(
                period=fit["period"],
                epoch=fit["epoch"],
                hours=fit["hours"],
                depth_ppm=fit["depth_ppm"],
                shape=fit["shape"],
                timing_cov=timing,
            )
        )
    return dict(
        version="linear-prediction/1",
        origin=s.data.origin,
        training=s.data.spec,
        sources=[v["source"] for v in s.data.sectors],
        target=s.data.target,
        span=s.data.span,
        status=result["status"],
        clocks=clocks,
    )


def timing_error(fit: Document, cycle: int) -> float | None:
    c = fit["timing_cov"]
    if c is None:
        return None
    return math.sqrt(max(0.0, c[0][0] + 2 * cycle * c[0][1] + cycle**2 * c[1][1]))


def _improvement(s: Series, values: Vector, model: Vector) -> float:
    prediction = s.center(model)
    return float(np.sum(s.weight * prediction * (2 * s.center(values) - prediction)))


def _score(s: Series, fit: Document, values: Vector, start_cycle: int) -> Document:
    x = s.model(fit)
    depth = fit["depth_ppm"]
    improvement = _improvement(s, values, x * depth)
    fixed = depth_at(s, x, values, np.ones(len(x), dtype=bool))
    # Timing diagnostic follows the predictive score. It never updates the clock.
    offsets = []
    for step in range(-20, 21):
        shift = step * fit["hours"] / 480
        model = s.model(dict(fit, epoch=fit["epoch"] + shift))
        offsets.append(dict(hours=shift * 24, delta_chi2=_improvement(s, values, model * depth)))
    best = max(offsets, key=lambda r: r["delta_chi2"])
    windows, _ = visibility(s.data, fit, np.ones(len(x), dtype=bool))
    events = []
    for r in windows:
        k = start_cycle + r["cycle"]
        events.append(
            dict(
                cycle=k,
                jd=r["jd"],
                status=r["status"],
                fraction=r["fraction"],
                sigma_days=timing_error(fit, k),
            )
        )
    observed = [r for r in events if r["status"] != "missed"]
    status = "insufficient coverage"
    if fixed and len(observed) and np.sum(x > 1e-5) >= 2:
        uncertain = any(
            r["sigma_days"] is None or 3 * r["sigma_days"] > fit["hours"] / 48 for r in observed
        )
        if uncertain:
            status = "timing uncertain"
        elif (
            best["delta_chi2"] >= 9
            and best["delta_chi2"] - improvement >= 9
            and abs(best["hours"]) >= 0.15 * fit["hours"]
        ):
            horizon = max(r["sigma_days"] for r in observed)
            status = "timing mismatch" if abs(best["hours"]) > 72 * horizon else "timing uncertain"
        elif improvement >= 9 and fixed["score"] >= 3:
            status = "supports prediction"
        elif improvement <= -9:
            status = "disfavours prediction"
        else:
            status = "inconclusive"
    return dict(
        status=status,
        events=events,
        fixed=fixed,
        delta_chi2=improvement,
        offset_scan=offsets,
        best_offset_hours=best["hours"] if fixed else None,
    )


def reveal(early: Series, late: Series, prediction: Document) -> Document:
    a, b = early.data, late.data
    if len(b.sectors) != 1 or b.sectors[0]["name"] in {v["name"] for v in a.sectors}:
        raise CaseError("Select one distinct later visit.")
    if (a.target, a.unit, a.sectors[0]["column"]) != (b.target, b.unit, b.sectors[0]["column"]):
        raise CaseError("Use the same target, unit and flux column.")
    if b.sectors[0]["start"] is None:
        return dict(status="no dated samples", signals=[], source=b.sectors[0]["source"])
    gap = float(Decimal(b.origin) - Decimal(a.origin))
    edge = (max(r["exposure_s"] for r in a.sectors) + b.sectors[0]["exposure_s"]) / 172800
    if gap - a.span < edge:
        raise CaseError("The withheld visit must follow all training exposures.")
    if b.span / a.limits.periods[0] > 5000 or gap > 100000:
        raise CaseError("Shorten the forecast horizon or observing visit.")
    models = []
    shifted = []
    for fit in prediction["clocks"]:
        k = round((gap - fit["epoch"]) / fit["period"])
        local = dict(fit, epoch=fit["epoch"] + k * fit["period"] - gap)
        models.append(late.model(local) * fit["depth_ppm"])
        shifted.append((local, k))
    total = np.sum(models, axis=0)
    joint = _improvement(late, late.y, total)
    results = [
        _score(late, fit, late.y - total + model, k)
        for (fit, k), model in zip(shifted, models, strict=True)
    ]
    return dict(
        status="evaluated",
        source=b.sectors[0]["source"],
        name=b.sectors[0]["name"],
        specification=b.spec,
        signals=results,
        joint_delta_chi2=joint,
    )
