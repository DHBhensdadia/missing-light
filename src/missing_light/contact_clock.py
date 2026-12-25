"""Depth pooling and linear ephemerides conditioned on integer cycle assignments."""

import math

import numpy as np

from .activity import Vector
from .contact_events import Flux
from .evidence import Document
from .periodic_inputs import Data
from .sparse_events import jd


def pool(events: list[Document], flux: Flux) -> Document | None:
    use = [v for v in events if v["usable"]]
    if not use:
        return None
    values = np.array([v["depth"]["input"]["ppm"] for v in use])
    weight = np.array([v["depth"]["input"]["error_ppm"] ** -2 for v in use])
    depth = float(np.average(values, weights=weight))
    chi = float(weight @ ((values - depth) ** 2))
    dof = len(values) - 1
    scatter = max(1.0, math.sqrt(chi / max(dof, 1)))
    error = scatter / math.sqrt(float(weight.sum()))
    for i, event in enumerate(use):
        rest = np.arange(len(values)) != i
        event["influence"] = dict(
            share=float(weight[i] / weight.sum()),
            without_ppm=float(np.average(values[rest], weights=weight[rest])) if dof else None,
        )
    return dict(
        depth=flux.depth(depth, error),
        snr=depth / error,
        count=len(use),
        chi2=chi,
        dof=dof,
        scale=scatter,
        weight=float(weight.sum()),
    )


def rebase(epoch: float, period: float, cov: Vector, shift: int) -> tuple[float, Vector]:
    transform = np.array([[1.0, shift], [0.0, 1.0]])
    return epoch + period * shift, transform @ cov @ transform.T


def ephemeris(data: Data, events: list[Document], cycles: list[int]) -> Document:
    k = np.array(cycles, dtype=float)
    t = np.array([e["timing"]["day"] for e in events])
    sigma = np.array([e["timing"]["sigma_days"] for e in events])
    weights = sigma**-2
    pivot = round(float(np.average(k, weights=weights)))
    x = np.column_stack((np.ones(len(k)), k - pivot))
    design = x / sigma[:, None]
    formal = np.linalg.inv(design.T @ design)
    intercept, period = np.linalg.lstsq(design, (t - t[0]) / sigma, rcond=None)[0]
    epoch = float(intercept + t[0])
    residual = t - epoch - period * (k - pivot)
    chi = float(np.sum((residual / sigma) ** 2))
    dof = len(k) - 2
    scale = max(1.0, math.sqrt(chi / max(1, dof)))
    cov = formal * scale**2
    residuals = [
        dict(cycle=c, minutes=float(r) * 1440, z=float(r / s))
        for c, r, s in zip(cycles, residual, sigma, strict=True)
    ]
    last = math.floor((data.span - epoch) / period)
    future: list[Document] = []
    for j in range(last + 1, last + 4):
        day, matrix = rebase(epoch, float(period), cov, j)
        err = math.sqrt(float(matrix[0, 0]))
        future.append(
            dict(
                cycle=pivot + j,
                midpoint=jd(data, day),
                sigma_days=err,
                earliest=jd(data, day - 2 * err),
                latest=jd(data, day + 2 * err),
            )
        )
    status = "two times only" if not dof else "linear fit"
    if dof and (chi > 4 * dof or max(abs(residual / sigma)) > 4):
        status = "timing tension"
        future = []
    elif any(4 * r["sigma_days"] >= period for r in future):
        status = "ambiguous forecast"
        future = []
    return dict(
        cycles=cycles,
        epoch=jd(data, epoch),
        day=epoch,
        pivot=pivot,
        period_days=float(period),
        covariance_days2=cov.tolist(),
        sigma_days=math.sqrt(float(cov[1, 1])),
        chi2=chi,
        dof=dof,
        scale=scale,
        residuals=residuals,
        future=future,
        status=status,
    )


def clocks(data: Data, events: list[Document], hours: float) -> Document:
    use = [v for v in events if v["usable"]]
    if len(use) < 2:
        return dict(
            status="need two measured events", primary=None, alternatives=[], truncated=False
        )
    cycles = [e["cycle"] for e in use]
    primary = ephemeris(data, use, cycles)
    t = np.array([e["timing"]["day"] for e in use])
    span = t[-1] - t[0]
    low, high = data.limits.periods
    a = max(1, math.ceil(span / high))
    b = math.floor(span / max(low, hours / 6))
    alternatives = []
    for count in range(a, min(b + 1, a + 128)):
        other = np.rint((t - t[0]) / span * count).astype(int) + cycles[0]
        if (np.diff(other) <= 0).any() or other.tolist() == cycles:
            continue
        alternatives.append(ephemeris(data, use, other.tolist()))
    return dict(
        status=primary["status"], primary=primary, alternatives=alternatives, truncated=b - a >= 128
    )
