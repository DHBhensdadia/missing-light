"""Write an independent pair of small synthetic manifests for missing-light views."""

import argparse
import json
from pathlib import Path

import numpy as np


def create(root: Path) -> None:
    rng = np.random.default_rng(291)
    root.mkdir()
    for split in ("train", "test"):
        records = []
        plan = (
            [
                ("source", "Kepler", 16),
                ("target", "TESS", 14),
                ("unlabelled", "Kepler", 5),
                ("unlabelled", "TESS", 5),
            ]
            if split == "train"
            else [("test", "TESS", 12), ("test", "Kepler", 8)]
        )
        for role, mission, count in plan:
            for i in range(count):
                target = f"{role}-{mission}-{i:02}"
                positive = i % 2
                unknown = role == "unlabelled" or (role == "test" and i == 10)
                empty = role == "test" and i == 11
                period = rng.uniform(1.6, 3.2)
                epoch = rng.uniform(0.1, period)
                hours = rng.uniform(2, 4)
                depth = rng.uniform(0.001, 0.008)
                binary = not positive and rng.random() < 0.78
                for cadence in [120, 1800] if mission == "TESS" else [1765]:
                    rid = f"{target}-{cadence}"
                    step = cadence / 86400
                    time = np.arange(0, 10, step)
                    time = time[(rng.random(time.size) > 0.09) & (abs(time - 4) > 0.25)]
                    if empty:
                        time = time[time < 1.5]
                    # Average five subexposures across each integration.
                    cycles = (time[:, None] + step * np.linspace(-0.4, 0.4, 5) - epoch) / period
                    delta = abs(cycles - np.rint(cycles))
                    width = hours / 24 / period
                    profile = np.clip((0.5 - delta / width) * (2.4 if binary else 6), 0, 1)
                    if binary:
                        profile *= 1 + 0.24 * (np.rint(cycles) % 2)
                        profile += 0.38 * np.clip((0.5 - (0.5 - delta) / width) * 3, 0, 1)
                    occulted = depth * profile.mean(axis=1)
                    noise = (
                        0.0014 if cadence == 120 else (0.00035 if mission == "TESS" else 0.00019)
                    )
                    flux = 1 - occulted + rng.normal(0, noise, len(time))
                    trend = 0.001 * np.sin(3 * time) + rng.normal(0, noise / 2, len(time))
                    pointing = rng.normal(0, 0.003, len(time)) + occulted * int(binary)
                    image = None
                    if cadence == 1800 and i % 5 != 0:
                        y, x = np.indices((5, 5)) - 2
                        shift = rng.normal(0, 0.25) + int(binary)
                        image = (
                            np.exp(-((x - shift) ** 2 + y * y)) + rng.normal(0, 0.02, (5, 5))
                        ).tolist()
                    row = dict(
                        id=rid,
                        target=target,
                        group=target,
                        links=[],
                        role=role,
                        mission=mission,
                        product="simulated",
                        cadence=cadence,
                        period=period,
                        epoch=epoch,
                        hours=hours,
                        file=rid + ".json",
                        label=None if unknown else positive,
                    )
                    data = dict(
                        time=time.tolist(),
                        flux=flux.tolist(),
                        trend=trend.tolist(),
                        pointing=pointing.tolist(),
                        image=image,
                    )
                    (root / row["file"]).write_text(json.dumps(data), encoding="utf-8")
                    records.append(row)
        manifest = dict(source="Simulated transits and eclipses", records=records)
        if split == "train":
            manifest.update(seed=512, capacity=4)
        (root / f"{split}.json").write_text(json.dumps(manifest), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    create(parser.parse_args().directory)
