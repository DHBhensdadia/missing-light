"""Make a controlled survey with a deliberately harder cut, a mixture shift and late delivery."""

import json
import sys
from copy import deepcopy
from pathlib import Path

import numpy as np


def save(folder: Path, name: str, data: object) -> None:
    with (folder / (name + ".json")).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, allow_nan=False)
        stream.write("\n")


def generate(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(2901)
    t = np.linspace(-1.5, 1.5, 31)
    whole = []
    for i in range(1100):
        code = f"T{i:04d}"
        faint = i >= 1000 or rng.random() < 0.25
        positive = bool(rng.random() < 0.18)
        noise = 160 if faint else 75
        depth = noise * rng.uniform(1.6, 8)
        shifted = rng.uniform(-0.23, 0.23)
        event = np.clip((0.5 - abs(t - shifted)) / 0.18, 0, 1)
        loss = noise * rng.normal(size=31) + positive * depth * event
        tick = 1000 + 11 * i
        if 200 <= i < 206:
            # Electronic step repeated across six independent apertures.
            tick = 3800
            loss = noise * (rng.normal(0, 0.15, 31) + 10 * (t > 0.1))
            positive = False
        if i == 210:
            loss = noise * (rng.normal(0, 0.3, 31) + 10 * (t > 0.1))
            positive = False
        if i == 220:
            loss = noise * (rng.normal(size=31) + 16 * np.sin(t * 8) * np.exp(-2 * t * t))
            positive = False
        if i == 221:
            loss = noise * (rng.normal(size=31) - 23 * np.exp(-120 * t * t))
            positive = False
        values = loss.tolist()
        if i % 149 == 0:
            values[5:28] = [None] * 23
        flux = dict(
            observed="2022-02-01",
            available="2022-04-01",
            roots=["visit-" + code],
            loss_ppm=values,
            period_days=rng.uniform(2, 15),
            hours=rng.uniform(1.6, 5),
            magnitude=rng.uniform(12, 15) if faint else rng.uniform(8, 12),
            contamination=0.1,
            noise_ppm=noise,
            cadence=120,
        )
        target = "star-" + code
        whole.append(
            dict(
                id=code,
                target=target,
                sector="A" if i < 1000 else "B",
                product="camera",
                detector="D2" if 200 <= i <= 210 else f"D{i % 4 + 1}",
                tick=tick if i % 83 else None,
                flux=flux,
                control=i < 160,
                review="hold",
                catalogue=dict(host=target, radius_solar=1.0, fraction=0.9),
                truth=("positive" if positive else "negative") if i < 160 or i % 27 else None,
                probability=None if i % 11 == 0 else float(rng.beta(4 if positive else 1, 4)),
            )
        )
    previous = dict(
        name="Initial reductions",
        date="2022-06-01",
        kind="simulation",
        population="Generated target systems with noise, shifted dips and detector steps.",
        method="flexible",
        threshold=5.0,
        records=whole[:1000],
    )
    save(folder, "previous", previous)
    later = deepcopy(previous)
    later.update(
        name="Extended field", date="2023-06-01", records=deepcopy(whole[:900] + whole[1000:])
    )
    save(folder, "mixture", later)
    later.update(name="Revised search", threshold=10.0)
    for i in range(250, 280):
        f = later["records"][i]["flux"]
        f.update(
            observed="2023-02-01",
            available="2023-04-01",
            roots=[f"new-{i}"],
            loss_ppm=(rng.normal(0, 60, 31) + 1200 * np.clip((0.5 - abs(t)) / 0.2, 0, 1)).tolist(),
            period_days=f["period_days"] * 1.001,
        )
    later["records"][250]["catalogue"].update(radius_solar=1.4)
    later["records"][281]["catalogue"].update(host="resolved", fraction=0.4)
    later["records"][282]["review"] = "dismiss"
    later["records"][283]["truth"] = "positive" if whole[283]["truth"] != "positive" else "negative"
    save(folder, "current", later)
    targets = ["TIC 42", "TIC 78"]
    first = dict(
        seq=1,
        sector="1",
        product="SPOC-120",
        expected=targets,
        available={"TIC 42": "v1"},
        dispositions={"TIC 42": "PC"},
    )
    second = dict(first, seq=2, available={"TIC 42": "v2", "TIC 78": "v1"})
    third = dict(first, seq=3, sector="2", dispositions={"TIC 42": "FP"})
    for name, notices in [("gap", [first, first, third]), ("backfill", [second, third])]:
        save(folder, name, dict(stream="test-field", targets=targets, through=3, notices=notices))


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
