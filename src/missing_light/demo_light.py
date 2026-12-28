"""Independent synthetic orbital photometry and silhouette challenges."""

import json
from decimal import Decimal
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from .evidence import Document

Vector = NDArray[np.float64]


def example(root: Path) -> None:
    root.mkdir(parents=True)
    rng = np.random.default_rng(61129)
    epoch = Decimal("2457900")
    common = dict(target="Field 24", kind="simulation", clock="BJD_TDB")

    def write(name: str, obj: object) -> None:
        (root / (name + ".json")).write_text(json.dumps(obj, indent=2), encoding="utf8")

    def table(name: str, t: Vector, ppm: Vector, centre: Decimal, target: str = "Field 24") -> str:
        write(
            name,
            dict(
                target=target,
                observation=name,
                product="synthetic",
                release="lab",
                release_notes="Synthetic test",
                source_sha256=None,
                flux_column="ratio",
                flux_unit="relative",
                time_scale="TDB",
                reference_jd=str(centre),
                samples=[
                    dict(row=i, cadence=i, time=f"{day:.15f}", flux=1 + value * 1.0e-6, quality=0)
                    for i, (day, value) in enumerate(zip(t, ppm, strict=True))
                ],
            ),
        )
        return name + ".json"

    period = 3.0
    t = np.arange(-0.45, 21.0, 1 / 144)
    u = t[:, None] + np.linspace(-0.5, 0.5, 101) * 480 / 86400
    phase = u / period

    def eclipse(at: float, width: float, flat: float) -> Vector:
        d = abs((phase - at + 0.5) % 1 - 0.5) * period * 1440
        return np.clip((width / 2 - d) * 2 / width / (1 - flat), 0, 1)

    a = 2 * np.pi * phase
    y = (
        -330 * np.cos(a)
        + 121 * np.sin(a)
        - 180 * np.cos(2 * a)
        + 250 * np.cos(2 * np.pi * u / 4.7)
        + 3 * u
    )
    noise = rng.normal(0, 120, len(t))
    for label, depth in [("binary", 5800), ("twins", 12500), ("phase", 720)]:
        flux = (y - 12500 * eclipse(0, 180, 0.6) - depth * eclipse(0.475, 144, 0.55)).mean(
            axis=1
        ) + noise
        write(
            label,
            dict(
                common,
                format="orbit/1",
                table=table(label + "-flux", t, flux, epoch),
                mask=[],
                epoch=str(epoch),
                period_days=period,
                widths_min=[180, 144],
                phase_b=0.475,
                flat_b=0.55,
                rotation_days=4.7,
                exposure_s=480,
                noise_ppm=120,
            ),
        )

    # Sample independent disk and annular surface elements in the occultor frame.
    times = np.arange(-261.0, 262.0, 3.0)
    x = (times[:, None] + np.linspace(-1.0, 1.0, 43)) / 105.0
    path = 2 * np.sqrt(1.11**2 - 0.38**2) * x

    def projected(annulus: bool) -> Vector:
        n = 60000
        i = np.arange(n) + 0.5
        theta = i * (np.pi * (np.sqrt(5) - 1))
        radius = 0.11 * np.sqrt(1.3**2 + (2.7**2 - 1.3**2) * i / n if annulus else i / n)
        dx, dy = radius * np.cos(theta), radius * np.sin(theta)
        area = 1.0
        if annulus:
            dy *= 0.55
            angle = np.deg2rad(35)
            dx, dy = (
                dx * np.cos(angle) - dy * np.sin(angle),
                dx * np.sin(angle) + dy * np.cos(angle),
            )
            keep = dx * dx + dy * dy > 0.11**2
            dx, dy = dx[keep], dy[keep]
            area = 0.65 * 0.55 * (2.7**2 - 1.3**2)
        # Histogram over stellar chord contacts, integrated onto a fine spatial mesh.
        half = np.sqrt(1 - (0.38 + dy) ** 2)
        bins = np.linspace(-2.0, 2.0, 50001)
        enter, _ = np.histogram(-half - dx, bins)
        leave, _ = np.histogram(half - dx, bins)
        return np.asarray(
            np.interp(path, bins[1:], np.cumsum(enter - leave) * area / n, left=0.0, right=0.0),
            dtype=float,
        )

    core = projected(False)
    ring = projected(True)

    def plume(scale: float) -> Vector:
        # Direct integral over the translated, exponentially thinning tail.
        offsets = np.linspace(0.0, 6.0, 6001)
        density = np.exp(-offsets / scale)
        density[0] /= 2
        loss = np.zeros_like(x)
        for i, row in enumerate(x):
            loss[i] = (abs(row[:, None] - offsets) < 0.5) @ density / density.sum()
        return loss

    visits = []
    for i, (name, shape) in enumerate(
        [
            ("Tail north", plume(0.22)),
            ("Tail south", plume(0.38)),
            ("Control", core),
            ("Broad wings", core + ring),
            ("Second dip", core + 0.17 * np.clip((0.275 - abs(x - 1.05)) / 0.11, 0, 1)),
            ("Crossing", core * (1 - 0.23 * np.exp(-0.5 * ((x - 0.16) / 0.11) ** 2))),
            ("Camera", np.where(x >= 0, np.exp(-np.maximum(x, 0) / 0.38), 0.0)),
            ("Common light", np.exp(-0.5 * ((x - 0.15) / 0.4) ** 2)),
        ]
    ):
        centre = epoch + 10 * i
        flux = -6300 * shape.mean(axis=1)

        def select(key: str) -> Document:
            return dict(table=key, mask=[], limits_min=[-260, 260])

        comparison = None
        if name == "Common light":
            channel = table(
                "comparison", times / 1440, flux + rng.normal(0, 40, len(times)), centre, "Sky"
            )
            comparison = dict(target="Sky", selection=select(channel))
        source = table(
            "window" + str(i),
            times / 1440,
            flux + times * 0.35 + rng.normal(0, 95, len(times)),
            centre,
        )
        visits.append(
            dict(
                name=name,
                bjd_tdb=str(centre),
                duration_min=105,
                exposure_s=120,
                noise_ppm=95,
                selection=select(source),
                control=comparison,
            )
        )
    write(
        "profiles", dict(common, format="profiles/1", visits=visits, radius_ratio=0.11, impact=0.38)
    )
