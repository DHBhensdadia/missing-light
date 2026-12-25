"""Same-sample challenges to a transit interpretation."""

import math

import numpy as np

from .activity import Vector
from .contact_fit import Fit, Samples, edges, fit, profile
from .evidence import Document


def noise(data: Samples, model: Fit) -> Document:
    """Conservative scale and a short positive autocorrelation sum on the baseline."""
    r = model.residual
    scale = max(1.0, float(np.sqrt(model.chi / max(1, len(r) - model.design.shape[1]))))
    t = data.time
    cadence = float(np.median(np.diff(t)))
    off = model.loss < 1.0e-6
    z = np.clip(r / scale, -3, 3)
    values = []
    limit = min(12, max(1, int(data.width / cadence)))
    for k in range(1, limit + 1):
        use = off[k:] & off[:-k] & (abs(t[k:] - t[:-k] - k * cadence) < 0.2 * cadence)
        if use.sum() < 16:
            break
        a, b = z[:-k][use], z[k:][use]
        if min(np.ptp(a), np.ptp(b)) < 1e-7:
            break
        values.append(float(np.corrcoef(a, b)[0, 1]))
    inflation = 1 + 2 * sum(max(0.0, v) * (1 - (j + 1) / (limit + 1)) for j, v in enumerate(values))
    return dict(
        scale=scale,
        lags=values,
        factor=scale * math.sqrt(inflation),
        correlated=bool(values and abs(values[0]) >= 0.5),
    )


def rivals(data: Samples, model: Fit, triangle: Fit) -> list[Document]:
    """Competing shapes on the same exposure times. Retain predictions for inspection."""
    t, e = data.time, data.exposure
    w = data.width
    worst = int(np.argmax(abs(model.residual)))
    grid = np.unique(
        np.r_[
            np.linspace(t[0], t[-1], 65),
            t[worst],
            t[worst] - e[worst] / 2,
            t[int(np.argmax(data.flux))],
        ]
    )
    results: dict[str, Document] = {}

    def test(kind: str, shape: Vector, sign: int = 0) -> None:
        coef, r, _ = data.linear(shape)
        if sign * coef[2] < 0 or np.ptp(shape) < 1e-8:
            return
        score = float(r @ r)
        if kind not in results or score < results[kind]["chi2"]:
            results[kind] = dict(kind=kind, chi2=score, model=(data.flux - r * data.sigma).tolist())

    def combined(kind: str, shape: Vector) -> None:
        # Fix only the contact shape. Refit the trend and both amplitudes.
        x = np.column_stack((np.ones_like(t), t, -model.loss, shape)) / data.sigma[:, None]
        y = data.flux / data.sigma
        coef, _, rank, _ = np.linalg.lstsq(x, y, rcond=1e-9)
        if rank < 4 or coef[2] <= 0 or (kind == "flare" and coef[3] <= 0):
            return
        label = "transit + " + kind
        score = float(np.sum((y - x @ coef) ** 2))
        if label not in results or score < results[label]["chi2"]:
            results[label] = dict(kind=label, chi2=score, model=((x @ coef) * data.sigma).tolist())

    level = data.linear(np.zeros_like(t))[1]
    results["trend"] = dict(
        kind="trend", chi2=float(level @ level), model=(data.flux - level * data.sigma).tolist()
    )
    test("V eclipse", triangle.loss, 1)
    test("transit", model.loss)
    for at in grid:
        low = t - e / 2 - at
        high = low + e
        jump = np.clip(high / e, 0, 1)
        test("jump", jump)
        if abs(at - t[worst]) <= 0.4 * w:
            combined("jump", jump)
        for decay in (0.04 * w, 0.20 * w, 0.6 * w):
            length = np.maximum(0.0, high - np.maximum(low, 0.0))
            shape = np.exp(-np.maximum(low, 0.0) / decay) * (-np.expm1(-length / decay)) * decay / e
            test("flare", shape, -1)
            if abs(at - t[worst]) <= 0.4 * w:
                combined("flare", shape)
    for row in results.values():
        row["delta_chi2"] = row["chi2"] - model.chi
    return sorted(results.values(), key=lambda r: r["chi2"])


def mirror(data: Samples, model: Fit, center: float, samples: int) -> Document:
    """Compare opposite sides at matched separations without interpolating across gaps."""
    t = data.time
    x = t - center
    inside = abs(x) <= model.params[1] * 0.65
    left = np.flatnonzero(inside & (x < 0))
    right = np.flatnonzero(inside & (x > 0))
    params = model.params.copy()
    params[0] = center
    params[3] = 0
    shape, _ = profile(t, data.exposure, params, samples)
    coef, residual, _ = data.linear(shape)
    loss = coef[0] + coef[1] * t - data.flux
    diff = residual * data.sigma
    spacing = float(np.median(np.diff(t)))
    if not len(left) or not len(right):
        return dict(pairs=0)
    ids = np.searchsorted(x[right], -x[left])
    matched: dict[int, int] = {}
    for i, index in zip(left, ids, strict=True):
        j = min(right[max(0, index - 1) : index + 1], key=lambda k: abs(x[i] + x[k]))
        if abs(x[i] + x[j]) <= 0.6 * spacing and (
            j not in matched or abs(x[i] + x[j]) < abs(x[matched[j]] + x[j])
        ):
            matched[int(j)] = int(i)
    if len(matched) < 3:
        return dict(pairs=len(matched))
    a = np.array(list(matched.values()))
    b = np.array(list(matched))
    y = diff[a] - diff[b]
    weight = 1 / (data.sigma[a] ** 2 + data.sigma[b] ** 2)
    r = 0.5 * (x[b] - x[a])
    u = r - np.average(r, weights=weight)
    slope = float((weight * u) @ y / (weight @ (u * u)))
    # Standardized third moment of the deficit on the paired support.
    positions = np.r_[x[a], x[b]]
    mass = np.maximum(0.0, np.r_[loss[a], loss[b]]) * np.r_[data.exposure[a], data.exposure[b]]
    skewness = None
    if mass.sum() > 0:
        dx = positions - np.average(positions, weights=mass)
        variance = float(np.average(dx**2, weights=mass))
        if variance > 0:
            skewness = float(np.average(dx**3, weights=mass)) / variance**1.5
    total = float(np.sum(abs(loss[a]) + abs(loss[b])))
    odd = float(np.sum((loss[b] - loss[a]) * (r / (model.params[1] / 2)) ** 3))
    return dict(
        pairs=len(a),
        difference_ppm=float(np.average(y, weights=weight)),
        slope_ppm_h=slope,
        skewness=skewness,
        odd_moment=odd / total if total > 0 else None,
    )


def symmetry(data: Samples, base: Fit, free: Fit, noise_factor: float) -> Document:
    fixed = fit(data, base.params, asymmetric=True, fixed=True)
    instant = fit(data, free.params, asymmetric=True, samples=1)
    cov = free.covariance()
    error = math.sqrt(cov[6, 6]) * noise_factor if cov is not None else None
    trials = []
    for label, model, n in (
        ("given centre", fixed, 0),
        ("free centre", free, 0),
        ("midpoint sampling", instant, 1),
    ):
        a, b, c, d = edges(model.params)[0]
        trials.append(
            dict(
                label=label,
                offset_h=float(model.params[0]),
                difference_h=float((d - c) - (b - a)),
                skew=float(model.params[3]),
                chi2=model.chi,
                converged=model.converged,
                mirror=mirror(data, base, float(model.params[0]), n),
            )
        )
    return dict(comparisons=trials, skew_error=error, delta_chi2=base.chi - free.chi)
