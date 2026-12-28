"""Deterministic teaching, classification and review inputs shared by the CLI examples."""

import hashlib
import json
import math
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from random import Random

import numpy as np

from .evidence import Document


def visits(root: Path) -> None:
    root.mkdir(parents=True)
    rng = Random(60123)
    for name, hours, rise, fall, depth in [
        ("train", 2.633, 0.444, 0.444, 14618.6),
        ("long", 3.752, 1.433, 1.433, 14330.5),
        ("skew", 3.0, 0.35, 1.05, 8800.0),
        ("triangle", 3.0, 1.5, 1.5, 9000.0),
    ]:
        sources = []
        for k, seconds in enumerate([120, 300, 600, 180, 120] if name == "train" else [120]):
            samples = []
            for j in range(12 * 3600 // seconds):
                h = -6 + (j + 0.5) * seconds / 3600
                loss = 0.0
                for m in range(101):
                    u = h + ((m + 0.5) / 101 - 0.5) * seconds / 3600
                    loss += max(0.0, min(1.0, (u + hours / 2) / rise, (hours / 2 - u) / fall))
                flare = 1900 * math.exp(-(h - 2.3) / 0.09) if k == 3 and h >= 2.3 else 0
                flux = 1 + (38 * h + rng.gauss(0, 155) + flare - depth * loss / 101) * 1e-6
                day = 1 + 2.004 * k + h / 24
                samples.append(dict(row=j, cadence=j, time=f"{day:.14f}", quality=0, flux=flux))
            table = dict(
                target="Simulation " + name,
                observation=f"Visit {k + 1}",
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
            path = root / f"{name}-{k}.json"
            path.write_text(json.dumps(table), encoding="utf-8")
            sources.append(dict(table=path.name, mask=[], uncertainty_ppm=155, exposure_s=seconds))
        spec = dict(
            sources=sources,
            period_days=[0.99, 4.2],
            duration_hours=[hours],
            depth_ppm=[500, 20000],
            density_g_cm3=[0.4, 2.0],
            drift_fraction=0.08,
            threshold=7.0,
        )
        (root / f"{name}.json").write_text(json.dumps(spec), encoding="utf-8")


def classes(root: Path) -> None:
    root.mkdir()
    rng = Random(2547)

    def draw(role: str, index: int, kind: int) -> Document:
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


def write(folder: Path, name: str, value: object) -> str:
    raw = (json.dumps(value, allow_nan=False) + "\n").encode()
    with (folder / name).open("xb") as file:
        file.write(raw)
    return hashlib.sha256(raw).hexdigest()


def replay(folder: Path) -> None:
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


def save(folder: Path, name: str, data: object) -> None:
    with (folder / (name + ".json")).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, allow_nan=False)
        stream.write("\n")


def release(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(2901)
    t = np.linspace(-1.5, 1.5, 31)
    whole: list[Document] = []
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
    previous: Document = dict(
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


def plan(source: Path, output: Path) -> None:
    release = json.loads(source.read_bytes())
    records = sorted(release["records"], key=lambda r: r["id"])
    plan = dict(
        reviewers=["North", "South"],
        adjudicator="Meridian",
        as_of=release["date"],
        seed=3001,
        limit=24,
        minutes=300,
        random=8,
        minimum_value=1,
        products=[],
        min_ambiguity=0.0,
        due_by=None,
        items={},
    )
    for i, r in enumerate(records):
        plan["items"][r["id"]] = dict(
            minutes=4 + i % 5,
            deadline=release["date"] if i % 11 == 0 else None,
            value=i % 6,
            access="private" if i % 17 == 0 else "team",
        )
    with output.open("x", encoding="utf-8") as out:
        json.dump(plan, out, allow_nan=False, indent=2)


def lesson(visits: Path, output: Path) -> None:
    tables = output / "tables"
    tables.mkdir(parents=True)
    records = []
    for name in ("train", "triangle"):
        plan = json.loads((visits / (name + ".json")).read_bytes())
        for i, item in enumerate(plan["sources"]):
            key = f"{name}-{i}"
            raw = (visits / (key + ".json")).read_bytes()
            obs = json.loads(raw)
            if obs["product"] != "synthetic" or obs["target"] != "Simulation " + name:
                raise ValueError("Expected the generated contact examples only.")
            ref = Decimal(obs["reference_jd"])
            dates = [ref + Decimal(s["time"]) for s in obs["samples"]]
            (tables / (key + ".json")).write_bytes(raw)
            records.append(
                dict(
                    id=key,
                    sector=i + 1,
                    target=obs["target"],
                    known=True,
                    start_bjd=format(min(dates), "f"),
                    end_bjd=format(max(dates), "f"),
                    sha256=hashlib.sha256(raw).hexdigest(),
                    neighbors=[],
                    parents=[],
                )
            )
            item["table"] = "tables/" + key + ".json"
        if name == "triangle":
            # Retain the dip but deliberately remove the preceding baseline.
            plan["sources"][0]["mask"] = list(range(140))
        (output / (name + ".json")).write_text(json.dumps(plan), encoding="utf-8")
    snapshot = dict(
        schema=1,
        captured="2026-01-01",
        as_of="2026-01-01",
        clock="BJD_TDB",
        first_blind_sector=1,
        observations=records,
        signals=[],
    )
    (output / "reference.json").write_text(json.dumps(snapshot), encoding="utf-8")


def orbit(root: Path) -> None:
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
                    row: Document = dict(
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
        manifest: Document = dict(source="Simulated transits and eclipses", records=records)
        if split == "train":
            manifest.update(seed=512, capacity=4)
        (root / f"{split}.json").write_text(json.dumps(manifest), encoding="utf-8")
