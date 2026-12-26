"""A predeclared radius contrast and forward, smooth-population checks."""

import itertools
import math
from statistics import NormalDist

import numpy as np

from .activity import Vector
from .evidence import Document


def interval(values: Vector) -> list[float]:
    return [float(v) for v in np.quantile(values, [0.025, 0.5, 0.975])]


def _migration(edges: Vector, sd: float, shift: float) -> Vector:
    """Integrate Gaussian errors for uniform log radii in each source bin."""
    normal = NormalDist()

    def primitive(x: float) -> float:
        if sd == 0:
            return max(x, 0.0)
        z = x / sd
        return x * normal.cdf(z) + sd * normal.pdf(z)

    # Rows contain the probability of landing below each edge. Tails may escape.
    cdf = np.array(
        [
            [(primitive(y - a - shift) - primitive(y - b - shift)) / (b - a) for y in edges]
            for a, b in itertools.pairwise(edges)
        ]
    )
    return np.clip(np.diff(cdf, axis=1), 0.0, 1.0)


def contrast(density: Vector, index: int) -> Vector:
    center = density[..., index]
    shoulder = (density[..., index - 1] + density[..., index + 1]) / 2
    total = center + shoulder
    return np.divide(shoulder - center, total, out=np.full_like(total, np.nan), where=total > 0)


def control(
    g: Document,
    edges: Vector,
    index: int,
    primary: Vector,
    sensitivity: Vector,
    rng: np.random.Generator,
) -> Document:
    """Compare detected primary sizes to flat dN / d ln R, conditioning on sample size."""
    widths = np.diff(edges)
    comparison = primary[index - 1 : index + 2]
    observed = float(contrast(primary / widths, index))
    if comparison.sum() < 30 or not math.isfinite(observed):
        return dict(reason="Fewer than 30 expected real detections in the three bins")
    scatter = _migration(edges, g["error_log_sd"], 0.0)
    biased = _migration(edges, g["error_log_sd"], math.log(g["radius_factor"]))
    mixed = scatter * (1 - g["wrong_host"]) + biased * g["wrong_host"]
    stages = []
    count = round(primary.sum())
    stream = int(rng.integers(2**62))
    for name, migration in (
        ("Selection", np.eye(len(widths))),
        ("With size error", scatter),
        ("With host confusion", mixed),
    ):
        weights = (sensitivity * widths) @ migration
        total = weights.sum(axis=1)
        if np.any(total <= 0):
            return dict(reason="Control radii leave the grid")
        expected = weights / total[:, None] * count
        # Sequential binomial factorisation of a multinomial with varying probabilities.
        simulator = np.random.default_rng(stream)
        trials = np.zeros_like(weights)
        left = np.full(len(weights), count)
        remaining = np.cumsum(weights[:, ::-1], axis=1)[:, ::-1]
        for j in range(len(widths)):
            odds = np.divide(
                weights[:, j], remaining[:, j], out=np.zeros(len(left)), where=remaining[:, j] > 0
            )
            trials[:, j] = simulator.binomial(left, odds)
            left -= trials[:, j].astype(int)
        scores = contrast(trials / widths, index)
        good = scores[np.isfinite(scores)]
        if len(good) < 0.95 * len(weights):
            return dict(reason="Control rarely samples the three bins together")
        stages.append(
            dict(
                name=name,
                expected=expected.mean(axis=0).tolist(),
                contrast=interval(good),
                fraction=float(np.mean(good >= observed)),
                used=len(good),
            )
        )
    return dict(observed=observed, conditioned_count=count, stages=stages)


def profile(rates: Vector, widths: Vector, index: int, support: float) -> Document:
    """Period slice or sum of complete periods. Preserve missing cells."""
    density = rates / widths
    scores = contrast(density, index)
    return dict(
        density=[interval(row) if np.all(np.isfinite(row)) else None for row in density.T],
        contrast=interval(scores) if support >= 30 and np.all(np.isfinite(scores)) else None,
        minimum_assigned=support,
    )
