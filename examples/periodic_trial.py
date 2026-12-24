"""Two observing visits with gaps and a periodic dip between grid points."""

import json
import sys
from pathlib import Path
from random import Random


def generate(directory: Path) -> None:
    directory.mkdir(parents=True)
    rng = Random(733)
    sources = []
    for visit, start in enumerate((0, 12)):
        samples = []
        errors = []
        for i in range(900):
            t = start + i / 100
            sigma = 510 if i % 7 else 1100
            phase = (t - 0.41) / 1.713
            loss = 3200 if abs(phase - round(phase)) * 1.713 < 0.04 else 0
            bad = visit == 0 and (209 <= i <= 213 or 378 <= i <= 391)
            samples.append(
                dict(
                    row=i,
                    cadence=i,
                    time=f"{t:.2f}",
                    quality=int(bad),
                    flux=1 + (rng.gauss(0, sigma) - loss) * 1e-6,
                )
            )
            errors.append(sigma)
        table = dict(
            target="Simulated transit",
            observation=f"Visit {visit + 1}",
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
        name = f"visit-{visit + 1}.json"
        (directory / name).write_text(json.dumps(table), encoding="utf-8")
        sources.append(dict(table=name, exposure_s=864, uncertainty_ppm=errors, mask=[]))
    spec = dict(
        sources=sources,
        period_days=[0.77, 3.7],
        duration_hours=[1.44, 1.92, 2.4],
        density_g_cm3=[0.6, 2.1],
        depth_ppm=[1800, 10000],
        drift_fraction=0.12,
        threshold=8,
    )
    (directory / "search.json").write_text(json.dumps(spec), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new directory.")
    generate(Path(sys.argv[1]))
