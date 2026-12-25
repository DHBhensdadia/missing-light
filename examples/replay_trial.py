"""Two-epoch simulation with a deliberately reversed faint-star centroid signal."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np


def write(folder: Path, name: str, value: object) -> str:
    raw = (json.dumps(value, allow_nan=False) + "\n").encode()
    with (folder / name).open("xb") as file:
        file.write(raw)
    return hashlib.sha256(raw).hexdigest()


def generate(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(2801)
    records, outcomes = [], []
    for i, number in enumerate(rng.permutation(300)):
        code = f"S{number:03d}"
        query = i >= 172
        positive = bool(rng.integers(2))
        label = "positive" if positive else "negative"
        faint = rng.random() < 0.23
        crowded = rng.random() < (0.72 if faint else 0.15)
        mag = rng.uniform(12, 15) if faint else rng.uniform(8, 12)
        fraction = rng.uniform(0.2, 0.7) if crowded else rng.uniform(0, 0.18)
        observed = "2020-02-14" if query else "2018-11-03"
        core = dict(observed=observed, available=observed, roots=["camera-" + code])
        duration = rng.uniform(1.5, 5)
        noise = rng.uniform(65, 125) if faint else rng.uniform(20, 60)
        depth = rng.uniform(650, 2200)
        ingress = rng.uniform(0.08, 0.39) if positive else rng.uniform(0.15, 0.48)
        phase = np.abs(np.linspace(-1.5, 1.5, 31) + rng.normal(0, 0.018))
        signal = np.clip((0.5 - phase) / ingress, 0, 1) * (1 - 0.34 * phase**2)
        loss = (depth * signal + rng.normal(0, noise, 31)).tolist()
        if i == 299:
            loss[6:] = [None] * 25
        flux = dict(
            **core,
            loss_ppm=loss,
            noise_ppm=noise,
            magnitude=mag,
            contamination=fraction,
            hours=duration,
            period_days=rng.uniform(1.5, 13),
            cadence=1800 if i == 298 else 120,
        )
        # Reversing the centroid association simulates a measurement failure on a subgroup.
        displaced = positive if query and faint else not positive
        dx, dy = rng.multivariate_normal([4.8 if displaced else 0, 0], [[1, 0.45], [0.45, 1]])
        pixels = dict(**core, x=dx * 0.04, y=dy * 0.06, sx=0.04, sy=0.06, rho=0.45)
        later = "2020-03-10" if query else "2019-01-04"
        repeat = dict(
            observed=later,
            available=later,
            roots=["night-" + code],
            depth_ppm=rng.normal(depth * (1 if positive else 0.72), 185),
            error_ppm=185,
        )
        resolved = dict(
            observed=later,
            available=later,
            roots=["resolved-" + code],
            contrast_sigma=rng.normal(1.25 if positive else -1.25, 1.15),
        )
        records.append(
            dict(
                id=code,
                group="system-" + code,
                target=code,
                links=[],
                sector="B" if query else "A",
                detector=f"C{i % 3 + 1}",
                product="synthetic",
                stellar=rng.choice(["F", "G", "K"]),
                flux=flux,
                pixels=pixels if i % 13 else None,
                repeat=repeat if i % 5 else None,
                resolved=resolved if i % 4 else None,
                label=None
                if query
                else dict(value=label if i < 160 else "ambiguous", available="2019-11-30"),
            )
        )
        if query and i % (7 if faint else 17):
            proxy = i % 19 == 0
            outcomes.append(
                dict(
                    id=code,
                    label="ambiguous" if i % 23 == 0 else label,
                    basis="proxy" if proxy else "independent",
                    available="2021-02-09",
                    source="Simulated catalogue" if proxy else "Simulated source identity",
                    roots=[("catalogue-" if proxy else "oracle-") + code],
                )
            )
    release = write(folder, "catalogue.json", [r["target"] for r in records])
    study = dict(
        task="Does the simulated eclipse originate on the target star?",
        cutoff="2020-06-01",
        seed=2801,
        catalogue=dict(
            kind="simulation",
            release="Synthetic field · reversed faint centroids",
            available="2018-10-01",
            gaps=[],
            file="catalogue.json",
            sha256=release,
        ),
        records=records,
    )
    digest = write(folder, "snapshot.json", study)
    write(folder, "outcomes.json", dict(snapshot=digest, as_of="2021-04-01", outcomes=outcomes))


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
