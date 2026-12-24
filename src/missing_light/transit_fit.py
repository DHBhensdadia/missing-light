"""Challenge a transit interpretation and test residual peaks on the original data."""

import math

import numpy as np

from .activity import Mask, Vector
from .evidence import Document
from .periodic_search import correlation
from .transit_kernel import Series, shape
from .transit_scan import refine, scan


def harmonic_test(s: Series, fit: Document, values: Vector) -> Document:
    """Compare with two Fourier terms, including their rectangular exposure response."""
    trials = []
    transit = s.center(s.model(fit))
    root = np.sqrt(s.weight)
    loss = (values - transit * fit["depth_ppm"]) * root
    for ratio in (0.5, 1.0, 2.0):
        period = ratio * fit["period"]
        terms: list[Vector] = []
        for harmonic in (1, 2):
            angle = harmonic * 2 * np.pi * s.data.time / period
            transfer = np.sinc(harmonic * s.data.exposure / period)
            terms.extend((transfer * np.sin(angle), transfer * np.cos(angle)))
        x = s.center(np.column_stack(terms)) * root[:, None]
        target = root * values
        beta, _, rank, _ = np.linalg.lstsq(x, target, rcond=1e-9)
        if rank < 4:
            continue
        residual = target - x @ beta
        # Compare the conditional depth to four harmonic amplitudes at fixed clocks.
        difference = float(np.sum(residual**2) - np.sum(loss**2) + 3 * math.log(len(values)))
        trials.append(
            dict(
                period=period,
                ratio=ratio,
                delta_bic=difference,
                amplitudes_ppm=np.hypot(beta[::2], beta[1::2]).tolist(),
            )
        )
    best = min(trials, key=lambda r: r["delta_bic"], default=None)
    return dict(tests=trials, best=best, competitive=best is not None and best["delta_bic"] <= 6)


def depth_at(s: Series, x: Vector, y: Vector, mask: Mask) -> Document | None:
    """Fit one common depth with independent levels over the retained rows."""
    cross = norm = 0.0
    for visit in s.visits:
        use = visit & mask
        if use.sum() < 2:
            continue
        w = s.weight[use]
        shape = x[use] - np.average(x[use], weights=w)
        norm += float(np.sum(w * shape**2))
        cross += float(np.sum(w * shape * y[use]))
    if norm <= 1e-12 * float(s.weight.sum()):
        return None
    return dict(depth_ppm=cross / norm, error_ppm=norm**-0.5, score=cross / math.sqrt(norm))


def check_pair(s: Series, primary: Document, other: Document) -> Document:
    first, second = s.model(primary), s.model(other)
    # The independent test also removes a margin around first and last contact.
    t = s.data.time
    p = primary["period"]
    offset = t - primary["epoch"]
    free = abs(offset - p * np.rint(offset / p)) > primary["hours"] / 36 + s.data.exposure / 2
    check = depth_at(s, second, s.y, free)
    sampled = free & (second > 0.05)
    cycles = np.rint((t[sampled] - other["epoch"]) / other["period"])
    n = len(np.unique(cycles))
    common = int(((first > 1e-5) & (second > 1e-5)).sum())
    tolerance = max(primary["hours"], other["hours"]) / 24
    alias = any(
        abs(other["period"] / p / ratio - 1) * s.data.span < tolerance
        for ratio in (1 / 4, 1 / 3, 1 / 2, 1, 2, 3, 4)
    )
    cut = s.data.limits.threshold
    verdict = "independent support"
    if other["score"] < cut or primary["score"] < cut:
        verdict = "below threshold"
    elif alias:
        verdict = "harmonic ambiguity"
    elif not check or n < 2 or check["score"] < max(3.0, 0.6 * cut):
        verdict = "possible subtraction residual"
    elif harmonic_test(s, other, s.y - s.center(first) * primary["depth_ppm"])["competitive"]:
        verdict = "harmonic alternative"
    return dict(
        primary=primary,
        secondary=other,
        overlap=common,
        unmasked=check,
        independent_cycles=n,
        alias=alias,
        verdict=verdict,
    )


def additional(s: Series, first: Document) -> tuple[list[Document], Document]:
    residual = scan(s, s.center(s.model(first)))
    tests: list[Document] = []
    for rival in residual["peaks"]:
        if rival["score"] < s.data.limits.threshold and tests:
            break
        # Block coordinate refinement on the full sample set. Reprofile both depths
        # after the last time adjustment, retaining their conditional errors.
        a = refine(s, first, s.center(s.model(rival)))
        if not a:
            continue
        b = refine(s, rival, s.center(s.model(a)))
        if not b:
            continue
        joint = s.measure(a, s.center(s.model(b)))
        if joint:
            tests.append(check_pair(s, joint, b))
    winner = next((r for r in tests if r["verdict"] == "independent support"), None)
    residual["tests"] = tests
    residual["accepted"] = winner is not None
    return ([winner["primary"], winner["secondary"]] if winner else [first]), residual


def curves(s: Series, fit: Document) -> Document:
    width = fit["hours"] / 24
    times = sorted({float(t) for t in s.data.exposure})
    bound = min(fit["period"] / 2, max(1.25 * width, (width + times[-1]) / 2))
    offsets = np.linspace(-bound, bound, 401)
    return dict(
        hours=(offsets * 24).tolist(),
        profiles=[
            dict(seconds=t * 86400, model=shape(fit["shape"], offsets, width, t).tolist())
            for t in [0.0, *times]
        ],
    )


def describe(s: Series, fits: list[Document]) -> tuple[list[Document], Vector]:
    models = [s.model(fit) for fit in fits]
    total = np.zeros_like(s.y)
    for fit, x in zip(fits, models, strict=True):
        total += x * fit["depth_ppm"]
    residual = s.center(s.y - total)
    signals = []
    for fit, x in zip(fits, models, strict=True):
        depth = fit["depth_ppm"]
        isolated = residual + x * depth
        local = [depth_at(s, x, isolated, mask) for mask in s.visits]
        dispersion = sum(((r["depth_ppm"] - depth) / r["error_ppm"]) ** 2 for r in local if r)
        signals.append(
            dict(
                fit,
                season_depths=local,
                depth_chi2=dispersion,
                depth_dof=max(0, sum(bool(r) for r in local) - 1),
                harmonics=harmonic_test(s, fit, s.center(isolated)),
                curves=curves(s, fit),
                integrated=x.tolist(),
                instant=s.model(fit, instant=True).tolist(),
            )
        )
    return signals, residual


def investigate(s: Series) -> Document:
    cfg = s.data.limits
    base: Document = dict(
        status="insufficient coverage",
        threshold_crossed=False,
        signals=[],
        residual=None,
        second=None,
        noise=None,
        search=None,
    )
    if len(s.y) < 8 or s.data.span <= 0:
        return base
    search = scan(s)
    base["search"] = search
    if not search["peaks"]:
        return base
    first = search["peaks"][0]
    fits = [first]
    crossed = first["score"] >= cfg.threshold
    alternative = harmonic_test(s, first, s.y)
    if crossed and not alternative["competitive"]:
        fits, base["second"] = additional(s, first)
    signals, residual = describe(s, fits)
    noise = correlation(s.data, first)
    noise["scatter"] = float(np.median(abs(residual) * np.sqrt(s.weight)) * 1.4826)
    status = "candidate" if crossed else "below threshold"
    if crossed and alternative["competitive"]:
        status = "harmonic alternative"
    if noise["flagged"] or noise["scatter"] > 2:
        status = "unresolved variability"
    return dict(
        base,
        signals=signals,
        residual=residual.tolist(),
        noise=noise,
        status=status,
        threshold_crossed=crossed,
    )
