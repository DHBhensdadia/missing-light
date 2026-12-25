"""Matched-depth eclipse controls, variability and disturbances on a common clock."""

import json
import math
import sys
from pathlib import Path

import numpy as np

from missing_light.trial_models import overlap

CASES = ("graze", "binary", "alternating", "wave", "active", "artifact", "quiet", "weak")


def chord(hours: float, radius: float, impact: float) -> float:
    # Uniform disks at constant projected speed, averaged over a ten-minute exposure.
    scale = ((1 + radius) ** 2 - impact**2) / 1.5**2
    return sum(
        overlap(math.sqrt(impact**2 + scale * (hours + i / 108) ** 2), radius) for i in range(-8, 9)
    ) / (17 * overlap(impact, radius))


def generate(root: Path, case: str, seed: int = 327, correlation: float = 0.35) -> Path:
    if case not in CASES:
        raise ValueError(case)
    root.mkdir(parents=True)
    rng = np.random.default_rng(seed)
    sources = []
    for sector, cycles in enumerate([[-2, -1, 1, 2], [4, 5, 6, 7]]):
        rows = []
        for c in cycles:
            noise = 0.0
            for j in range(288):
                h = (j - 143.5) / 6
                t = c * 2 + h / 24
                noise = correlation * noise + math.sqrt(1 - correlation**2) * rng.normal()
                y = noise * 190
                loss = chord(h, 0.08, 1.01) if case == "graze" else chord(h, 0.32, 0.84)
                if case in ("graze", "binary", "active"):
                    y -= 2600 * loss
                if case == "weak":
                    y -= 155 * loss
                if case == "artifact" and c == 4:
                    y -= 12000 * loss
                if case == "alternating":
                    y -= (2900 if c % 2 == 0 else 1200) * loss
                if case == "binary":
                    y -= 950 * max(0, 1 - abs((h + 15.84) / 1.45))
                    y += 690 * max(0, 1 - abs((h - 13.92) / 1.7))
                if case == "wave":
                    y -= 1700 * math.cos(math.tau * t / 2)
                if case == "active":
                    angle = math.tau * t / 3.37
                    y += 1150 * math.sin(angle) + 480 * math.cos(angle) * loss
                    if c in (-1, 5):
                        y += 1850 * math.exp(-0.5 * ((h - 0.25) / 0.18) ** 2)
                rows.append(
                    dict(
                        row=len(rows),
                        cadence=len(rows),
                        time=f"{5 + t:.14f}",
                        quality=0,
                        flux=1 + float(y) * 1e-6,
                    )
                )
        table = dict(
            target=f"Simulated · {case}",
            observation=f"Series {sector + 1}",
            product="synthetic",
            release="1",
            release_notes="Synthetic photometry",
            source_sha256=None,
            flux_column="SAP_FLUX",
            flux_unit="relative",
            reference_jd="2457000",
            time_scale="TDB",
            samples=rows,
        )
        filename = f"sector-{sector}.json"
        (root / filename).write_text(json.dumps(table), encoding="utf-8")
        sources.append(dict(table=filename, mask=[], uncertainty_ppm=190, exposure_s=600))
    spec = dict(
        sources=sources,
        period_days=[1, 5],
        duration_hours=[3],
        depth_ppm=[50, 20000],
        density_g_cm3=[0.1, 5],
        drift_fraction=0.1,
        threshold=7,
    )
    path = root / "spec.json"
    path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    return path


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new directory.")
    for case in CASES:
        generate(Path(sys.argv[1]) / case, case)
