"""Two mock surveys with a selection trough and an intrinsic deficit."""

import json
import sys
from pathlib import Path

import numpy as np


def block(start: float, end: float, cadence: int, duty: float) -> dict[str, float]:
    return dict(
        start=start,
        end=end,
        cadence_min=cadence,
        exposure_min=cadence * 0.9,
        duty=duty,
        white_ppm=450 * (10 / cadence) ** 0.5,
    )


def make(folder: Path) -> None:
    folder.mkdir()
    rng = np.random.default_rng(401)
    radius = np.round(0.86 * 1.3 ** np.arange(6), 6)
    periods = [3, 7, 15]
    groups = []
    candidates = []
    truth = []
    for s, name in enumerate(["Cool dwarfs", "Solar analogues"]):
        group = dict(
            name=name,
            eligible=[230000, 110000][s],
            searched=[60000, 95000][s],
            mass_sun=[0.61, 1.01][s],
            radius_sun=[0.59, 1.02][s],
            mass_log_sd=0.012,
            radius_log_sd=0.009,
            conditioning="given_transit",
            recovery=[],
            error_log_sd=0.08,
            wrong_host=0.18,
            radius_factor=0.73,
        )
        groups.append(group)
        rates = []
        for i in range(2):
            # Independent numerical average over log-uniform period and radius.
            p = np.geomspace(periods[i], periods[i + 1], 301)
            axis = (group["mass_sun"] * (p / 365.2569) ** 2) ** (1 / 3)
            for j in range(5):
                rate = [0.055, 0.036][s] * (0.22 if s == 1 and j == 2 else 1)
                rates.append(rate)
                efficiency = (
                    [0.57, 0.74, 0.23, 0.85, 0.89] if s == 0 else [0.51, 0.76, 0.79, 0.83, 0.9]
                )[j] * (1 - i * 0.2)
                group["recovery"].append([int(rng.binomial(4000, efficiency)), 4000])
                r = np.geomspace(radius[j], radius[j + 1], 301)
                transit = (group["radius_sun"] * 0.00465047 + r.mean() * 0.000042635) * np.mean(
                    1 / axis
                )
                expected = group["searched"] * rate * efficiency * transit
                reliability = 0.94
                for _ in range(rng.poisson(expected / reliability)):
                    size = float(rng.choice(r[1:-1]))
                    ambiguous = rng.random() < 0.1
                    hosts = [
                        dict(
                            group=name,
                            radius_earth=size,
                            probability=0.8 if ambiguous else 1,
                            error_log_sd=0.012,
                        )
                    ]
                    if ambiguous:
                        hosts.append(dict(hosts[0], radius_earth=size * 1.32, probability=0.2))
                    candidates.append(
                        dict(
                            id=f"Trial {len(candidates) + 1}",
                            period_days=float(rng.choice(p[1:-1])),
                            reliability=reliability,
                            hosts=hosts,
                        )
                    )
        truth.append(rates)

    forecast = dict(
        min_events=3,
        snr=7.1,
        cohort=[
            dict(
                group=g["name"],
                count=320,
                period_days=period,
                radius_earth=size,
                activity_ppm=noise,
            )
            for g in groups
            for period, size, noise in [(6, 1.4, 50), (12, 2.1, 100), (19, 2.7, 120)]
        ],
        current=[block(0, 10, 10, 0.93), block(12, 26, 10, 0.93)],
        extensions=[
            dict(name="Continuous visit", blocks=[block(60, 86, 10, 0.9)]),
            dict(name="Split return", blocks=[block(60, 73, 30, 0.8), block(110, 123, 30, 0.8)]),
            dict(name="Lost visit", blocks=[block(60, 86, 10, 0)]),
        ],
    )
    study = dict(
        format="population/1",
        kind="simulation",
        title="Two stellar samples",
        selection="Uniform subsamples within two synthetic stellar groups",
        calibration="Mock joint search and review injections per transiting cell",
        reliability="Synthetic exchangeable candidates with 6% expected contamination",
        seed=6170,
        draws=1024,
        period_days=periods,
        radius_earth=radius.tolist(),
        gap_index=2,
        groups=groups,
        candidates=candidates,
        forecast=forecast,
    )
    for title, record in (("study", study), ("truth", truth)):
        (folder / f"{title}.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    make(Path(sys.argv[1]))
