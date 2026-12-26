"""Shared conjunction clock, projected separation and stellar reflex velocity."""

from dataclasses import dataclass
from math import cos, pi, sin, sqrt

import numpy as np

from .activity import Vector
from .evidence import Document
from .physical_disk import moments
from .physical_orbit import GM_SUN, R_EARTH, R_SUN, G

GM_EARTH = 3.986004e14
DAY = 1440


@dataclass(frozen=True)
class Orbit:
    cycles: int
    span: float
    eccentricity: float
    omega: float

    def period(self, x: Vector) -> float:
        return float((self.span + x[1] - x[0]) / self.cycles)

    def cosine(self, x: Vector) -> float:
        e = self.eccentricity
        return float(x[3] / x[4] * (1 + e * sin(self.omega)) / (1 - e * e))

    def position(self, x: Vector, t: Vector) -> tuple[Vector, Vector]:
        """Clock zero at true longitude pi/2. Positive RV recedes."""
        e, w = self.eccentricity, self.omega
        phase = (t - x[0]) / self.period(x)
        if e:
            # Set mean anomaly at the reference conjunction. Solve Kepler's equation.
            start = np.arctan2(sqrt(1 - e**2) * cos(w), e + sin(w))
            mean = (2 * pi * phase + start - e * np.sin(start) + pi) % (2 * pi) - pi
            anomaly = mean.copy()
            for _ in range(10):
                step = (anomaly - e * np.sin(anomaly) - mean) / (1 - e * np.cos(anomaly))
                anomaly -= step
                if np.max(abs(step), initial=0) < 1e-13:
                    break
            longitude = w + np.arctan2(sqrt(1 - e**2) * np.sin(anomaly), np.cos(anomaly) - e)
            distance = x[4] * (1 - e * np.cos(anomaly))
        else:
            longitude = 2 * pi * phase + pi / 2
            distance = x[4]
        u, v = np.cos(longitude), np.sin(longitude)
        z = np.where(v > 0, distance * np.hypot(u, v * self.cosine(x)), np.inf)
        return z, u + e * cos(w)

    def loss(self, x: Vector, t: Vector, law: Vector, weights: Vector) -> Vector:
        z, _ = self.position(x, t)
        blocked = moments(np.minimum(z, 2), np.array(x[2])) @ law
        return np.asarray(1e6 * (blocked @ weights))

    def quantities(self, x: Vector, k_ms: float, star: Document) -> Vector:
        """Solve the binary mass function without a small-companion approximation."""
        e = self.eccentricity
        sin_i = sqrt(1 - self.cosine(x) ** 2)
        gm = GM_SUN * star["mass_sun"]
        target = k_ms**3 * (self.period(x) * 60) * (1 - e * e) ** 1.5 / (2 * pi * gm * sin_i**3)
        lo, hi = 0.0, max(1.0, 4 * target)
        for _ in range(72):
            q = (lo + hi) / 2
            if q**3 / (1 + q) ** 2 < target:
                lo = q
            else:
                hi = q
        mass = gm * (hi + lo) / 2
        radius = x[2] * R_SUN * star["radius_sun"]
        rho = mass / G / (4 * pi * radius**3 / 3) / 1000
        return np.array([mass / GM_EARTH, radius / R_EARTH, rho])
