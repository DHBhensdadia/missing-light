"""Generate a blended eclipse, a variable field and two catalogue challenges."""

import json
import runpy
import sys
from pathlib import Path

import numpy as np


def generate(root: Path) -> None:
    stamp = runpy.run_path(str(Path(__file__).with_name("pixel_study.py")))["generate"]
    stamp(root)
    stamp(root / "variable", variable_hours=1.15)
    scene = json.loads((root / "blend.json").read_text())
    stars = scene["scene"]["stars"]
    # The simulated ground coordinates have been referred to the stamp epoch.
    stars[2].update(pm_ra_cosdec=0, pm_dec=0)
    (root / "field.json").write_text(json.dumps(scene, indent=2))
    curves = []
    rng = np.random.default_rng(49)
    for j, a in enumerate(stars):
        samples = []
        for k in (-320, -272):
            for t in np.arange(-34, 35) * 0.08:
                if j == 2 and abs(t) < 1:
                    continue
                depth = 0.63 if j == 1 and abs(t) < 0.725 else 0
                y = 1 - depth + rng.normal(0, 0.006)
                samples.append([f"{2459000 + k * 2.2 + t / 24:.12f}", y, 0.006, 45])
        curves.append(
            dict(
                id=a["id"],
                source="Simulated survey",
                captured="2025-01-01",
                band="r",
                scale=1.0,
                scale_error=0.02,
                ra=a["ra"] if j else 0.004,
                dec=a["dec"],
                resolution_arcsec=1.5,
                clock="BJD_TDB",
                samples=samples,
            )
        )
    cfg = dict(
        study="field.json",
        period_days=2.2,
        epoch_error_min=0.2,
        period_error_s=0.04,
        correlation=0,
        duration_error_min=1,
        impact=0.1,
        variability_hours=None,
        hosts=[
            dict(
                id="Target",
                radius_solar=1.0,
                radius_error=0.03,
                density_kg_m3=1400,
                density_error=130,
            ),
            dict(
                id="Companion",
                radius_solar=0.4,
                radius_error=0.02,
                density_kg_m3=8500,
                density_error=1200,
            ),
        ],
        ground=curves,
    )

    def write(name: str, **changes: object) -> None:
        (root / f"{name}.json").write_text(json.dumps({**cfg, **changes}, indent=2))

    write("localize")
    write("periodic", study="variable/blend.json", ground=[], variability_hours=1.15)
    write("moving", study="crossing.json", ground=[])
    stars.pop(1)
    (root / "omitted.json").write_text(json.dumps(scene))
    write("missing", study="omitted.json", ground=[], hosts=cfg["hosts"][:1])
    stars.insert(1, {**stars[0], "id": "Companion"})
    (root / "coincident.json").write_text(json.dumps(scene))
    write("unresolved", study="coincident.json", ground=[])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new output directory.")
    generate(Path(sys.argv[1]))
