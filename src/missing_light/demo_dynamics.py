"""Synthetic three-body timings and moving-host photometry, independent of the fitter."""

import json
import math
from decimal import Decimal
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

Vector = NDArray[np.float64]

PERIODS = np.array([4.0, 8.3])
OFFSETS = np.array([0.0, 1.6])
EPOCH = Decimal(2457600)


def crossings(subdivision: int = 2) -> list[list[float]]:
    """Cartesian star and planets advanced by classical RK4 in an inertial frame."""
    mu = np.array([1.3271244e20, 10 * 3.986004e14, 16 * 3.986004e14]) * 86400**2 / 149597870700.0**3
    n = math.tau / PERIODS
    a = np.cbrt((mu[0] + mu[1:]) / n**2)
    h = 1 / (64 * subdivision)
    start = -0.64
    phase = n * (start - OFFSETS)
    state = np.zeros((3, 4))
    state[1:, :] = np.stack(
        [a * np.sin(phase), a * np.cos(phase), a * n * np.cos(phase), -a * n * np.sin(phase)],
        axis=1,
    )

    def derivative(v: Vector) -> Vector:
        sep = v[None, :, :2] - v[:, None, :2]
        d2 = (sep**2).sum(axis=2) + np.eye(3)
        return np.column_stack((v[:, 2:], ((mu / d2**1.5)[:, :, None] * sep).sum(axis=1)))

    series: list[list[float]] = [[], []]
    for i in range(12900 * subdivision):
        k = derivative(state)
        k2 = derivative(state + k * h / 2)
        m = derivative(state + k2 * h / 2)
        end = state + h * (k + 2 * k2 + 2 * m + derivative(state + m * h)) / 6
        for j, rows in enumerate(series, 1):
            x = state[j, 0] - state[0, 0]
            y = end[j, 0] - end[0, 0]
            if x < 0 <= y and end[j, 1] > end[0, 1]:
                rows.append(start + (i - x / (y - x)) * h)
        state = end
    return [series[0][:50], series[1][:24]]


def binary_flux(t: Vector) -> tuple[Vector, Vector]:
    """Use uniform disk samples for the small occultor and smooth stellar eclipses."""
    sample = t[:, None] + np.linspace(-0.5, 0.5, 31) * 600 / 86400
    axis = np.cbrt(1.3271244e20 * 1.7 * (86400 * np.array([3.6, 19.3]) / math.tau) ** 2) / 6.957e8
    sep = axis[0] * np.sin(sample * math.tau / 3.6)
    phase = (sample - 3.0) * math.tau / 19.3
    x = axis[1] * np.sin(phase)
    losses = np.zeros_like(x)
    i = np.arange(1500)
    phi = i * math.pi * (3 - math.sqrt(5))
    r = 0.09 * np.sqrt((i + 0.5) / len(i))
    u, v = r * np.cos(phi), r * np.sin(phi)
    for f, radius, host in [(0.7, 1.0, -0.7 / 1.7 * sep), (0.3, 0.7, sep / 1.7)]:
        d = abs(x - host)
        use = (np.cos(phase) > 0) & (d < radius + 0.09)
        for part in np.array_split(np.flatnonzero(use), 40):
            covered = (d.flat[part][:, None] + u) ** 2 + v * v <= radius * radius
            losses.flat[part] += f * (0.09 / radius) ** 2 * covered.mean(axis=1)
    eclipse = 0.18 * np.maximum(0, 1 - (sep / 1.7) ** 2) ** 1.5
    return losses.mean(axis=1), eclipse.mean(axis=1)


def example(root: Path) -> None:
    root.mkdir(parents=True)
    rng = np.random.default_rng(35078)

    def write(name: str, data: object) -> None:
        (root / (name + ".json")).write_text(json.dumps(data, indent=2), encoding="utf-8")

    common = dict(kind="simulation", clock="BJD_TDB")
    planets = []
    for j, times in enumerate(crossings()):
        name = ["Inner", "Outer"][j]
        events = []
        for i, instant in enumerate(times):
            spot = i in (6, 27)
            correction = 4.5 if 11 <= i < 18 else 0.0
            share = 0.93 if i % 2 else 0.76
            date = EPOCH + Decimal(
                str(instant + (rng.normal(0, 0.45) + spot * 5 - correction) / 1440)
            )
            events.append(
                dict(
                    cycle=i,
                    source=f"{name} visit {i}",
                    setting=["Wide", "Narrow"][i % 2],
                    correction_min=correction,
                    clock_sigma_min=0.05,
                    spot=spot,
                    share=share,
                    share_sigma=0.002,
                    measurement=dict(
                        bjd_tdb=format(date, ".14f"),
                        sigma_min=0.45,
                        depth=[(7100 + 500 * j + spot * 900) * share + rng.normal(0, 45), 45],
                        duration=[
                            143
                            + 30 * j
                            + 4 * instant / 365.25
                            + spot * 8
                            + 0.6 * (i % 2)
                            + rng.normal(0, 0.4),
                            0.4,
                        ],
                    ),
                )
            )
        planets.append(
            dict(
                name=name,
                epoch=str(EPOCH + Decimal(str(OFFSETS[j]))),
                period_days=PERIODS[j],
                events=events,
            )
        )
    families = []
    for name, m1, m2, e in [
        ("Circular", 10, 16, 0),
        ("Near circular", 10.05, 15.96, 0.00012),
        ("Lighter", 5, 9, 0),
        ("Eccentric", 8, 14, 0.019),
    ]:
        families.append(
            dict(
                name=name,
                elements=[
                    dict(mass_earth=m1, e=e, omega_deg=0),
                    dict(mass_earth=m2, e=e, omega_deg=90 if e else 0),
                ],
            )
        )
    write(
        "timing",
        dict(
            **common,
            format="variations/1",
            target="Pair 18",
            planets=planets,
            train_through=str(EPOCH + 150),
            dynamics=dict(star_sun=1, families=families),
        ),
    )

    t = np.arange(0.0, 88.0, 1 / 120)
    loss, eclipse = binary_flux(t)
    flux = 1.0 - loss - eclipse + rng.normal(0, 0.0008, len(t))
    target = "Binary 72"
    write(
        "field",
        dict(
            target=target,
            observation="Wide",
            product="synthetic",
            release="lab",
            release_notes="Injected moving crossings",
            source_sha256=None,
            flux_column="ratio",
            flux_unit="relative",
            time_scale="TDB",
            reference_jd=str(EPOCH),
            samples=[
                dict(row=k, cadence=k, time=f"{time:.14f}", flux=flux[k], quality=0)
                for k, time in enumerate(t)
            ],
        ),
    )
    write(
        "binary",
        dict(
            **common,
            format="binary/1",
            target=target,
            table="field.json",
            mask=[],
            epoch=str(EPOCH),
            period_days=3.6,
            masses_sun=[1, 0.7],
            radii_sun=[1, 0.7],
            primary_share=0.7,
            planet_radius_sun=0.09,
            exposure_s=600,
            noise_ppm=800,
            guard_min=20,
            periods_days=[18.0, 18.9, 19.1, 19.3, 19.5, 19.7],
            offsets_days=[0.0, 2.6, 2.8, 3.0, 3.2, 3.4],
        ),
    )
