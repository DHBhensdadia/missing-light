"""Fit an unbinned orbital signal against a trend and rotation, then fold for inspection."""

from decimal import Decimal
from math import tau
from pathlib import Path
from typing import NamedTuple

import numpy as np

from .activity import Vector
from .contact_fit import profile
from .evidence import CaseError, Document, Observation, fields, integer, read_input, text
from .night_clock import bounded, epoch, items

DAY = 1440.0
TERMS = ("Illumination", "Quadrature", "Ellipsoidal", "Occultation")


class Curve(NamedTuple):
    t: Vector
    y: Vector
    cadences: list[str]
    exp: float
    sigma: float
    period: float
    widths: list[float]
    phase: float
    flat: float
    rotation: float | None


def read(plan: Document, path: Path) -> tuple[Curve, Document]:
    fields(
        plan,
        {
            "format",
            "kind",
            "target",
            "clock",
            "table",
            "mask",
            "exposure_s",
            "noise_ppm",
            "epoch",
            "period_days",
            "widths_min",
            "phase_b",
            "flat_b",
            "rotation_days",
        },
    )
    epoch(plan["epoch"])
    period = bounded(plan["period_days"], "period", 0.1, 2000)
    exp = bounded(plan["exposure_s"], "exposure", 0.1, 3600) / 86400
    sigma = bounded(plan["noise_ppm"], "scatter", 0.01, 1e6)
    widths = [
        bounded(x, "duration", 2, 1440) / DAY for x in items(plan["widths_min"], "durations", 2, 2)
    ]
    phase = bounded(plan["phase_b"], "phase B", 0.1, 0.9)
    flat = bounded(plan["flat_b"], "flat fraction", 0, 0.97)
    rotation = plan["rotation_days"]
    if rotation is not None:
        rotation = bounded(rotation, "rotation", 0.05, 5000)
    if min(widths) < 2 * exp or 1.35 * sum(widths) + exp >= min(phase, 1 - phase) * period:
        raise CaseError("Use resolved, separated eclipses with room for local baselines.")
    obs = Observation.parse(read_input(path.parent / text(plan["table"], "table", 2048)))
    m = obs.metadata
    if plan["target"] != m["target"]:
        raise CaseError("Select the matching target.")
    if plan["kind"] == "observation" and m["product"].lower() in ("simulation", "synthetic"):
        raise CaseError("Label simulated photometry explicitly.")
    mask = {integer(x, "cadence") for x in items(plan["mask"], "mask", 0, 40000)}
    if mask - obs.samples.keys():
        raise CaseError("Unknown cadence in mask.")
    delta = Decimal(m["reference_jd"]) - Decimal(plan["epoch"])
    rows = sorted(
        (float(delta + Decimal(v.time)), v.flux, str(v.cadence))
        for v in obs.samples.values()
        if v.flux is not None and v.time is not None and not v.quality and v.cadence not in mask
    )
    if len(rows) < 12:
        raise CaseError("Need at least twelve timed exposures.")
    t, y = np.asarray([x[:2] for x in rows]).T
    if min(np.diff(t)) < 0.999 * exp:
        raise CaseError("Duplicate or overlapping exposures.")
    if np.ptp(t) / period > 127 or max(abs(t / period)) > 1e5:
        raise CaseError("Choose a nearby epoch and at most 127 orbital periods.")
    level = float(np.median(y))
    if level <= 0:
        raise CaseError("Use a positive flux baseline.")
    return Curve(
        t,
        (y / level - 1) * 1e6,
        [r[2] for r in rows],
        exp,
        sigma,
        period,
        widths,
        phase,
        flat,
        rotation,
    ), dict(
        table_sha256=obs.fingerprint,
        upstream=m["source_sha256"],
        observation=m["observation"],
        level=level,
        used=len(t),
        excluded=len(obs.samples) - len(t),
    )


def waves(t: Vector, period: float, exp: float) -> list[Vector]:
    a = tau * t / period
    return [v * np.sinc(k * exp / period) for k in (1, 2) for v in (np.cos(k * a), np.sin(k * a))]


def orbit_model(c: Curve, t: Vector) -> Vector:
    cos, sin, twice, _ = waves(t, c.period, c.exp)
    offset = ((t / c.period - c.phase + 0.5) % 1 - 0.5) * c.period
    eclipse, _ = profile(offset, np.full_like(t, c.exp), np.array([0.0, c.widths[1], c.flat, 0.0]))
    return np.column_stack((-cos, sin, -twice, -eclipse))


def solve(x: Vector, y: Vector, sigma: float) -> tuple[Vector, Vector, float] | None:
    u, s, v = np.linalg.svd(x, full_matrices=False)
    if len(y) <= x.shape[1] or s[-1] <= s[0] * 1e-8:
        return None
    basis = v.T / s
    beta = basis @ (u.T @ y)
    res = (y - x @ beta) / sigma
    chi = float(res @ res)
    return beta, basis @ basis.T * sigma**2 * max(1, chi / (len(y) - len(beta))), chi


def folded(c: Curve, t: Vector, y: Vector, prediction: Vector) -> Document:
    phase = (t / c.period + 0.15) % 1 - 0.15
    index = np.minimum(119, ((phase + 0.15) * 120).astype(int))
    bins = []
    for i in np.unique(index):
        use = index == i
        count = int(use.sum())
        bins.append(
            dict(
                phase=float(phase[use].mean()),
                indices=np.flatnonzero(use).tolist(),
                flux=float(y[use].mean()),
                error=max(c.sigma, float(np.std(y[use] - prediction[use]))) / np.sqrt(float(count)),
                model=float(prediction[use].mean()),
                count=count,
            )
        )
    return dict(
        bins=bins, phases=phase.tolist(), corrected_ppm=y.tolist(), model_ppm=prediction.tolist()
    )


def fit(c: Curve, order: int) -> Document:
    dist = abs(c.t - c.period * np.rint(c.t / c.period))
    keep = dist > c.widths[0] * 0.65 + c.exp / 2
    t, y = c.t[keep], c.y[keep]
    cycles = np.floor(t / c.period + 0.15).astype(int)
    groups = np.unique(cycles)
    result: Document = dict(
        order=order,
        reason="Need three orbits and broad phase coverage",
        components=[],
        count=len(t),
        cycles=len(groups),
    )
    if (
        len(groups) < 3
        or len(t) < 40
        or np.ptp(t) < 2 * c.period
        or len(np.unique(np.floor(t / c.period % 1 * 16))) < 10
    ):
        return result
    z = (t - t.mean()) / np.ptp(t)
    columns = [z**j for j in range(order + 1)]
    orbital = orbit_model(c, t)
    omitted = {}
    if c.rotation is not None:
        columns += waves(t, c.rotation, c.exp)
        for i, k in enumerate((1, 1, 2)):
            if min(abs(k / c.period - h / c.rotation) for h in (1, 2)) * np.ptp(t) < 0.5:
                omitted[i] = "Unresolved against stellar rotation"
    in_b = orbital[:, 3] < -0.25
    if in_b.sum() < 5 or len(np.unique(cycles[in_b])) < 3:
        omitted[3] = "Insufficient occultation coverage"
    if 3 in omitted and np.any(orbital[:, 3]):
        # Marginalize a partially covered eclipse instead of assigning it to a harmonic.
        columns.append(orbital[:, 3])
    active = [k for k in range(4) if k not in omitted]
    x = np.column_stack([*columns, *[orbital[:, k] for k in active]])
    fit_all = solve(x, y, c.sigma)
    if fit_all is None:
        return dict(result, reason="Unresolved model columns")
    beta, cov, chi = fit_all
    count = len(columns)
    # Use sufficient statistics for whole-cycle deletions, discarding singular refits.
    gram = x.T @ x
    rhs = x.T @ y
    deleted = []
    for j in groups:
        use = cycles == j
        m = gram - x[use].T @ x[use]
        if np.linalg.cond(m) > 1e12:
            break
        deleted.append(np.linalg.solve(m, rhs - x[use].T @ y[use]))
    components = []
    for i, name in enumerate(TERMS):
        if i in omitted:
            components.append(dict(name=name, reason=omitted[i], supported=False))
            continue
        j = count + active.index(i)
        v = float(beta[j])
        se = float(np.sqrt(cov[j, j]))
        span = None
        if len(deleted) == len(groups):
            values = np.array(deleted)[:, j]
            se = max(se, float(values.std() * np.sqrt(len(groups) - 1)))
            span = [float(min(values)), float(max(values))]
        # A nested one-column cost for the same rows and declared white scatter.
        reduced = solve(np.delete(x, j, axis=1), y, c.sigma)
        gain = float(reduced[2] - chi - np.log(len(t))) if reduced else None
        supported = bool(
            span
            and min(span[0] * v, span[1] * v) > 0
            and abs(v) > 3 * se
            and gain is not None
            and gain > 10
            and (i != 3 or v > 0)
        )
        components.append(
            dict(
                name=name,
                reason=None,
                value=v,
                error=se,
                omission=span,
                gain=gain,
                supported=supported,
            )
        )
    model = x[:, count:] @ beta[count:]
    times = np.linspace(-0.15, 0.85, 721)
    return dict(
        result,
        reason=None,
        days=t.tolist(),
        raw_ppm=y.tolist(),
        pivot_days=float(t.mean()),
        span_days=float(np.ptp(t)),
        design=["Level", "Trend"]
        + (["Curvature"] if order == 2 else [])
        + (
            ["Rotation cosine", "Rotation sine", "Rotation 2 cosine", "Rotation 2 sine"]
            if c.rotation is not None
            else []
        )
        + (["Partial B"] if 3 in omitted and np.any(orbital[:, 3]) else [])
        + [TERMS[k] for k in active],
        components=components,
        chi2=chi,
        dof=len(y) - len(beta),
        design_coefficients=beta.tolist(),
        covariance=cov.tolist(),
        grid=times.tolist(),
        curve=(orbit_model(c, times * c.period)[:, active] @ beta[count:]).tolist(),
        cadences=[c.cadences[j] for j in np.flatnonzero(keep)],
        **folded(c, t, y - x[:, :count] @ beta[:count], model),
    )


def analyze(plan: Document, path: Path) -> Document:
    from .light_eclipses import track

    c, table = read(plan, path)
    fits = [fit(c, i) for i in (1, 2)]
    stable = []
    if all(not f["reason"] for f in fits):
        for a, b in zip(fits[0]["components"], fits[1]["components"], strict=True):
            if a["supported"] and b["supported"] and a["value"] * b["value"] > 0:
                stable.append(a["name"])
    return dict(table=table, fits=fits, stable=stable, eclipses=track(c, Decimal(plan["epoch"])))
