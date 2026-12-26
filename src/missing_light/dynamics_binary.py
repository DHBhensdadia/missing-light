"""Finite moving-star search with a deliberately unprotected eclipse control."""

from decimal import Decimal
from math import asin, sqrt, tau
from pathlib import Path
from typing import NamedTuple

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document, Observation, fields, integer, read_input, text
from .night_clock import bounded, epoch, items
from .physical_disk import moments
from .physical_orbit import GM_SUN, R_SUN


def radius(days: float, mass: float) -> float:
    return float((GM_SUN * mass * (days * 86400 / tau) ** 2) ** (1 / 3) / R_SUN)


class Frame(NamedTuple):
    t: Vector
    y: Vector
    cadence: np.typing.NDArray[np.int64]
    eclipse: np.typing.NDArray[np.bool_]
    exposure: Vector
    hosts: list[tuple[Vector, float, float]]
    sigma: float
    mass: float
    limit: float
    size: float


def prepare(plan: Document, path: Path) -> tuple[Frame, Document]:
    epoch(plan["epoch"])
    pb = bounded(plan["period_days"], "binary period", 0.2, 100)
    m1, m2 = [
        bounded(v, "stellar mass", 0.08, 10) for v in items(plan["masses_sun"], "masses", 2, 2)
    ]
    r1, r2 = [
        bounded(v, "stellar radius", 0.08, 10) for v in items(plan["radii_sun"], "radii", 2, 2)
    ]
    size = bounded(plan["planet_radius_sun"], "planet radius", 0.002, 0.3)
    share = bounded(plan["primary_share"], "primary light", 0.001, 0.999)
    noise = bounded(plan["noise_ppm"], "per exposure scatter", 0.01, 1e6)
    exp = bounded(plan["exposure_s"], "exposure", 0.1, 3600) / 86400
    guard = bounded(plan["guard_min"], "eclipse allowance", 0, 360) / 1440
    mass = m1 + m2
    axis = radius(pb, mass)
    if axis <= 2 * (r1 + r2) or size >= min(r1, r2):
        raise CaseError("Use a detached binary and a smaller occulting disk.")
    margin = asin((r1 + r2) / axis) * pb / tau + exp / 2 + guard
    if margin >= pb / 4:
        raise CaseError("The eclipse allowance covers the whole orbit.")
    obs = Observation.parse(read_input(path.parent / text(plan["table"], "table", 2048)))
    meta = obs.metadata
    if meta["target"] != plan["target"]:
        raise CaseError("Binary target and table must match.")
    if plan["kind"] == "observation" and meta["product"].lower() in ("synthetic", "simulation"):
        raise CaseError("Do not report a synthetic binary as observed.")
    mask = {integer(k, "cadence") for k in items(plan["mask"], "mask", 0, 40000)}
    if mask - obs.samples.keys():
        raise CaseError("Mask refers to an unknown cadence.")
    delta = Decimal(meta["reference_jd"]) - Decimal(plan["epoch"])
    rows = sorted(
        (float(delta + Decimal(r.time)), r.flux, r.cadence)
        for r in obs.samples.values()
        if r.cadence not in mask and not r.quality and r.time is not None and r.flux is not None
    )
    if len(rows) < 12:
        raise CaseError("Need at least twelve usable exposures.")
    t, y = np.array([x[:2] for x in rows]).T
    ids = np.array([x[2] for x in rows], dtype=np.int64)
    if min(np.diff(t)) < exp * 0.999:
        raise CaseError("Overlapping or repeated exposures.")
    eclipse = abs(t - pb / 2 * np.rint(t * 2 / pb)) <= margin
    if np.sum(~eclipse) < 8 or (base := float(np.median(y[~eclipse]))) <= 0:
        raise CaseError("Need a positive baseline outside stellar eclipses.")
    subs = t[:, None] + exp * ((np.arange(9) + 0.5) / 9 - 0.5)
    relative = axis * np.sin(tau * subs / pb)
    hosts = [(-m2 / mass * relative, r1, share), (m1 / mass * relative, r2, 1 - share)]
    frame = Frame(
        t,
        1e6 * (1 - y / base),
        ids,
        eclipse,
        subs,
        hosts,
        noise,
        mass,
        axis * max(m1, m2) / mass + max(r1, r2) + size,
        size,
    )
    return frame, dict(
        table_sha256=obs.fingerprint,
        upstream=meta["source_sha256"],
        observation=meta["observation"],
        excluded=len(obs.samples) - len(t),
        level=base,
        used=int(np.sum(~eclipse)),
        masked=int(np.sum(eclipse)),
        half_width_min=margin * 1440,
    )


def fit_arc(t: Vector, y: Vector, loss: Vector, sigma: float) -> tuple[float, float]:
    """Project out a local offset and slope in both data and template."""
    if len(t) < 10 or (loss > 0).sum() < 3:
        return 0.0, 0.0
    inside = t[loss > 0]
    if min(sum(t < inside[0]), sum(t > inside[-1])) < 3:
        return 0.0, 0.0
    x = t - t.mean()
    q = loss - loss.mean() - x * ((loss @ x) / (x @ x))
    norm = float(q @ q)
    if norm < 1e-10:
        return 0.0, 0.0
    return float(q @ y) / sigma**2, norm / sigma**2


def trial(
    frame: Frame, period: float, offset: float, moving: bool, unsafe: bool, detail: bool = False
) -> Document:
    axis = radius(period, frame.mass)
    # Include all possible foreground events and quiet shoulders for a local continuum.
    window = period * (asin(frame.limit / axis) / tau + 0.025)
    orbit = np.rint((frame.t - offset) / period).astype(int)
    ix = np.flatnonzero(abs(frame.t - offset - orbit * period) <= window)
    totals = weight = 0.0
    passed = supported = 0
    events = []
    if len(ix):
        x = axis * np.sin(tau * (frame.exposure[ix] - offset) / period)
        blocks = []
        for host, r, f in frame.hosts[: 2 if moving else 1]:
            z = abs(x - host[ix] if moving else x) / r
            loss = moments(z, np.asarray(frame.size / r))[..., 0]
            blocks.append(f * 1e6 * loss.mean(axis=1))
        model = np.sum(blocks, axis=0)
        for part in np.split(np.arange(len(ix)), np.flatnonzero(np.diff(orbit[ix])) + 1):
            j = ix[part]
            cycle = int(orbit[j[0]])
            t = frame.t[j] - offset - cycle * period
            use = np.ones(len(j), dtype=bool) if unsafe else ~frame.eclipse[j]
            num, info = fit_arc(t[use], frame.y[j][use], model[part][use], frame.sigma)
            zscore = num / sqrt(info) if info else None
            totals += num
            weight += info
            passed += int(zscore is not None and zscore >= 3)
            supported += int(info > 0)
            if detail:
                events.append(
                    dict(
                        cycle=cycle,
                        centre=offset + cycle * period,
                        z=zscore,
                        masked=int(frame.eclipse[j].sum()),
                        cadences=[str(x) for x in frame.cadence[j]],
                        hours=(t * 24).tolist(),
                        loss_ppm=frame.y[j].tolist(),
                        eclipse=frame.eclipse[j].tolist(),
                        hosts=[v[part].tolist() for v in blocks],
                        model_ppm=model[part].tolist(),
                    )
                )
    score = totals / sqrt(weight) if weight else None
    return dict(
        period=period,
        offset=offset,
        score=score,
        supported=supported,
        passed=passed,
        match=passed >= 3 and score is not None and score >= 7,
        scale=totals / weight if weight else None,
        events=events,
    )


def analyze(plan: Document, path: Path) -> Document:
    fields(
        plan,
        {
            "target",
            "format",
            "kind",
            "clock",
            "table",
            "mask",
            "epoch",
            "period_days",
            "masses_sun",
            "radii_sun",
            "primary_share",
            "planet_radius_sun",
            "exposure_s",
            "noise_ppm",
            "guard_min",
            "periods_days",
            "offsets_days",
        },
    )
    frame, table = prepare(plan, path)
    periods = [
        bounded(p, "trial period", 4 * plan["period_days"], 3000)
        for p in items(plan["periods_days"], "periods", 1, 160)
    ]
    offsets = [
        bounded(t, "conjunction offset", 0, min(periods))
        for t in items(plan["offsets_days"], "offsets", 1, 160)
    ]
    if (
        max(offsets) >= min(periods)
        or len(set(periods)) != len(periods)
        or len(set(offsets)) != len(offsets)
    ):
        raise CaseError("Give distinct trials within the first orbit.")
    if len(periods) * len(offsets) > 160 or np.ptp(frame.t) > min(periods) * 256:
        raise CaseError("Reduce the grid or time span.")
    tests = {}
    for mode in ("Moving", "Stationary", "Unmasked"):
        moving = mode != "Stationary"
        unsafe = mode == "Unmasked"
        grid = [trial(frame, p, t, moving, unsafe) for p in periods for t in offsets]
        grid.sort(
            key=lambda r: (r["match"], r["score"] if r["score"] is not None else -np.inf),
            reverse=True,
        )
        best = grid[0]
        best.update(trial(frame, best["period"], best["offset"], moving, unsafe, True))
        tests[mode] = dict(grid=grid, matches=sum(r["match"] for r in grid))
    return dict(table=table, tests=tests)
