"""Simulated star, two spot groups, flares, instrument modes and a shared eclipse."""

import json
import math
import sys
from pathlib import Path
from random import Random


def generate(directory: Path) -> None:
    directory.mkdir(parents=True)
    rng = Random(377)
    for name in ("active", "guide", "blend", "reserve"):
        samples = []
        for i in range(2400):
            t = i / 120
            phase = 2 * math.pi * t / 2.4
            loss = 0.004 if abs(math.remainder(t - 0.43, 1.2)) < 0.036 else 0
            common = 0.0016 * math.sin(2 * math.pi * t / 3.7) + 0.0009 * math.cos(t * 4)
            y = 1 + common + rng.gauss(0, 0.0003)
            if name == "active":
                y += 0.005 * math.sin(phase if i < 1200 else 2 * phase) - loss
                for k in (120, 553, 1390, 1801, 2219):
                    if i >= k:
                        y += 0.013 * math.exp(-(i - k) / 2.4)
            elif name in ("blend", "reserve"):
                y -= 2 * loss
            samples.append(
                dict(row=i, cadence=i, time=f"{t:.10f}", quality=int(1160 <= i < 1240), flux=y)
            )
        data = dict(
            target=f"Simulated {name}",
            observation="two visits",
            product="artificial",
            release="1",
            release_notes="Development example only",
            source_sha256=None,
            flux_column="SAP_FLUX",
            flux_unit="relative",
            time_scale="TDB",
            reference_jd="2457000",
            samples=samples,
        )
        (directory / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
    grid = dict(periods=[i / 200 for i in range(160, 321)], hours=1.8, capacity=10, threshold=12)
    (directory / "grid.json").write_text(json.dumps(grid), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new directory.")
    generate(Path(sys.argv[1]))
