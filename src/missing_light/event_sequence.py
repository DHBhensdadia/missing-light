"""Direct centre scoring on elapsed-time windows, without a period or regular grid."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .evidence import CaseError, Document, decode, digest, fields, read_input, text
from .orbital_data import vector
from .orbital_net import Weights, adam, logistic
from .pixel_inputs import Array, Mask, bounded

WIDTHS = (1.0, 1.5, 2.25, 3.375, 5.0625, 7.59375)
CHANNELS = 37
LIMIT = 32


@dataclass
class Curve:
    t: Array
    flux: Array
    exp: Array
    sigma: float
    origin: float = 0.0

    def jd(self, h: float) -> float:
        return self.origin + h / 24


def noise(t: Array, flux: Array) -> float:
    dt = np.diff(t)
    delta = np.diff(flux)[dt <= 3 * np.median(dt)]
    return max(1e-7, float(np.median(abs(delta - np.median(delta)))) / 0.95387255)


def read(path: Path) -> tuple[Curve, Document]:
    raw = read_input(path)
    r = fields(decode(raw), {"id", "target", "source", "time", "flux", "seconds"})
    info: Document = {k: text(r[k], k, 128) for k in ("id", "target", "source")}
    if not isinstance(r["time"], list) or not 24 <= len(r["time"]) <= 40000:
        raise CaseError("Supply 24 to 40000 exposure midpoints.")
    n = len(r["time"])
    time = vector(r["time"], n)
    flux = vector(r["flux"], n)
    value = r["seconds"]
    seconds = (
        vector(value, n)
        if isinstance(value, list)
        else np.full(n, bounded(value, "seconds", 1, 3600))
    )
    origin = float(time[0])
    t = (time - origin) * 24
    if not (
        2e6 <= origin <= 3e6
        and t[-1] <= 24 * 400
        and np.all(np.diff(t) > 1e-5)
        and np.all((seconds >= 1) & (seconds <= 3600))
        and np.all(abs(flux - 1) < 0.5)
        and abs(float(np.median(flux)) - 1) < 0.05
    ):
        raise CaseError(
            "Check ordered JD TDB times, 1-3600 s exposures and relative flux near one."
        )
    info.update(sample=digest(raw), count=n)
    return Curve(t, flux, seconds / 3600, noise(t, flux), origin), info


def windows(c: Curve, center: Array, width: Array) -> tuple[Array, Array, Mask]:
    """Apply a shared kernel over 18 physical time bins. Six span the event."""
    edges = center[:, None] + width[:, None] * np.arange(-9, 10) / 6
    idx = np.searchsorted(c.t, edges)
    n = np.diff(idx, axis=1)
    sums = np.diff(np.r_[0.0, np.cumsum(1 - c.flux)][idx], axis=1)
    left, right = n[:, :4].sum(1), n[:, -4:].sum(1)
    count = n[:, 6:12].sum(1)
    ok = (left >= 2) & (right >= 2) & (count >= 3)
    a = sums[:, :4].sum(1) / np.maximum(left, 1)
    b = sums[:, -4:].sum(1) / np.maximum(right, 1)
    intercept = (a + b) / 2
    trend = intercept[:, None] + (b - a)[:, None] * (np.arange(18) - 8.5) / 14
    contrast = sums / np.maximum(n, 1) - trend
    strength = contrast * np.sqrt(n) / c.sigma
    depth = sums[:, 6:12].sum(1) / np.maximum(1, count) - intercept
    variance = 1 / np.maximum(count, 1) + 0.25 / np.maximum(left, 1) + 0.25 / np.maximum(right, 1)
    box = depth / (c.sigma * np.sqrt(variance))
    x = np.column_stack((np.arcsinh(strength) / 2, (n > 0).astype(float), np.ones(len(center))))
    return x, box, ok


def loss(x: Array, y: Array, weights: Weights) -> tuple[float, Weights]:
    hidden = np.tanh(x @ weights["filters"])
    z = hidden @ weights["readout"] + weights["bias"][0]
    delta = (logistic(z) - y) / len(y)
    change = delta[:, None] * weights["readout"] * (1 - hidden**2)
    return float(np.mean(np.logaddexp(0, z) - y * z)), dict(
        filters=x.T @ change, readout=hidden.T @ delta, bias=np.array([delta.sum()])
    )


def train(x: Array, y: Array, rng: np.random.Generator) -> tuple[Weights, Document]:
    weights = dict(
        filters=rng.normal(0, 0.12, (CHANNELS, 16)),
        readout=rng.normal(0, 0.1, 16),
        bias=np.zeros(1),
    )
    before = loss(x, y, weights)[0]
    m: Weights = {}
    v: Weights = {}
    for step in range(1, 401):
        take = rng.integers(0, len(y), size=512)
        _, grad = loss(x[take], y[take], weights)
        adam(weights, grad, m, v, step)
    return weights, dict(
        before=before, after=loss(x, y, weights)[0], windows=len(y), positive=int(y.sum())
    )


def scan(c: Curve, weights: Weights) -> tuple[Array, Array]:
    """Index both score surfaces by width then actual exposure midpoint."""
    result = np.full((2, len(WIDTHS), len(c.t)), -np.inf)
    for j, w in enumerate(WIDTHS):
        x, box, ok = windows(c, c.t, np.full_like(c.t, w))
        response = np.tanh(x @ weights["filters"]) @ weights["readout"] + weights["bias"][0]
        result[0, j, ok] = response[ok]
        result[1, j, ok] = box[ok]
    return result[0], result[1]


def peaks(c: Curve, values: Array, cut: float) -> tuple[list[Document], bool]:
    """Rank local maxima, suppress intersecting proposals and disclose any limit."""
    if not np.isfinite(cut):
        raise CaseError("Invalid detection threshold.")
    j = values.argmax(axis=0)
    row = values[j, np.arange(len(j))]
    largest = (row >= cut) & (row > np.r_[-np.inf, row[:-1]]) & (row >= np.r_[row[1:], -np.inf])
    indices = np.flatnonzero(largest)
    events: list[Document] = []
    for i in indices[np.argsort(-row[indices], kind="stable")]:
        h = float(c.t[i])
        width = WIDTHS[j[i]]
        if any(abs(h - r["hour"]) < 0.5 * (width + r["hours"]) for r in events):
            continue
        if len(events) == LIMIT:
            return events, True
        events.append(dict(index=int(i), hour=h, center=c.jd(h), hours=width, score=float(row[i])))
    return events, False


def overlap(offset: float, duration: float, reference: float) -> float:
    """Intersection over union on one time axis, with a reference-centre gate."""
    if abs(offset) > 0.5 * reference:
        return 0.0
    common = min(reference, duration, 0.5 * (reference + duration) - abs(offset))
    return common / (reference + duration - common)
