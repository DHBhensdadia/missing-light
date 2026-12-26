"""Synthetic orbits and matching counterfactuals, independent of product kernels."""

from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from .records import Record, publish

type Vector = NDArray[np.float64]
REGIMES = ("clear", "marginal", "red", "interrupted", "multiple")
SEED = 918451


def transit(
    t: Vector, exposure: Vector, p: float, epoch: float, k: float, b: float
) -> tuple[Vector, Record]:
    """Circular orbit around a solar twin. Integrate a uniformly bright star.

    Sample area on the companion with a sunflower lattice, tabulate obscuration
    against separation, and average over 25 shutter midpoints per observation.
    """
    axis = 215.032 * (p / 365.2569) ** (2 / 3)
    angle = np.arcsin(np.sqrt(((1 + k) ** 2 - b * b) / (axis**2 - b * b)))
    duration = p * angle / np.pi
    index = np.arange(8192) + 0.5
    distance = k * np.sqrt(index / len(index))
    phase = index * np.pi * (3 - np.sqrt(5))
    x, y = distance * np.cos(phase), distance * np.sin(phase)
    reach = np.sort(np.sqrt(1 - y * y) - x)
    theta = (
        2
        * np.pi
        / p
        * (t[:, None] - epoch + exposure[:, None] * ((np.arange(25) + 0.5) / 25 - 0.5))
    )
    z = np.hypot(axis * np.sin(theta), b * np.cos(theta))
    fraction = 1 - np.searchsorted(reach, z) / len(reach)
    loss = np.where(np.cos(theta) > 0, fraction, 0).mean(axis=1) * k**2 * 1e6
    truth = dict(
        period=p,
        epoch=epoch,
        hours=float(24 * duration),
        depth_ppm=float((reach >= b).mean() * k**2 * 1e6),
        impact=b,
    )
    return loss, truth


def simulate(seed: int, regime: str, i: int) -> Record:
    rng = np.random.default_rng(seed)
    cadence = 1 / 72
    t = np.arange(0, 12, cadence)
    t = t[(rng.random(len(t)) > 0.04) & ((t < 5.55) | (t > 6.05))]
    p = float(rng.uniform(1.45, 3.45))
    epoch = float(rng.uniform(0, p))
    b = float(rng.uniform(0.05, 0.6))
    if regime == "marginal" and i % 2:
        b = 0.99
    k = 0.034 if regime == "marginal" else 0.073
    if regime == "interrupted":
        # Half have no contact coverage. Apply exactly the same mask to the control.
        outside = np.abs((t - epoch + p / 2) % p - p / 2) > 0.13
        t = t[outside | ((t < 4) & (i % 2 == 1))]
    exp = np.full_like(t, cadence)
    error = np.full_like(t, 950.0)
    noise = rng.normal(size=len(t))
    if regime == "red":
        for j in range(1, len(t)):
            rho = np.exp(-(t[j] - t[j - 1]) / 0.05)
            noise[j] = rho * noise[j - 1] + np.sqrt(1 - rho * rho) * noise[j]
    flux = error * noise
    loss, signal = transit(t, exp, p, epoch, k, b)
    signals = [signal]
    if regime == "multiple":
        p2 = 3.23 if p < 2.3 else 1.68
        extra, second = transit(t, exp, p2, float(rng.uniform(0, p2)), 0.061, 0.4)
        signals.append(second)
        loss += extra
    return dict(
        group=str(seed),
        regime=regime,
        signals=signals,
        observed_samples=int((loss > 0).sum()),
        observations=[
            np.column_stack((t, flux, error, exp)),
            np.column_stack((t, flux - loss, error, exp)),
        ],
    )


def generate(folder: Path, repeats: int, seed: int = SEED) -> None:
    if not 1 <= repeats <= 50:
        raise ValueError("Use 1 to 50 systems per regime")
    groups = [
        simulate(seed + 100 * j + i, regime, i)
        for j, regime in enumerate(REGIMES)
        for i in range(repeats)
    ]
    publish(folder, groups, seed + 1000)
