"""Synthetic sparse visits, a partial event, an instrumental ramp and timing shifts."""

import json
import math
import sys
from pathlib import Path
from random import Random


def dip(t: float, width: float) -> float:
    u = abs(t) * 2 / width
    return min(1.0, max(0.0, (1 - u) * 6)) * (0.6 + 0.4 * math.sqrt(max(0.0, 1 - u * u)))


def loss(name: str, t: float) -> float:
    if name == "timing":
        k = math.floor(t / 1.5)
        shift = (0, 1, 2, 1, 0, -1, -2, -1)[k] / 48
        return 1900 * dip(t - (0.75 + 1.5 * k + shift), 0.1)
    if name == "ramp":
        return max(0.0, t - 0.86) * 30000
    if name == "partial":
        return 3600 * dip(t - 1.0, 0.3)
    return 3100 * dip(min((t - 1, t - 13), key=abs), 0.1)


def generate(root: Path) -> None:
    root.mkdir(parents=True)
    rng = Random(61293)
    for name, windows in {
        "pair": [(0.0, 2.0), (6.0, 8.0), (12.0, 14.0)],
        "partial": [(0.0, 0.985)],
        "ramp": [(0.0, 0.985)],
        "timing": [(0.0, 12.0)],
    }.items():
        sources = []
        for j, (start, end) in enumerate(windows):
            samples = []
            for i in range(round((end - start) * 200)):
                day = start + i / 200

                value = sum(loss(name, day + k * 0.005 / 15) for k in range(-7, 8)) / 15
                flux = 1 + (rng.gauss(0, 270) + 120 * (day - start) - value) * 1e-6
                samples.append(dict(row=i, cadence=i, time=f"{day:.3f}", quality=0, flux=flux))
            table = dict(
                target="Simulation " + name,
                observation=f"Visit {j + 1}",
                product="synthetic",
                release="1",
                release_notes="Development exercise",
                source_sha256=None,
                flux_column="flux",
                flux_unit="relative",
                reference_jd="2457000",
                time_scale="TDB",
                samples=samples,
            )
            path = root / f"{name}-{j}.json"
            path.write_text(json.dumps(table), encoding="utf-8")
            sources.append(dict(table=path.name, exposure_s=432, uncertainty_ppm=270, mask=[]))
        spec = dict(
            sources=sources,
            threshold=7,
            duration_hours=[1.8, 2.4, 3.0] if name in ("pair", "timing") else [3.6, 7.2, 10.8],
            period_days=[3.5, 12.5] if name == "pair" else [1.0, 4.0],
            density_g_cm3=[0.3, 2.0],
            drift_fraction=0.08,
            depth_ppm=[1000, 6000],
        )
        (root / f"{name}.json").write_text(json.dumps(spec), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new directory.")
    generate(Path(sys.argv[1]))
