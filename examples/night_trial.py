"""Create a simulated transit and a short booking at one of two hypothetical sites."""

import json
import random
import sys
from pathlib import Path


def prepare(output: Path) -> None:
    rng = random.Random(44032)
    residuals = []
    level = 0.0
    for _ in range(4000):
        level = 0.93 * level + rng.gauss(0, 270)
        residuals.append(round(level + rng.gauss(0, 1050), 3))
    history = dict(source="Simulated off-event residuals", cadence_s=60, residual_ppm=residuals)
    instrument = dict(
        band="r",
        diameter_m=0.6,
        zero_e_s_m2=2.5e9,
        mag=11,
        comparisons=[8, 11.2, 11.9],
        exposure_s=55,
        overhead_s=5,
        sky_e_s_pix=18,
        dark_e_s_pix=0.2,
        pixels=110,
        read_e=6,
        sky_pixels=900,
        linear_e=58000,
        peak_fraction=0.025,
        scintillation_factor=1.5,
        extinction=0.15,
        ramp_fraction=0.18,
        history=history,
    )
    western = dict(
        name="West ridge",
        lon=-111,
        lat=32,
        height_m=2000,
        zone="America/Phoenix",
        alt_min=30,
        sun_max=-12,
        moon_min=25,
        max_visit_min=180,
        slots=[
            ["2026-01-16T09:00Z", "2026-01-16T12:25Z"],
            ["2026-01-19T00:00Z", "2026-01-30T00:00Z"],
        ],
        instrument=instrument,
    )
    island = dict(
        western,
        name="Island",
        lon=-155.47,
        lat=19.8,
        height_m=3100,
        zone="Pacific/Honolulu",
        slots=[],
        instrument=dict(instrument, history=None),
    )
    clock = dict(
        epoch="2461056.993080055",
        period_days=3.17,
        pivot=0,
        covariance_days2=[[0.000004, -0.000002], [-0.000002, 0.000009]],
        duration_min=50,
        duration_error_min=1.2,
    )
    models = [
        dict(name="Reference period", cycles=[0, 1, 2], solution=clock),
        dict(
            name="Alternative count",
            cycles=[1],
            solution=dict(clock, period_days=2.914, covariance_days2=[[0.000004, 0], [0, 0.0005]]),
        ),
    ]
    plan = dict(
        format="night/1",
        kind="simulation",
        target="Example 184",
        clock="BJD_TDB",
        ra=185,
        dec=22,
        before_min=30,
        after_min=30,
        depth_ppm=2100,
        models=models,
        sites=[western, island],
    )
    check = [
        dict(model="Reference period", cycle=1, bjd_tdb="2461060.167", sigma_min=1.2),
        dict(model="Alternative count", cycle=1, bjd_tdb="2461059.998", sigma_min=1.2),
    ]
    output.mkdir(parents=True)
    for name, data in (("plan", plan), ("later", check)):
        (output / (name + ".json")).write_text(json.dumps(data, indent=2), encoding="utf-8")


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
