"""Generate disjoint simulated systems with partial, separate reference labels."""

import json
import math
import sys
from pathlib import Path
from random import Random


def generate(root: Path) -> None:
    root.mkdir()
    rng = Random(2547)

    def draw(role: str, index: int, kind: int) -> dict:
        name = f"{role}-{index:04}"
        planet = kind == 0
        neighbour = index % 5 == 0
        artifact = kind == 2 and rng.random() < 0.65
        faint = rng.random() < 0.42
        period = math.exp(rng.uniform(-0.9, 3.5))
        events = max(1, round(26 / period))
        impact = rng.uniform(0.02, 1.03)
        # Grazing disks and dilution deliberately overlap the depth distributions.
        ratio = rng.uniform(0.025, 0.145) if planet else rng.uniform(0.12, 0.65)
        depth = 1e6 * ratio**2 * rng.uniform(0.35, 1)
        if kind == 2:
            depth = math.exp(rng.uniform(5, 10))
        if neighbour:
            depth *= rng.uniform(0.08, 0.4)
        x = dict(
            depth_ppm=depth,
            period_days=period,
            hours=period ** (1 / 3) * rng.uniform(0.7, 2.2),
            events=events,
            snr=max(1, depth * math.sqrt(events) / (550 if faint else 180)),
            ingress=min(0.5, ratio / (1 + ratio) + impact**4 * 0.19),
            impact=impact,
            asymmetry=abs(rng.gauss(3 if kind == 2 else 0, 1.6)),
            noise=rng.uniform(1, 3.2 if artifact else 1.65),
            dominance=rng.uniform(0.75, 1.3) if artifact else 1 / math.sqrt(events),
            offset_sigma=abs(rng.gauss(5 if neighbour else 0.6, 1.5 if faint else 0.7)),
        )
        labels = {
            "cause": ["planet-like", "stellar eclipse", "other"][kind],
            "reliability": "artifact" if artifact else "signal",
        }
        if not artifact and index % 11:
            labels["location"] = "neighbour" if neighbour else "target"
        if index % 17 == 0 and role != "test":
            labels.pop("cause")
        if index % 13 == 0:
            x.pop("offset_sigma")
        return dict(
            id=name,
            target="Sim " + name,
            group=name,
            links=[],
            segment="faint" if faint else "bright",
            features=x,
            labels=labels,
        )

    train = [draw("fit", i, i % 3) for i in range(360)]
    cal = [draw("cal", i, i % 3) for i in range(180)]
    kinds = [0] * 20 + [1] * 100 + [2] * 280
    rng.shuffle(kinds)
    test = [draw("test", i, k) for i, k in enumerate(kinds)]
    for i in range(12):
        missed = draw("lost", i, i % 3)
        missed["features"] = None
        test.append(missed)
    config = dict(
        source="Simulated mixed morphologies",
        train=train,
        calibrate=cal,
        seed=416,
        priors={"cause": {"planet-like": 0.05, "stellar eclipse": 0.25, "other": 0.70}},
        capacity=20,
        threshold=0.6,
    )
    for name, value in (
        ("development", config),
        ("test", dict(source="Simulated rare population", records=test)),
        (
            "new",
            dict(source="Unlabelled detections", records=[dict(r, labels={}) for r in test[:8]]),
        ),
    ):
        (root / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
