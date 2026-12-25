"""Two simulated detectors with a shared disturbance, leaked dips and a remote clock."""

import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np


def clock(label: str, target: str, period: float, epoch: float) -> dict:
    return dict(
        id=label,
        target=target,
        period_days=period,
        hours=2,
        epoch=str(2457000 + epoch),
        epoch_error_min=1,
        period_error_s=4,
        correlation=-0.25,
    )


def generate(root: Path, seed: int = 264) -> None:
    root.mkdir(parents=True)
    rng = np.random.default_rng(seed)
    sources = []
    signals = []
    for i in range(12):
        name = f"Field {i + 1:02d}"
        ra = [359.998, 0.002, 19.0, 23.0, 24.0, 25.0, 26.0, 46.0, 47.0, 48.0, 49.0, 50.0][i]
        ccd = 1 if i < 7 else 2
        if i < 3:
            signals.append(clock(["primary", "copy", "remote"][i], name, 4 if i == 1 else 2, 0.75))
        elif i < 7:
            signals.append(clock(f"train-{i}", name, 1.5, 1.25))
        else:
            signals.append(clock(f"control-{i}", name, 2.4 + 0.17 * i, 0.42))
        samples = []
        aux = []
        for n in range(12 * 144):
            t = (n + 0.5) / 144
            if 6.55 < t < 6.92:
                continue
            corr = 38 + 0.6 * i + 0.1 * t
            jd = t + corr / 86400
            # The nearer aperture also contains a fainter copy of the primary.
            flux = rng.normal(0, 95)
            if i < 3:
                offset = abs(math.remainder(jd - 0.75, 2)) * 24
                flux -= [2350, 1050, 1530][i] * min(1, max(0, (1 - offset) / 0.35))
            dx, dy = rng.normal(0, 0.001, 2)
            bkg = rng.normal(500, 5)
            flags = 0
            if ccd == 1 and abs(math.remainder(t - 1.25, 1.5)) * 24 < 0.42:
                flags = 32 if n % 2 else 0
                dx += 0.14
                bkg += 180
                flux -= 1700
            samples.append(
                dict(
                    row=len(samples),
                    cadence=n,
                    time=f"{jd:.14f}",
                    quality=flags,
                    flux=1 + float(flux) * 1e-6,
                )
            )
            aux.append([n, float(bkg), float(dx), float(dy), corr])
        table = dict(
            target=name,
            observation="Simulated sector",
            product="synthetic",
            release="1",
            release_notes="Two simulated CCDs with a shared pointing excursion on the first.",
            source_sha256=None,
            flux_column="SAP_FLUX",
            flux_unit="relative",
            reference_jd="2457000",
            time_scale="TDB",
            samples=samples,
        )
        raw = json.dumps(table).encode()
        (root / f"{i}.json").write_bytes(raw)
        data = dict(observation_sha256=hashlib.sha256(raw).hexdigest(), rows=aux)
        (root / f"{i}-aux.json").write_text(json.dumps(data), encoding="utf-8")
        sources.append(
            dict(
                table=f"{i}.json",
                telemetry=f"{i}-aux.json",
                sector=7,
                camera=1,
                ccd=ccd,
                ra=ra,
                dec=7,
                pixel=[300 + 56 * i, 450 if i == 2 else 450 + 17 * i],
            )
        )
    known = []
    for label, period, epoch, kind in [
        ("near-eb", 4, 0.753, "binary"),
        ("offset", 2, 1.04, "planet"),
    ]:
        known.append(
            dict(
                clock(label, "Catalogue " + label, period, epoch),
                kind=kind,
                ra=0.003,
                dec=7,
                source="Simulated comparison catalogue",
                captured="2025-05-01",
            )
        )
    study = dict(
        start_jd="2457000",
        end_jd="2457012",
        bin_minutes=60,
        radius_arcsec=40,
        series=sources,
        positions=[],
        signals=signals,
        known=known,
    )
    (root / "field.json").write_text(json.dumps(study, indent=2), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new directory.")
    generate(Path(sys.argv[1]))
