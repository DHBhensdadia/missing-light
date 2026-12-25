"""Local transit shapes in hours, with exposure averages and joint derivatives."""

from dataclasses import dataclass

import numpy as np

from .activity import Vector


def edges(params: Vector) -> tuple[Vector, Vector]:
    """Outer midpoint, total duration, flat fraction and signed side imbalance."""
    mid, width, flat, skew = params
    u, v = (1 - flat) * (0.5 - skew), (1 - flat) * (0.5 + skew)
    at = np.array([-0.5, u - 0.5, 0.5 - v, 0.5])
    jac = np.array(
        [
            [1, at[0], 0, 0],
            [1, at[1], width * (skew - 0.5), -width * (1 - flat)],
            [1, at[2], width * (skew + 0.5), -width * (1 - flat)],
            [1, at[3], 0, 0],
        ]
    )
    return mid + width * at, jac


def ramp(t: Vector, exp: Vector, a: float, b: float) -> tuple[Vector, Vector, Vector]:
    """Mean of a unit ramp and its endpoint derivatives over each exposure."""
    duration = b - a
    low = t - exp / 2
    high = t + exp / 2
    left = np.maximum(low, a)
    right = np.minimum(high, b)
    overlap = np.maximum(0, right - left) / exp
    phase = np.clip(((left - a) + (right - a)) / (2 * duration), 0, 1)
    avg = overlap * phase + np.clip((high - b) / exp, 0, 1)
    return avg, -overlap * (1 - phase) / duration, -overlap * phase / duration


def profile(t: Vector, exp: Vector, params: Vector, samples: int = 0) -> tuple[Vector, Vector]:
    """Exact integral by default. Positive samples request a midpoint quadrature audit."""
    contacts, jac = edges(params)
    a, b, c, d = contacts
    if samples:
        x = t[:, None] + exp[:, None] * ((np.arange(samples) + 0.5) / samples - 0.5)
        rise = np.clip((x - a) / (b - a), 0, 1)
        fall = np.clip((x - c) / (d - c), 0, 1)
        first = ((x > a) & (x < b)) / (b - a)
        last = ((x > c) & (x < d)) / (d - c)
        deriv = np.column_stack(
            [
                np.mean(v, axis=1)
                for v in (first * (rise - 1), -first * rise, last * (1 - fall), last * fall)
            ]
        )
        return (rise - fall).mean(axis=1), deriv @ jac
    up, da, db = ramp(t, exp, a, b)
    down, dc, dd = ramp(t, exp, c, d)
    return up - down, np.column_stack((da, db, -dc, -dd)) @ jac


@dataclass
class Samples:
    time: Vector
    exposure: Vector
    flux: Vector
    sigma: Vector
    width: float

    def linear(self, shape: Vector) -> tuple[Vector, Vector, Vector]:
        design = np.column_stack((np.ones_like(self.time), self.time, -shape))
        x = design / self.sigma[:, None]
        coef = np.linalg.lstsq(x, self.flux / self.sigma, rcond=1e-10)[0]
        residual = (self.flux - design @ coef) / self.sigma
        return coef, residual, x


@dataclass
class Fit:
    params: Vector
    active: list[int]
    coef: Vector
    residual: Vector
    design: Vector
    loss: Vector
    converged: bool

    @property
    def chi(self) -> float:
        return float(self.residual @ self.residual)

    def covariance(self) -> Vector | None:
        """Return joint covariance in the full parameter coordinates."""
        sizes = np.linalg.norm(self.design, axis=0)
        if np.any(sizes < 1e-12):
            return None
        _, s, v = np.linalg.svd(self.design / sizes, full_matrices=False)
        if s[-1] < s[0] * 1e-6 or len(s) != len(sizes):
            return None
        inverse = (v.T / s) / sizes[:, None]
        result = np.zeros((7, 7))
        use = [0, 1, 2, *[3 + i for i in self.active]]
        result[np.ix_(use, use)] = inverse @ inverse.T
        return result


def fit(
    data: Samples,
    initial: Vector,
    *,
    asymmetric: bool = False,
    fixed: bool = False,
    grazing: bool = False,
    samples: int = 0,
) -> Fit:
    """Profile out intercept, slope and depth at each bounded Gauss-Newton step."""
    w = data.width
    lower = [-0.50 * w, 0.50 * w, 0, -0.42]
    upper = [0.50 * w, 1.65 * w, 0.98, 0.42]
    active = [1]
    params = initial.copy()
    if fixed:
        params[0] = 0
    else:
        active.append(0)
    if grazing:
        params[2] = 0
    else:
        active.append(2)
    if asymmetric:
        active.append(3)
    else:
        params[3] = 0

    def evaluate(v: Vector) -> Fit:
        y, j = profile(data.time, data.exposure, v, samples)
        coef, residual, x = data.linear(y)
        design = np.column_stack((x, -coef[2] * j[:, active] / data.sigma[:, None]))
        return Fit(v, active, coef, residual, design, y, False)

    best = evaluate(params)
    damping = 1e-4
    for _ in range(45):
        x = best.design
        norms = np.maximum(1e-10, np.linalg.norm(x, axis=0))
        normal = (x / norms).T @ (x / norms)
        rhs = (x / norms).T @ best.residual
        step = np.linalg.solve(normal + damping * np.eye(len(rhs)), rhs) / norms
        proposal = best.params.copy()
        proposal[active] += step[3:]
        proposal = np.clip(proposal, lower, upper)
        test = evaluate(proposal)
        improvement = best.chi - test.chi
        if improvement >= 0:
            best = test
            damping = max(damping * 0.25, 1e-9)
            if improvement <= 1e-10 * (1 + best.chi):
                best.converged = True
                break
        else:
            damping *= 8
            if damping > 1e9:
                break
    return best


def symmetric(data: Samples) -> Fit:
    """Try both sharp and extended slopes, plus off-centre starts."""
    w = data.width
    candidates = []
    for offset, flat in [(0, 0.65), (0, 0.15), (-0.25, 0.5), (0.25, 0.5)]:
        candidates.append(fit(data, np.array([offset * w, w, flat, 0.0])))
    return min(candidates, key=lambda f: f.chi if f.coef[2] > 0 else float("inf"))
