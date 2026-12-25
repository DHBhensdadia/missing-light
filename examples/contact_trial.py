"""Generate simulated visits with known contacts, aperture dilution and one flare."""

import json
import math
import sys
from pathlib import Path
from random import Random


def generate(root: Path) -> None:
    root.mkdir(parents=True)
    rng = Random(60123)
    for name, hours, rise, fall, depth in [
        ("train", 2.633, 0.444, 0.444, 14618.6),
        ("long", 3.752, 1.433, 1.433, 14330.5),
        ("skew", 3.0, 0.35, 1.05, 8800.0),
        ("triangle", 3.0, 1.5, 1.5, 9000.0),
    ]:
        sources = []
        for k, seconds in enumerate([120, 300, 600, 180, 120] if name == "train" else [120]):
            samples = []
            for j in range(12 * 3600 // seconds):
                h = -6 + (j + 0.5) * seconds / 3600
                loss = 0.0
                for m in range(101):
                    u = h + ((m + 0.5) / 101 - 0.5) * seconds / 3600
                    loss += max(0.0, min(1.0, (u + hours / 2) / rise, (hours / 2 - u) / fall))
                flare = 1900 * math.exp(-(h - 2.3) / 0.09) if k == 3 and h >= 2.3 else 0
                flux = 1 + (38 * h + rng.gauss(0, 155) + flare - depth * loss / 101) * 1e-6
                day = 1 + 2.004 * k + h / 24
                samples.append(dict(row=j, cadence=j, time=f"{day:.14f}", quality=0, flux=flux))
            table = dict(
                target="Simulation " + name,
                observation=f"Visit {k + 1}",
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
            path = root / f"{name}-{k}.json"
            path.write_text(json.dumps(table), encoding="utf-8")
            sources.append(dict(table=path.name, mask=[], uncertainty_ppm=155, exposure_s=seconds))
        spec = dict(
            sources=sources,
            period_days=[0.99, 4.2],
            duration_hours=[hours],
            depth_ppm=[500, 20000],
            density_g_cm3=[0.4, 2.0],
            drift_fraction=0.08,
            threshold=7.0,
        )
        (root / f"{name}.json").write_text(json.dumps(spec), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new directory.")
    generate(Path(sys.argv[1]))
