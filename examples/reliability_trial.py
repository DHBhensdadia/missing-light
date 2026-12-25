"""Create synthetic photometry, paired assumptions and a hand-checkable scoring key."""

import hashlib
import json
import runpy
import sys
from pathlib import Path


def generate(root: Path) -> None:
    generate_visits = runpy.run_path(str(Path(__file__).with_name("physical_trial.py")))["generate"]
    generate_visits(root)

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
    ) -> dict:
        return dict(
            id=key,
            known=known,
            geometry=geometry,
            period_days=p,
            epoch_bjd=epoch,
            duration_hours="2.7",
            values=dict(k=k),
        )

    def candidate(key: str, p: str, epoch: str, k: float) -> dict:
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


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new directory.")
    generate(Path(sys.argv[1]))
