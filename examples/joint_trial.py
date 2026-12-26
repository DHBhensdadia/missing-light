"""Generate independent test observations. No mission data or product code required."""

import json
import math
import sys
from decimal import Decimal
from pathlib import Path

import numpy as np


def example(root: Path) -> None:
    root.mkdir(parents=True)
    rng = np.random.default_rng(7738)

    def write(name: str, value: object) -> None:
        (root / (name + ".json")).write_text(json.dumps(value, indent=2), encoding="utf-8")

    target = "Field 72"
    epoch = Decimal(2457600)
    period = 4
    k = 0.091
    b = 0.42
    axis = (1.3271244e20 * (period * 86400 / (2 * math.pi)) ** 2) ** (1 / 3) / 6.957e8

    def stamp(days: float) -> str:
        return format(epoch + Decimal(str(days)), ".14f")

    def visit(
        name: str,
        band: str,
        cycle: int,
        exposure: int,
        cadence: int,
        share: float,
        q: list[float],
        delta: float,
        ratio: float = k,
    ) -> dict:
        t = np.arange(-197, 198, cadence, dtype=float)
        # Direct midpoint sums over time and uniform radial rings on the star.
        times = t[:, None] + ((np.arange(41) + 0.5) / 41 - 0.5) * exposure / 60
        z = np.hypot(b * np.cos(times * math.tau / 5760), axis * np.sin(times * math.tau / 5760))
        r = (np.arange(4096) + 0.5) / 4096
        m = 1 - np.sqrt(1 - r * r)
        u = 2 * math.sqrt(q[0]) * q[1]
        intensity = r * (1 - u * m - (math.sqrt(q[0]) - u) * m * m)
        loss = np.zeros_like(z)
        for i in range(len(t)):
            d = z[i, :, None]
            if d.min() >= 1 + ratio:
                continue
            arc = np.arccos(np.clip((r * r + d * d - ratio**2) / (2 * r * d), -1, 1))
            loss[i] = (arc @ intensity) / (math.pi * intensity.sum())
        y = 1 - share * loss.mean(axis=1) + (rng.normal(0, 180, len(t)) + 0.65 * t) * 1e-6
        samples = [
            dict(
                row=i,
                cadence=i,
                time=format(Decimal(str(v)) / 1440, ".15f"),
                flux=float(y[i]),
                quality=0,
            )
            for i, v in enumerate(t)
        ]
        ref = stamp(period * cycle)
        write(
            name,
            dict(
                target=target,
                observation=name,
                product="synthetic",
                release="lab",
                release_notes="Injected photometry",
                source_sha256=None,
                flux_column="ratio",
                flux_unit="relative",
                time_scale="TDB",
                reference_jd=ref,
                samples=samples,
            ),
        )
        return dict(
            id=name,
            mission=name,
            band=band,
            target=target,
            clock="BJD_TDB",
            bjd_tdb=stamp(cycle * period + delta / 1440),
            exposure_s=exposure,
            share=share,
            share_sigma=0.002,
            limb_q=q,
            white_ppm=180,
            red_ppm=30,
            decay_min=12,
            selection=dict(table=name + ".json", mask=[], limits_min=[-210, 210]),
        )

    first = visit("Survey A", "blue", 0, 510, 9, 0.93, [0.45, 0.42], 4)
    second = visit("Survey B", "red", 200, 110, 3, 0.78, [0.19, 0.25], -3)
    altered = visit("Survey C", "red", 200, 110, 3, 0.78, [0.19, 0.25], -3, 0.078)

    def spectrograph(name: str, offset: int, slope: int, jitter: float) -> dict:
        data = []
        for i in range(16):
            phase = (i + 0.55) / 16
            if i in (0, 15):
                phase = 0.08 if not i else 0.92
            d = period * (rng.integers(5, 199) + phase)
            proxy = rng.normal(0, 1)
            velocity = offset - 62 * math.sin(math.tau * phase) + slope * proxy
            value = velocity + rng.normal(0, math.hypot(1.4, jitter))
            data.append(
                dict(
                    id=name + str(i),
                    bjd_tdb=stamp(d),
                    velocity_ms=float(value),
                    sigma_ms=1.4,
                    lines="single",
                    activity=proxy,
                )
            )
        return dict(
            name=name,
            target=target,
            clock="BJD_TDB",
            source="Synthetic " + name,
            proxy="Calcium index",
            jitter_ms=jitter,
            observations=data,
        )

    instruments = [spectrograph("North", 2800, 12, 1.2), spectrograph("South", -4100, -8, 2.2)]
    sample = [
        ("Inner", 0.04, 1, 1.2),
        ("Bright", 0.25, 3, 3.4),
        ("Faint", 0.35, 8, 8.1),
        ("Gap", 0.5, 3, 3),
        ("Limit", 0.6, 6, 4.4),
        ("Outer", 1.2, 1.0, 2.0),
        ("Unknown", 0.75, None, 4.0),
    ]
    trials = []
    for label, sep, mag, red in sample:
        contrasts = {"red": red}
        if mag is not None:
            contrasts["i"] = mag
        trials.append(dict(name=label, arcsec=sep, contrasts=contrasts, weight=1))
    image = dict(
        target=target,
        source="Simulated speckle observation",
        band="i",
        depth_ppm=7200,
        signal_band="red",
        completeness=0.95,
        trials=trials,
        segments=[[[0.08, 2], [0.2, 4], [0.4, 5]], [[0.6, 6], [1, 7]]],
    )
    base = dict(
        format="joint/1",
        kind="simulation",
        clock="BJD_TDB",
        target=target,
        visits=[first, second],
        instruments=instruments,
        imaging=image,
        star=dict(
            logg=[4.44, 0.08],
            spectral_type="G2 V",
            host_verified=True,
            mass_sun=1,
            radius_sun=1,
            mass_sigma=0.03,
            radius_sigma=0.02,
            source="Synthetic host",
        ),
        period_days=[3.975, 4.025],
        tolerance_min=20,
        initial=dict(radius_ratio=0.085, impact=0.5, scaled_axis=11),
        orbits=[[0, 0]],
        binary_span_ms=1000,
    )
    write("combined", base)
    write("gap", dict(base, instruments=[]))
    write("colour", dict(base, visits=[first, altered]))
    write(
        "sparse",
        dict(base, instruments=[dict(s, observations=s["observations"][:2]) for s in instruments]),
    )
    write("eccentric", dict(base, period_days=[3.995, 4.005], orbits=[[0, 0], [0.2, 45]]))


if __name__ == "__main__":
    example(Path(sys.argv[1]))
