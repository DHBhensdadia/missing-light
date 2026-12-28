"""Reproducible synthetic data for the workspace and the command-line examples."""

import hashlib
import json
import math
from hashlib import sha256
from pathlib import Path
from random import Random
from typing import Any

import numpy as np
from astropy.io import fits  # type: ignore[import-untyped]

from .demo_fields import stamp
from .evidence import Document

type Data = dict[str, Any]


def write(path: Path, data: Data) -> str:
    raw = (json.dumps(data, indent=2) + "\n").encode()
    with path.open("xb") as output:
        output.write(raw)
    return sha256(raw).hexdigest()


def cohort(directory: Path) -> None:
    directory.mkdir(parents=True)
    records = []
    for index in range(4):
        target = f"star-{index}"
        key = f"series-{index}"
        samples = []
        for row in range(481):
            # Half-hour sampling. The final series has two distinct imposed clocks.
            flux = 1000 + ((row * 7 + index) % 11 - 5) / 10
            if index == 3:
                if row % 96 in (23, 24, 25):
                    flux -= 3
                if row % 144 in (47, 48, 49):
                    flux -= 6
            samples.append(
                {"row": row, "cadence": row, "time": f"{row / 48:.15f}", "flux": flux, "quality": 0}
            )
        table = write(
            directory / f"{key}.json",
            {
                "target": target,
                "observation": key,
                "product": "synthetic",
                "release": "1",
                "release_notes": "Illustrative signals only",
                "source_sha256": None,
                "time_scale": "TDB",
                "reference_jd": "2457000",
                "flux_column": "flux",
                "flux_unit": "counts",
                "samples": samples,
            },
        )
        records.append(
            {
                "id": key,
                "target": target,
                "sector": index + 1,
                "start_bjd": "2457000",
                "end_bjd": "2457010",
                "known": False,
                "sha256": table,
                "neighbors": [],
                "parents": [],
            }
        )

    early = {
        "source": "simulated study",
        "available": "2020-01-01",
        "disposition": "CP",
        "host": "star-3",
    }
    correction = {
        "source": "simulated reassessment",
        "available": "2021-01-01",
        "disposition": "FP",
        "host": None,
    }
    signals = []
    alerts = []
    for name, epoch, period in [("a", "2457000.5", "2"), ("b", "2457001", "3")]:
        clock = {"period_days": period, "epoch_bjd": epoch}
        signals.append(
            {
                "id": name,
                "target": "star-3",
                **clock,
                "duration_hours": "1.5",
                "available": "2020-01-01",
                "source": "synthetic clock",
                "claims": [early] if name == "a" else [early, correction],
            }
        )
        alerts.append({"id": f"alert-{name}", "observation": "series-3", **clock, "planet": True})
    snapshot = write(
        directory / "study.json",
        {
            "schema": 1,
            "captured": "2022-01-01",
            "as_of": "2022-01-01",
            "first_blind_sector": 4,
            "clock": "BJD_TDB",
            "observations": records,
            "signals": signals,
        },
    )
    write(directory / "alerts.json", {"snapshot": snapshot, "role": "blind", "alerts": alerts})


def trial(directory: Path) -> None:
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


def controls() -> Document:
    rng = Random(519)
    roster = [dict(id=str(i), regime="short" if i < 4 else "long") for i in range(8)]
    replicas = []
    for run in range(32):
        common = rng.random() < 0.25
        peaks = []
        for i in range(8):
            shared = common and i in (1, 2, 6)
            score = 8 + 2 * rng.random() if shared else 3 + abs(rng.gauss(0, 1.5))
            peaks.append(
                dict(search=str(i), event="shared" if shared else f"local-{i}", score=score)
            )
        replicas.append(dict(id=str(run), peaks=peaks))
    return dict(
        source="Synthetic maxima with occasional shared detector excursions",
        sector=1,
        thresholds=[5, 7, 9, 11],
        searches=roster,
        replicas=replicas,
    )


def sensitivity(root: Path) -> None:
    stamp(root, loss=0, companion_rate=2600)
    # Reuse the synthetic noisy images at a slower simulated cadence.
    with fits.open(root / "blend-tp.fits") as hdus:
        pixels = hdus["PIXELS"]
        pixels.data["TIME"] = 2000 + (pixels.data["TIME"] - 2000) * 4
        pixels.header["TIMEDEL"] = 1 / 120
        for hdu in hdus:
            hdu.add_checksum(when="Synthetic example")
        hdus.writeto(root / "field.fits")
    study = json.loads((root / "blend.json").read_bytes())
    study.update(pixels="field.fits", light=None, hours=6, masks=[])
    (root / "field.json").write_text(json.dumps(study, indent=2), encoding="utf-8")
    cells = [
        [p, k, 12]
        for p in [0.3, 0.4, 0.5, 0.7, 0.9]
        for k in [0.015, 0.03, 0.06, 0.12, 0.28]
        if (p, k) != (0.9, 0.28)
    ]
    cells.append([0.9, 0.35, 3])
    plan = dict(
        study="field.json",
        seed=2205,
        exposure_s=600,
        inject_sigma=0.72,
        search=dict(periods=[i / 100 for i in range(25, 96)], hours=1, threshold=6, capacity=2),
        queue=[10, 7],
        survey=controls(),
        slices=[
            dict(star="Target", impact=0.2, density=4, activity_ppm=320, cells=cells),
            dict(
                star="Companion",
                impact=0.2,
                density=5,
                activity_ppm=740,
                cells=[[p, k, 10] for p in [0.3, 0.4, 0.5] for k in [0.06, 0.16, 0.28]],
            ),
            dict(
                star="Target",
                impact=1.04,
                density=4,
                activity_ppm=320,
                cells=[[0.4, k, 10] for k in [0.03, 0.12, 0.18]],
            ),
        ],
    )
    (root / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")


def block(start: float, end: float, cadence: int, duty: float) -> dict[str, float]:
    return dict(
        start=start,
        end=end,
        cadence_min=cadence,
        exposure_min=cadence * 0.9,
        duty=duty,
        white_ppm=450 * (10 / cadence) ** 0.5,
    )


def survey(folder: Path) -> None:
    folder.mkdir()
    rng = np.random.default_rng(401)
    radius = np.round(0.86 * 1.3 ** np.arange(6), 6)
    periods = [3, 7, 15]
    groups = []
    candidates: list[Document] = []
    truth = []
    for s, name in enumerate(["Cool dwarfs", "Solar analogues"]):
        group: Document = dict(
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


def simulate(
    hours: np.ndarray[Any, Any],
    seconds: float,
    k: float = 0.09,
    b: float = 0.43,
    axis: float = 9.14,
    u: float = 0.4,
    v: float = 0.2,
) -> np.ndarray[Any, Any]:
    # Independent of the fit's star-centred annuli and integrated time table.
    radii = k * np.sqrt((np.arange(36) + 0.5) / 36)
    angle = (np.arange(144) + 0.5) * math.tau / 144
    x = (radii[:, None] * np.cos(angle)).ravel()
    y = (radii[:, None] * np.sin(angle)).ravel()
    dt = ((np.arange(21) + 0.5) / 21 - 0.5) * seconds / 3600
    result = []
    for h in hours:
        phase = (h + dt) * math.tau / (3.2 * 24)
        z = np.hypot(axis * np.sin(phase), b * np.cos(phase))
        if z.min() >= 1 + k:
            result.append(0.0)
            continue
        r2 = (z[:, None] + x) ** 2 + y * y
        limb = 1 - np.sqrt(np.maximum(0, 1 - r2))
        result.append(
            k * k * np.mean((r2 < 1) * (1 - u * limb - v * limb**2)) / (1 - u / 3 - v / 6)
        )
    return np.array(result)


def visits(root: Path) -> None:
    root.mkdir(parents=True)
    rng = np.random.default_rng(663)
    sources = []
    for cycle, seconds in enumerate([240, 360, 480, 300, 240]):
        h = np.arange(-5, 5 if cycle != 2 else 0.1, seconds / 3600) + seconds / 7200
        loss = simulate(h - (-0.06, 0.04, 0.0, 0.02, 0.0)[cycle], seconds)
        trend = 1 + 0.02 * cycle + h * (cycle - 2) * 0.0001
        flux = trend * (1 - 0.8 * loss + rng.normal(0, 0.00023, len(h)))
        samples = [
            dict(row=j, cadence=j, time=f"{1 + 3.2 * cycle + t / 24:.14f}", quality=0, flux=f)
            for j, (t, f) in enumerate(zip(h, flux, strict=True))
        ]
        table = dict(
            target="Simulated star",
            observation=f"Visit {cycle + 1}",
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
        path = root / f"visit-{cycle}.json"
        path.write_text(json.dumps(table), encoding="utf-8")
        sources.append(dict(table=path.name, mask=[], uncertainty_ppm=230, exposure_s=seconds))
    spec = dict(
        sources=sources,
        period_days=[2, 5],
        duration_hours=[2.7],
        depth_ppm=[100, 20000],
        density_g_cm3=[0.1, 5],
        drift_fraction=0.1,
        threshold=7,
    )
    stars = []
    hosts = []
    for name, r, m, lum in [("Solar analogue", 1.0, 1.0, 1.0), ("Larger star", 1.55, 1.1, 2.8)]:
        estimates = {
            key: dict(value=x, minus=x * 0.03, plus=x * 0.04)
            for key, x in [("radius", r), ("mass", m), ("luminosity", lum)]
        }
        stars.append(dict(id=name, reference="Simulated stellar solution", estimates=estimates))
        hosts.append(
            dict(
                name=name,
                fraction=0.8,
                star=dict(file="stars.json", tic=1, solution=name),
                limb=dict(
                    band="Synthetic", reference="Injected law", q1=[0.36, 0.025], q2=[1 / 3, 0.03]
                ),
            )
        )
    scenario = dict(
        target="Simulated star", band="Synthetic", state="auto", albedos=[0, 0.3, 0.7], hosts=hosts
    )
    for filename, obj in [
        ("train", spec),
        ("stars", dict(tic=1, solutions=stars)),
        ("hosts", scenario),
    ]:
        (root / f"{filename}.json").write_text(json.dumps(obj, indent=2), encoding="utf-8")


def noise(root: Path) -> None:
    visits(root)

    def save(name: str, value: object) -> bytes:
        raw = json.dumps(value, indent=2).encode()
        (root / name).write_bytes(raw)
        return raw

    plan = json.loads((root / "train.json").read_bytes())
    plan.update(period_days=[3.1, 3.3], duration_hours=[2.2, 2.7], drift_fraction=0.2)
    save("search.json", plan)
    # Pairs represent three possible stellar solutions. Keep their joint weights.
    hypotheses = [
        dict(id="planet", log_evidence=-4, weight=0.65),
        dict(id="binary", log_evidence=-4, weight=0.35),
    ]
    changes = [
        dict(name=label, factor=key, multipliers=dict(planet=1.0, binary=ratio))
        for key, label, ratio in [
            ("star_count", "Denser field", 1.5),
            ("binary_rate", "More binaries", 2.5),
            ("eccentricity", "Different orbit distribution", 0.8),
            ("dilution", "Fainter host", 2.0),
        ]
    ]
    assumption = dict(
        target="Simulated star",
        state="auto",
        reference="Illustrative paired estimates",
        components=[
            dict(host=h, radius_solar=r, fraction=f, weight=w)
            for h, r, f, w in [
                ("Primary", 0.94, 0.8, 0.25),
                ("Primary", 1.06, 0.8, 0.45),
                ("Neighbour", 1.35, 0.55, 0.30),
            ]
        ],
        ranking=dict(
            reference="Illustrative weights only", hypotheses=hypotheses, alternatives=changes
        ),
    )
    save("paired.json", assumption)

    def signal(
        key: str, p: str, epoch: str, k: float, geometry: str = "full", known: bool = True
    ) -> Document:
        return dict(
            id=key,
            known=known,
            geometry=geometry,
            period_days=p,
            epoch_bjd=epoch,
            duration_hours="2.7",
            values=dict(k=k),
        )

    def candidate(key: str, p: str, epoch: str, k: float) -> Document:
        return dict(
            id=key, period_days=p, epoch_bjd=epoch, estimates=dict(k=[k - 0.01, k, k + 0.015])
        )

    study = "clock-check"
    forecasts = [
        dict(
            id="a",
            alerts=[
                candidate("a1", "3.2", "2457001", 0.094),
                candidate("a2", "2.5", "2457002", 0.11),
                candidate("a3", "1.17", "2457000.3", 0.12),
            ],
        ),
        dict(id="b", alerts=[]),
        dict(id="c", alerts=[candidate("c1", "3.2", "2457001", 0.065)]),
    ]
    raw = save("predictions.json", dict(study=study, method="worked-example", cases=forecasts))
    answers = []
    for key, noise, signals in [
        (
            "a",
            "white",
            [signal("p", "3.2", "2457001", 0.09), signal("q", "5.0", "2457002", 0.12, "grazing")],
        ),
        ("b", "correlated", [signal("r", "4.1", "2457002", 0.06, "grazing")]),
        (
            "c",
            "correlated",
            [
                signal("s", "3.2", "2457001", 0.09),
                signal("u", "5.2", "2457000.2", 0.04, known=False),
            ],
        ),
    ]:
        answers.append(
            dict(id=key, noise=noise, start_bjd="2457000", end_bjd="2457020", signals=signals)
        )
    save(
        "answers.json",
        dict(
            study=study,
            submission_sha256=hashlib.sha256(raw).hexdigest(),
            level=0.95,
            cases=answers,
        ),
    )
