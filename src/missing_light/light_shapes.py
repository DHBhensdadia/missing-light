"""Finite, exposure-averaged silhouettes for challenging an unusual transit."""

from collections.abc import Iterator
from math import cos, pi, radians, sin, sqrt

import numpy as np

from .activity import Vector
from .evidence import Document


def disk(x: Vector, k: float, b: float) -> Vector:
    """Uniform star and projected chord in stellar radii. Unit loss for full overlap."""
    d = np.hypot(x, b)
    result = np.zeros_like(d)
    result[d <= 1 - k] = 1.0
    partial = (d > 1 - k) & (d < 1 + k)
    z = d[partial]
    h = (z * z + k * k - 1) / (2 * z)
    a = np.arccos(np.clip(h / k, -1, 1))
    c = np.arccos(np.clip(z - h, -1, 1))
    result[partial] = (a * k * k + c - z * np.sqrt(np.maximum(0, k * k - h * h))) / (pi * k * k)
    return result


def ring(x: Vector, k: float, b: float, outer: float, angle: float) -> Vector:
    """Intersections of a translated projected annulus with the stellar disk.

    Uniform area samples give the intervals when each surface element is in front.
    Sorted entry and exit edges avoid a sample-by-exposure occupancy matrix.
    """
    i = np.arange(8192) + 0.5
    r = k * np.sqrt(1.3**2 + (outer**2 - 1.3**2) * i / len(i))
    phi = i * pi * (3 - sqrt(5))
    u, v = r * np.cos(phi), r * 0.55 * np.sin(phi)
    tilt = radians(angle)
    dx = u * cos(tilt) - v * sin(tilt)
    dy = b + u * sin(tilt) + v * cos(tilt)
    ok = (u * u + v * v > k * k) & (abs(dy) < 1)
    chord = np.sqrt(1 - dy[ok] ** 2)
    start = np.sort(-dx[ok] - chord)
    end = np.sort(-dx[ok] + chord)
    count = np.searchsorted(start, x) - np.searchsorted(end, x)
    area = 0.55 * (outer**2 - 1.3**2)
    loss: Vector = count * (0.65 * area / len(i))
    return loss


def tail(t: Vector, scale: float) -> Vector:
    """Unit-width rectangular head convolved with a one-sided exponential."""
    start = np.maximum(t + 0.5, 0)
    end = np.maximum(t - 0.5, 0)
    value: Vector = np.exp(-end / scale) - np.exp(-start / scale)
    return value


type Template = tuple[str, Document, Vector, Vector | None]


def templates(t: Vector, exp: float, k: float, b: float) -> Iterator[Template]:
    """Times and integration length in units of the nominal total duration."""
    grid = t[:, None] + exp * ((np.arange(17) + 0.5) / 17 - 0.5)
    chord = 2 * sqrt((1 + k) ** 2 - b * b)
    for shift in np.arange(-4, 5) * 0.03:
        base = dict(shift=float(shift))
        u = grid - shift
        x = chord * u
        head = disk(x, k, b)
        transit = head.mean(axis=1)
        yield "Disk", base, transit, None
        for ratio in (0.82, 0.92, 1.08, 1.18):
            yield "Disk", dict(base, width=ratio), disk(x / ratio, k, b).mean(axis=1), None
        # Let an unringed object change both radius and duration before preferring wings.
        for width in (1.0, 1.12, 1.24):
            for radius in (0.06, 0.16, 0.24):
                speed = 2 * sqrt((1 + radius) ** 2 - b * b)
                simple = disk(speed * u / width, radius, b)
                yield "Free disk", dict(base, width=width, radius=radius), simple.mean(axis=1), None
        for skew in (-0.3, -0.15, 0.15, 0.3):
            for ratio in (1.0, 1.25, 1.55):
                v = u / ratio
                rise = (v + 0.5) / (0.21 * (1 + 2 * skew))
                fall = (0.5 - v) / (0.21 * (1 - 2 * skew))
                asymmetric = np.clip(np.minimum(rise, fall), 0, 1)
                yield (
                    "Uneven slopes",
                    dict(base, width=ratio, skew=skew),
                    asymmetric.mean(axis=1),
                    None,
                )
        for flat in (0.45, 0.7, 0.85):
            shape = np.clip((0.5 - abs(u)) * 2 / (1 - flat), 0, 1)
            yield "Trapezoid", dict(base, flat=flat), shape.mean(axis=1), None
        for scale in (0.065, 0.12, 0.22, 0.38, 0.6):
            for direction, name in ((1, "Trailing tail"), (-1, "Leading tail")):
                yield name, dict(base, decay=scale), tail(direction * u, scale).mean(axis=1), None
            recovery = np.where(u >= 0, np.exp(-np.maximum(u, 0) / scale), 0)
            yield "Recovery", dict(base, decay=scale), recovery.mean(axis=1), None
        for pos in (-0.32, -0.16, 0.0, 0.16, 0.32):
            for size in (0.055, 0.11):
                bump = head * np.exp(-0.5 * ((u - pos) / size) ** 2)
                yield "Spot", dict(base, position=pos, spread=size), transit, -bump.mean(axis=1)
        for pos in (-1.35, -1.05, -0.78, 0.78, 1.05, 1.35):
            for width in (0.3, 0.55):
                moon = np.clip((width / 2 - abs(u - pos)) / (width * 0.2), 0, 1)
                yield (
                    "Extra dip",
                    dict(base, separation=pos, duration=width),
                    transit,
                    moon.mean(axis=1),
                )
        for outer in (2.0, 2.7):
            for tilt in (-35.0, 0.0, 35.0):
                silhouette = head + ring(x, k, b, outer, tilt)
                yield "Ring", dict(base, outer=outer, tilt=tilt), silhouette.mean(axis=1), None
        for step in (-1.0, -0.5, 0.0, 0.5, 1.0):
            change = (u >= step).mean(axis=1)
            yield "Disk and step", dict(base, step=step), transit, change
    for j in range(-12, 13):
        start = j * 0.1
        jump = grid - start
        yield "Step", dict(position=start), (jump >= 0).mean(axis=1), None
        for scale in (0.12, 0.38, 0.8):
            shape = np.where(jump >= 0, np.exp(-np.maximum(jump, 0) / scale), 0)
            yield "Recovery", dict(position=start, decay=scale), shape.mean(axis=1), None
