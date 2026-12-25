"""Exposure-integrated moments of a circular transit across a spherical star."""

import math
from dataclasses import dataclass
from statistics import NormalDist

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document, fields, number, text

_NODE, _WEIGHT = np.polynomial.legendre.leggauss(16)


def moments(z: Vector, k: Vector) -> Vector:
    """Blocked integrals of 1, mu and mu² divided by the area of the star."""
    k, z = np.broadcast_arrays(k, z)
    if np.any((k <= 0) | (k >= 1) | (z < 0) | ~np.isfinite(z + k)):
        raise CaseError("Check disk separation and radius ratio.")
    # Fully covered central rings have elementary antiderivatives.
    power = np.array([1.0, 1.5, 2.0])
    full = np.maximum(0, k - z) ** 2
    result = (1 - (1 - full[..., None]) ** power) / power
    mask = (z > 0) & (z < 1 + k)
    d = z[mask, None]
    radius = k[mask, None]
    left = abs(d - radius)
    width = np.minimum(1, d + radius) - left
    # A cosine map smooths the square roots at both ends of a partial annulus.
    angle = (1 + _NODE) * math.pi / 2
    r = left + width * (1 - np.cos(angle)) / 2
    arc = np.arccos(np.clip((r * r + d * d - radius**2) / (2 * r * d), -1, 1))
    area = arc * r * width * (np.sin(angle) * _WEIGHT / 2)
    mu2 = np.maximum(0, 1 - r * r)
    result[mask] += np.stack(
        [area.sum(-1), (area * np.sqrt(mu2)).sum(-1), (area * mu2).sum(-1)], axis=-1
    )
    value: Vector = result
    return value


def intensity(q: Vector) -> Vector:
    """Normalized coefficients in ascending powers of mu."""
    x, y = q.T
    u = 2 * np.sqrt(x) * y
    v = np.sqrt(x) - u
    value: Vector = np.column_stack((1 - u - v, u + 2 * v, -v)) / (1 - u / 3 - v / 6)[:, None]
    return value


def limb_nodes(limb: object, band: str) -> tuple[Vector, str | None]:
    grid = (np.arange(5) + 0.5) / 5
    nodes = np.array(np.meshgrid(grid, grid)).reshape(2, -1).T
    if limb is None:
        return nodes, None
    prior = fields(limb, {"reference", "band", "q1", "q2"})
    if prior["band"] != band:
        raise CaseError("Use limb coefficients for the same passband.")
    atmospheric = nodes.copy()
    for i, key in enumerate(("q1", "q2")):
        pair = prior[key]
        if not isinstance(pair, list) or len(pair) != 2:
            raise CaseError("Give each limb coefficient as [center, sigma].")
        m, s = (number(x, key) for x in pair)
        if not 0 <= m <= 1 or not 0.0001 <= s <= 1:
            raise CaseError("Check the quadratic limb prior.")
        law = NormalDist(m, s)
        a, b = law.cdf(0), law.cdf(1)
        atmospheric[:, i] = [law.inv_cdf(a + t * (b - a)) for t in nodes[:, i]]
    return np.vstack([nodes, atmospheric]), text(prior["reference"], "limb source")


def scaled_axis(k: Vector, b: Vector, duration: Vector, period_h: float) -> Vector:
    if np.any((b < 0) | (b >= 1 + k) | (duration <= 0) | (duration >= period_h / 2)):
        raise CaseError("Impossible circular transit geometry.")
    value: Vector = np.sqrt(
        b * b + ((1 + k) ** 2 - b * b) / np.sin(math.pi * duration / period_h) ** 2
    )
    return value


@dataclass
class Track:
    duration: Vector
    curve: Vector
    integral: Vector

    @classmethod
    def build(
        cls, k: Vector, b: Vector, duration: Vector, period_h: float, steps: int = 768
    ) -> "Track":
        axis = scaled_axis(k, b, duration, period_h)
        t = np.linspace(0, 1, steps + 1) * duration[:, None]
        z = np.sqrt(
            b[:, None] ** 2 + (axis**2 - b**2)[:, None] * np.sin(math.pi * t / period_h) ** 2
        )
        y = moments(z, k[:, None])
        y[:, -1] = 0
        integral = np.zeros_like(y)
        integral[:, 1:] = np.cumsum((y[:, :-1] + y[:, 1:]) / 2, axis=1)
        return cls(duration, y, integral)

    def primitive(self, t: Vector) -> Vector:
        steps = self.curve.shape[1] - 1
        x = np.clip(abs(t) * 2 * steps / self.duration[:, None], 0, steps)
        row = np.arange(len(self.duration))[:, None]
        j = np.minimum(x.astype(int), steps - 1)
        f = (x - j)[..., None]
        start = self.curve[row, j]
        area = self.integral[row, j] + f * (start + f * (self.curve[row, j + 1] - start) / 2)
        value: Vector = area * np.sign(t)[..., None]
        return value

    def mean(self, t: Vector, exp: Vector) -> Vector:
        delta = self.primitive(t + exp / 2) - self.primitive(t - exp / 2)
        value: Vector = (
            delta * (self.duration[:, None] / (2 * (self.curve.shape[1] - 1) * exp))[..., None]
        )
        return value


def profile(model: Document, t: Vector, exp: Vector) -> Vector:
    k, b, d = (np.array([model[x]]) for x in ("k", "b", "hours"))
    track = Track.build(k, b, d, model["period_h"])
    law = intensity(np.array([model["q"]]))[0]
    value: Vector = (track.mean(t, exp)[0] @ law) * 1e6 * model["fraction"]
    return value
