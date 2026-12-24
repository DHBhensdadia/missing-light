"""Finite-disk templates and inverse-variance profiling with a level per visit."""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from .activity import Mask, Vector
from .evidence import CaseError, Document
from .periodic_inputs import Data

SHAPES = ("central", "limb", "box")
IMPACT = {"central": 0.25, "limb": 0.9}
RADIUS = 0.08


@lru_cache(maxsize=2)
def kernel(name: str) -> tuple[Vector, Vector, Vector]:
    """Normalized loss along a straight chord and its antiderivative."""
    b = IMPACT[name]
    u = np.linspace(-0.5, 0.5, 4097)
    z = np.sqrt(b * b + ((1 + RADIUS) ** 2 - b * b) * (2 * u) ** 2)
    # I(mu) = .4 + .8 mu - .2 mu^2. Integrate its derivative as nested
    # uniform disks. Each disk contributes its exact intersection area.
    nodes, weights = np.polynomial.legendre.leggauss(96)
    mu = np.append(0, (1 + nodes) / 2)
    coefficient = np.append(0.4, weights / 2 * (0.8 - 0.4 * mu[1:]))
    radius = np.sqrt(1 - mu**2)
    loss = np.zeros_like(u)
    for r, c in zip(radius, coefficient, strict=True):
        x = (z * z + r * r - RADIUS**2) / (2 * z)
        area = r * r * np.arccos(np.clip(x / r, -1, 1))
        area += RADIUS**2 * np.arccos(np.clip((z - x) / RADIUS, -1, 1))
        area -= z * np.sqrt(np.maximum(0, r * r - x * x))
        loss += c * np.where(z >= r + RADIUS, 0, np.where(z <= r - RADIUS, np.pi * RADIUS**2, area))
    loss /= loss[len(u) // 2]
    integral = np.r_[0.0, np.cumsum((loss[:-1] + loss[1:]) / (2 * (len(u) - 1)))]
    return u, loss, integral


def shape(name: str, distance: Vector, width: float, exposure: Vector | float) -> Vector:
    """Distance, width and exposure use days. Each sample spans at most one event."""
    if name == "box":
        return np.asarray(abs(distance) <= width / 2, dtype=float)
    u, loss, integral = kernel(name)
    centre = distance / width
    length = np.asarray(exposure) / width
    if np.all(length == 0):
        return np.asarray(np.interp(centre, u, loss, left=0, right=0), dtype=float)
    right = np.interp(centre + length / 2, u, integral)
    left = np.interp(centre - length / 2, u, integral)
    return np.asarray(np.clip((right - left) / length, 0, 1), dtype=float)


@dataclass
class Series:
    data: Data
    visits: list[Mask]
    weight: Vector
    y: Vector

    @classmethod
    def prepare(cls, data: Data) -> "Series":
        sectors = np.asarray([r["sector"] for r in data.rows])
        s = cls(data, [sectors == i for i in range(len(data.sectors))], data.weight, -data.flux)
        s.y = s.center(s.y)
        if s.weight.size and np.max(data.exposure) >= 0.75 * data.limits.periods[0]:
            raise CaseError("Use shorter integrations or a longer minimum period.")
        return s

    def center(self, values: Vector) -> Vector:
        result = values.copy()
        for mask in self.visits:
            if mask.any():
                result[mask] -= np.average(values[mask], axis=0, weights=self.weight[mask])
        return result

    def model(self, fit: Document, *, instant: bool = False) -> Vector:
        p = fit["period"]
        dt = self.data.time - fit["epoch"]
        delta = dt - p * np.rint(dt / p)
        return shape(fit["shape"], delta, fit["hours"] / 24, 0.0 if instant else self.data.exposure)

    def project(self, values: Vector, known: Vector | None) -> Vector:
        v = self.center(values)
        if known is not None:
            v -= known * (np.sum(v * known * self.weight) / np.sum(known**2 * self.weight))
        return v

    def measure(self, fit: Document, known: Vector | None = None) -> Document | None:
        """Profile the new column after projecting out visit levels and any companion."""
        x = self.model(fit)
        inside = x > 1e-5
        if inside.sum() < 4 or (~inside).sum() < 4:
            return None
        cycles = np.rint((self.data.time[inside] - fit["epoch"]) / fit["period"])
        if len(np.unique(cycles)) < 2:
            return None
        v = self.project(x, known)
        norm = float(np.sum(self.weight * v * v))
        if norm <= 1e-12 * float(self.weight.sum()):
            return None
        depth = float(np.sum(v * self.weight * self.y) / norm)
        error = norm**-0.5
        return dict(
            fit,
            depth_ppm=depth,
            error_ppm=error,
            score=depth / error,
            samples=int(inside.sum()),
            cycles=len(np.unique(cycles)),
        )
