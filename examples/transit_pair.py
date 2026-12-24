"""Two synthetic overlapping signals and a separate visit for prediction checks."""

import json
import math
import sys
from pathlib import Path
from random import Random


def loss(t: float, period: float, hours: float, depth: float) -> float:
    # Independent smooth ingress and a radially darkened small-planet chord.
    u = abs(math.remainder(t - 0.287, period)) * 48 / hours
    if u >= 1:
        return 0.0
    ingress = min(1.0, (1 - u) * 6)
    return depth * ingress * (0.58 + 0.42 * math.sqrt(1 - u * u))


def generate(root: Path) -> None:
    root.mkdir(parents=True)
    rng = Random(5278)
    sources = []
    for visit, start in enumerate([0, 8, 17], 1):
        exposure = 0.01 if visit != 2 else 0.008
        samples = []
        for i in range(500):
            t = start + i / 100
            dip = 0.0
            for k in range(-10, 11):
                at = t + k * exposure / 21
                dip += loss(at, 0.5623, 0.95, 3900) + loss(at, 0.9314, 1.32, 1750)
            value = 1 + (rng.gauss(0, 440) - dip / 21) * 1e-6
            samples.append(
                dict(row=i, cadence=i, time=f"{t:.2f}", quality=int(170 <= i < 192), flux=value)
            )
        table = dict(
            target="Synthetic pair",
            observation=f"Visit {visit}",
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
        name = f"visit-{visit}.json"
        (root / name).write_text(json.dumps(table), encoding="utf-8")
        sources.append(dict(table=name, exposure_s=exposure * 86400, uncertainty_ppm=440, mask=[]))
    plan = dict(
        sources=sources[:2],
        period_days=[0.5, 1.0],
        duration_hours=[0.95, 1.32],
        depth_ppm=[1000, 10000],
        drift_fraction=0.16,
        threshold=8,
    )
    (root / "search.json").write_text(json.dumps(plan), encoding="utf-8")
    (root / "later.json").write_text(json.dumps(dict(sources=sources[2:])), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new directory.")
    generate(Path(sys.argv[1]))
