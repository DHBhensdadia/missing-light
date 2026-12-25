"""Exponential covariance, moving-block contrasts and predictive discrepancies."""

import math
from dataclasses import replace

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document
from .physical_disk import Track, intensity, profile
from .physical_events import Event
from .reliability_search import resample


def prepare(event: Event, tau: float, linear: bool = True) -> Event:
    # Remove the previous fit's lag/scale heuristic. Use the quoted uncertainties
    # and explicitly declared covariance for both likelihood and replicas.
    rho = np.exp(-np.diff(event.t) * 60 / tau) if tau else None
    if rho is not None and np.any(rho >= 1 - 1e-10):
        raise CaseError("Correlation scale is singular for these exposure times.")
    root = event.root * event.info["noise_scale"]
    visit = replace(event, root=root, rho=rho)
    x = np.ones((len(root), 2 if linear else 1))
    if linear:
        x[:, 1] = event.t
    visit.basis = np.linalg.qr(visit.innovations(x.T * root).T)[0]
    return visit


def _reverse(event: Event, z: Vector) -> Vector:
    out = z.copy()
    if event.rho is not None:
        for i, c in enumerate(event.rho):
            out[i + 1] = c * out[i] + math.sqrt(1 - c * c) * out[i + 1]
    return out


def _contrast(event: Event, values: Vector) -> Vector:
    return event.project(event.innovations(values * event.root))


def _templates(events: list[Event], model: Document, instant: bool) -> list[Vector]:
    signals = []
    for v in events:
        exp = np.full_like(v.t, 1e-6) if instant else v.exp
        signals.append(profile(model, v.t, exp))
    return signals


def depth(
    events: list[Event],
    model: Document,
    blocks: list[int],
    seed: int,
    instant: bool = False,
    replicas: int = 512,
) -> Document:
    """Generalized least squares for one common loss scale, conditional on shape."""
    shapes = _templates(events, model, instant)
    maximum = float(profile(model, np.array([0.0]), np.array([1e-6]))[0])
    x = [_contrast(v, s / maximum) for v, s in zip(events, shapes, strict=True)]
    y = [_contrast(v, v.y) for v in events]
    norm = sum(float(t @ t) for t in x)
    if norm < 1e-20:
        raise CaseError("Insufficient depth information.")
    center = -sum(float(t @ r) for t, r in zip(x, y, strict=True)) / norm
    sigma = 1 / math.sqrt(norm)
    bootstrap = []
    for size in blocks:
        if any(len(v.t) < 2 * size for v in events):
            bootstrap.append(dict(size=size, status="insufficient blocks", interval=None))
            continue
        delta = np.zeros(replicas)
        for j, (v, t, z) in enumerate(zip(events, x, y, strict=True)):
            rng = np.random.default_rng([seed, 37, size, j])
            errors = _reverse(v, z + center * t)
            errors -= errors.mean()
            noise = resample(rng, errors, size, replicas)
            delta -= v.innovations(noise) @ t / norm
        interval = np.quantile(center + delta, [0.025, 0.5, 0.975]).tolist()
        few = any(len(v.t) < 5 * size for v in events)
        bootstrap.append(
            dict(
                size=size,
                interval=interval,
                status="few blocks" if few else "available",
                replicas=replicas,
            )
        )
    return dict(
        ppm=center,
        sigma=sigma,
        interval=[center - 1.959964 * sigma, center, center + 1.959964 * sigma],
        blocks=bootstrap,
    )


def predictive(
    events: list[Event],
    draws: Document,
    period_h: float,
    fraction: float,
    seed: int,
    count: int = 128,
) -> Document:
    """Draw a shape, simulate it and compare discrepancies under the same shape."""
    rng = np.random.default_rng([seed, 19])
    idx = rng.choice(len(draws["k"]), count, replace=False)
    track = Track.build(draws["k"][idx], draws["b"][idx], draws["hours"][idx], period_h)
    law = intensity(draws["q"][idx])
    results = []
    for v in events:
        loss = np.einsum("ijk,ik->ij", track.mean(v.t, v.exp), law) * fraction * 1e6
        observed = v.project(v.innovations((v.y + loss) * v.root).T).T
        # After removing the very same simulated curve in innovation space
        # only independent Gaussian innovations and the trend projection remain.
        simulated = v.project(rng.standard_normal(observed.shape).T).T
        metrics = {}
        for name in ("energy", "lag", "excursion"):

            def statistic(z: Vector, which: str = name) -> Vector:
                if which == "energy":
                    return np.mean(z * z, axis=1)
                if which == "lag":
                    return abs(np.sum(z[:, 1:] * z[:, :-1], axis=1)) / np.maximum(
                        1e-12, np.sum(z * z, axis=1)
                    )
                return np.max(abs(np.cumsum(z, axis=1)), axis=1) / math.sqrt(z.shape[1])

            use, rep = statistic(observed), statistic(simulated)
            exceed = int(np.sum(rep >= use))
            metrics[name] = dict(
                observed=float(np.median(use)),
                replicas=np.quantile(rep, [0.025, 0.5, 0.975]).tolist(),
                exceedances=exceed,
                tail=(1 + exceed) / (1 + count),
            )
        results.append(
            dict(
                cycle=v.info["cycle"],
                metrics=metrics,
                residual=np.median(observed, axis=0).tolist(),
                hours=v.t.tolist(),
                flagged=any(m["tail"] < 0.025 or m["tail"] > 0.975 for m in metrics.values()),
            )
        )
    return dict(replicas=count, visits=results, flagged=any(r["flagged"] for r in results))
