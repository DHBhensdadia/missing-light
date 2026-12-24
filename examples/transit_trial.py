"""Generate two simulated noise backgrounds with gaps for a development trial."""

import json
import math
import sys
from pathlib import Path
from random import Random


def generate(directory: Path) -> None:
    directory.mkdir(parents=True)
    rng = Random(741)
    sources = []
    for name in ("north", "south"):
        samples = []
        noise = 0.0
        for i in range(1600):
            t = i / 200
            noise = 0.55 * noise + rng.gauss(0, 0.00045)
            flare = 0.015 * math.exp(-(i - 513) / 6) if 513 <= i < 550 else 0.0
            flux = 1 + noise + flare
            samples.append(
                dict(row=i, cadence=i, time=f"{t:.4f}", flux=flux, quality=int(700 <= i <= 764))
            )
        data = dict(
            target=f"Simulated {name}",
            observation="simulation",
            product="correlated noise",
            release="1",
            release_notes="Simulated demonstration only",
            time_scale="TDB",
            reference_jd="2457000",
            flux_column="flux",
            flux_unit="relative",
            source_sha256=None,
            samples=samples,
        )
        (directory / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
        sources.append(
            dict(
                table=f"{name}.json",
                stage="simulated",
                group=name,
                exposure_s=420,
                draw=dict(
                    period=[1, 1] if name == "north" else [1.25, 1.25],
                    phase=[0.25, 0.6],
                    radius=[0.067, 0.084],
                    impact=[0.1, 0.7],
                    density=[1.3, 1.5],
                    fraction=[0.8, 1.0],
                ),
            )
        )
    search = dict(periods=[i / 200 for i in range(150, 301)], hours=1.8, threshold=7, capacity=14)
    spec = dict(seed=199, block=24, search=search, sources=sources)
    (directory / "trial.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new directory.")
    generate(Path(sys.argv[1]))
