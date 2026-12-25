"""Generate visits using equal-area samples on the occulting disk."""

import json
import math
import sys
from pathlib import Path

import numpy as np


def simulate(
    hours: np.ndarray,
    seconds: float,
    k: float = 0.09,
    b: float = 0.43,
    axis: float = 9.14,
    u: float = 0.4,
    v: float = 0.2,
) -> np.ndarray:
    # Independent of the fit's star-centred annuli and integrated time table.
    radii = k * np.sqrt((np.arange(36) + 0.5) / 36)
    angle = (np.arange(144) + 0.5) * math.tau / 144
    x = (radii[:, None] * np.cos(angle)).ravel()
    y = (radii[:, None] * np.sin(angle)).ravel()
    dt = ((np.arange(21) + 0.5) / 21 - 0.5) * seconds / 3600
    result = []
    for h in hours:
        phase = (h + dt) * math.tau / (3.2 * 24)
        z = np.hypot(axis * np.sin(phase), b * np.cos(phase))
        if z.min() >= 1 + k:
            result.append(0.0)
            continue
        r2 = (z[:, None] + x) ** 2 + y * y
        limb = 1 - np.sqrt(np.maximum(0, 1 - r2))
        result.append(
            k * k * np.mean((r2 < 1) * (1 - u * limb - v * limb**2)) / (1 - u / 3 - v / 6)
        )
    return np.array(result)


def generate(root: Path) -> None:
    root.mkdir(parents=True)
    rng = np.random.default_rng(663)
    sources = []
    for cycle, seconds in enumerate([240, 360, 480, 300, 240]):
        h = np.arange(-5, 5 if cycle != 2 else 0.1, seconds / 3600) + seconds / 7200
        loss = simulate(h - (-0.06, 0.04, 0.0, 0.02, 0.0)[cycle], seconds)
        trend = 1 + 0.02 * cycle + h * (cycle - 2) * 0.0001
        flux = trend * (1 - 0.8 * loss + rng.normal(0, 0.00023, len(h)))
        samples = [
            dict(row=j, cadence=j, time=f"{1 + 3.2 * cycle + t / 24:.14f}", quality=0, flux=f)
            for j, (t, f) in enumerate(zip(h, flux, strict=True))
        ]
        table = dict(
            target="Simulated star",
            observation=f"Visit {cycle + 1}",
            product="synthetic",
            release="1",
            release_notes="Simulated aperture photometry",
            source_sha256=None,
            flux_column="SAP_FLUX",
            flux_unit="relative",
            reference_jd="2457000",
            time_scale="TDB",
            samples=samples,
        )
        path = root / f"visit-{cycle}.json"
        path.write_text(json.dumps(table), encoding="utf-8")
        sources.append(dict(table=path.name, mask=[], uncertainty_ppm=230, exposure_s=seconds))
    spec = dict(
        sources=sources,
        period_days=[2, 5],
        duration_hours=[2.7],
        depth_ppm=[100, 20000],
        density_g_cm3=[0.1, 5],
        drift_fraction=0.1,
        threshold=7,
    )
    stars = []
    hosts = []
    for name, r, m, lum in [("Solar analogue", 1.0, 1.0, 1.0), ("Larger star", 1.55, 1.1, 2.8)]:
        estimates = {
            key: dict(value=x, minus=x * 0.03, plus=x * 0.04)
            for key, x in [("radius", r), ("mass", m), ("luminosity", lum)]
        }
        stars.append(dict(id=name, reference="Simulated stellar solution", estimates=estimates))
        hosts.append(
            dict(
                name=name,
                fraction=0.8,
                star=dict(file="stars.json", tic=1, solution=name),
                limb=dict(
                    band="Synthetic", reference="Injected law", q1=[0.36, 0.025], q2=[1 / 3, 0.03]
                ),
            )
        )
    scenario = dict(
        target="Simulated star", band="Synthetic", state="auto", albedos=[0, 0.3, 0.7], hosts=hosts
    )
    for filename, obj in [
        ("train", spec),
        ("stars", dict(tic=1, solutions=stars)),
        ("hosts", scenario),
    ]:
        (root / f"{filename}.json").write_text(json.dumps(obj, indent=2), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new directory.")
    generate(Path(sys.argv[1]))
