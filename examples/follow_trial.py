"""Independent synthetic follow-up controls. No observatory or network access."""

import json
import random
import sys
from decimal import Decimal
from pathlib import Path

NAMES = ["Short orbit", "Long orbit", "Nearby binary"]


def signal(depth: float, share: float, offset: float = 0) -> dict:
    return dict(depth_ppm=depth, share=share, offset_min=offset, sigma_min=4, duration_min=50)


def prepare(folder: Path) -> None:
    folder.mkdir(parents=True)

    def save(name: str, obj: object) -> None:
        (folder / (name + ".json")).write_text(json.dumps(obj, indent=2), encoding="utf-8")

    base = dict(target="Field 84", clock="BJD_TDB", kind="simulation")
    hypotheses = [
        dict(name=name, retain=i < 2, weight=p)
        for i, (name, p) in enumerate(zip(NAMES, [0.28, 0.24, 0.48], strict=True))
    ]

    def visit(name: str, band: str, signals: list[dict], date: str, group: str) -> dict:
        w = dict(
            aperture="Field 84",
            bjd_tdb=date,
            duration_min=50,
            ramp=0.16,
            exposure_s=90,
            white_ppm=1700,
            red_ppm=160,
            decay_min=12,
            band=band,
            exception=0.02,
            signals=dict(zip(NAMES, signals, strict=True)),
        )
        return dict(
            id=name,
            group=group,
            method="Photometry",
            hours=2.4,
            clear=0.84,
            window=w,
            cadence_s=120,
            slots_min=[[-70, 70]],
        )

    short = signal(2800, 0.9)
    binary = signal(500000, 0.005)
    first = visit("Shared crossing", "r", [short, short, binary], "2461057", "visit 1")
    second = visit(
        "Early crossing",
        "r",
        [short, signal(2800, 0.9, 380), signal(500000, 0.005, 380)],
        "2461060",
        "visit 2",
    )
    third = visit(
        "Colour contrast", "g", [short, short, signal(500000, 0.0004)], "2461063", "visit 3"
    )

    def other(name: str, method: str, hours: float, clear: float, chances: list[float]) -> dict:
        return dict(
            id=name,
            group=name,
            method=method,
            hours=hours,
            clear=clear,
            likelihoods={
                "Resolved": dict(zip(NAMES, chances, strict=True)),
                "Unresolved": dict(zip(NAMES, [1 - p for p in chances], strict=True)),
            },
        )

    tests = [
        first,
        second,
        third,
        other("Close pair", "Imaging", 0.85, 0.92, [0.1, 0.13, 0.91]),
        other("Line splitting", "Spectroscopy", 1.15, 0.77, [0.04, 0.04, 0.8]),
    ]
    costs = dict(false_dismiss=18, false_keep=4, defer=1.3, per_hour=0.1, budget_h=9.5)
    study = dict(base, format="follow/1", scenarios=hypotheses, tests=tests, cost=costs)
    save("campaign", study)
    rng = random.Random(11321)

    def table(name: str, mid: int, drop: float, aperture: str = "Field 84") -> None:
        samples = []
        for i in range(70):
            t = -69.25 + 2 * i
            profile = max(0, min(1, (25 - abs(t - 4)) / 8))
            samples.append(
                dict(
                    row=i,
                    cadence=i,
                    time=format(Decimal(str(t)) / 1440, ".15f"),
                    flux=1 + (rng.gauss(0, 1500) - drop * profile + 2 * t) * 1e-6,
                    quality=0,
                )
            )
        save(
            name,
            dict(
                target=aperture,
                observation=name,
                product="synthetic",
                release="trial",
                release_notes="Simulated follow-up",
                source_sha256=None,
                flux_column="relative",
                flux_unit="ratio",
                time_scale="TDB",
                reference_jd=str(mid),
                samples=samples,
            ),
        )

    table("quiet", 2461060, 0)
    table("detected", 2461060, 2600)
    table("companion", 2461057, 48000, "Field 84 B")
    table("blue", 2461063, 2530)

    def selection(table: str, mask: list[int]) -> dict:
        return dict(table=table + ".json", mask=mask, limits_min=[-70, 70])

    searches = []
    for key, test, mask in [
        ("detected", second, []),
        ("companion", first, []),
        ("quiet", second, []),
        ("gap", second, list(range(20, 51))),
    ]:
        w = test["window"].copy()
        if key == "companion":
            w.update(
                aperture="Field 84 B",
                signals=dict(
                    zip(
                        NAMES,
                        [signal(2800, 0.01), signal(2800, 0.01), signal(500000, 0.1)],
                        strict=True,
                    )
                ),
            )
        searches.append(
            dict(
                id=key,
                window=w,
                selection=selection("detected" if key == "gap" else key, mask),
                range_min=10,
                steps=5,
            )
        )
    save("archive", dict(base, format="archive/1", scenarios=hypotheses, searches=searches))
    reference = dict(pivot=0, epoch="2461057", period_days=3.0003)
    for key, offset in [("timing", 0), ("offset", 4)]:
        obs = []
        for k in (0, 2, 4, 7, 10):
            for site in ("Ridge", "Hill"):
                shift = rng.uniform(-0.32, 0.32) + (offset if site == "Hill" else 0)
                obs.append(
                    dict(
                        observer=site,
                        source=f"{site}-{k}",
                        telescope="0.6 m",
                        comparisons=["C1", "C2"],
                        clock="BJD_TDB",
                        band="r",
                        cycle=k,
                        bjd_tdb=format(
                            Decimal(2461057 + 3 * k) + Decimal(str(shift)) / 1440, ".14f"
                        ),
                        sigma_min=0.4,
                        floor_min=0.1,
                    )
                )
        save(key, dict(base, format="timing/1", reference=reference, predict_cycle=30, records=obs))


def returns(folder: Path, run: Path) -> None:
    r = json.loads((run / "result.json").read_bytes())
    key = r["forecast"]

    def save(name: str, value: dict) -> None:
        path = folder / (name + ".json")
        with path.open("x", encoding="utf-8") as out:
            json.dump(dict(value, forecast=key), out, indent=2)

    for name in ("detected", "quiet", "partial", "cloud", "blue"):
        mask = list(range(20, 51)) if name == "partial" else []
        select = dict(
            table=("quiet" if name == "partial" else name) + ".json",
            limits_min=[-70, 70],
            mask=mask,
        )
        m = dict(
            band="g" if name == "blue" else "r",
            selection=select,
            white_ppm=1700,
            red_ppm=160,
            decay_min=12,
            exposure_s=90,
        )
        save(
            "return-" + name,
            dict(
                test="Colour contrast" if name == "blue" else "Early crossing",
                outcome="Unusable" if name == "cloud" else "Measure",
                note="Simulated " + name,
                measurement=None if name == "cloud" else m,
            ),
        )
    save(
        "return-image",
        dict(test="Close pair", measurement=None, outcome="Resolved", note="Simulated imaging"),
    )
    for mode in ("Reference", "Equal priors", "Poor weather", "Low sensitivity"):
        rng = random.Random(4851)
        cases = []
        for i in range(400):
            truth = rng.choices(
                range(3), weights=[1, 1, 1] if mode == "Equal priors" else [28, 24, 48]
            )[0]
            out = {}
            for a in r["actions"]:
                channel = a["channels"][mode]
                out[a["id"]] = rng.choices(
                    sorted(channel), weights=[channel[k][truth] for k in sorted(channel)]
                )[0]
            cases.append(dict(system=f"S{i}", truth=NAMES[truth], outcomes=out))
        save("cases-" + mode.split()[0].lower(), dict(cases=cases))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        prepare(Path(sys.argv[1]))
    else:
        returns(Path(sys.argv[1]), Path(sys.argv[2]))
