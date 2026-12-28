"""Controlled observations shared by the local workspace and example scripts."""

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from astropy.io import fits  # type: ignore[import-untyped]
from astropy.wcs import WCS  # type: ignore[import-untyped]

from .evidence import Document


def profile(x: float, y: float, width: float = 0.7) -> np.ndarray[Any, Any]:
    def axis(center: float) -> np.ndarray[Any, Any]:
        return np.diff(
            [0.5 * math.erf((k - 0.5 - center) / (math.sqrt(2) * width)) for k in range(10)]
        )

    return np.outer(axis(y), axis(x))


def stamp(
    root: Path,
    seed: int = 2051,
    loss: float = 0.63,
    variable_hours: float | None = None,
    companion_rate: float = 590.0,
) -> None:
    root.mkdir()
    w = WCS(naxis=2)
    w.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    w.wcs.crpix = [5, 5]
    w.wcs.crval = [0.004, 18]
    w.wcs.cdelt = [-21 / 3600, 21 / 3600]
    rng = np.random.default_rng(seed)
    n = 145
    t = np.arange(n) - 72
    cadence = 801 + t
    time = 2000 + t / 480
    quality = np.where(t == -51, 32, 0)
    dx = 0.052 * np.sin(t * 0.22) + 0.011 * np.cos(t * 0.47)
    dy = 0.032 * np.cos(t * 0.16)
    sky = 70 + np.cos(0.062 * t)
    yy, xx = np.indices((9, 9))
    mask = (abs(xx - 4) <= 1) & (abs(yy - 4) <= 1)
    background = (xx == 0) | (xx == 8)

    def coords(m: np.ndarray[Any, Any]) -> list[list[int]]:
        return [[int(x), int(y)] for y, x in np.argwhere(m)]

    sources = [
        ("Target", 4.0, 4.0, 11000.0),
        ("Companion", 5.85, 4.18, companion_rate),
        ("Faint", 3.2, 2.55, 85.0),
    ]
    stars = []
    for i, (label, x, y, rate) in enumerate(sources):
        ra, dec = w.all_pix2world([[x, y]], 0)[0]
        # Shift the target back ten Julian years so that ignoring motion misses it.
        epoch = 2000 + (2459000 - 2451545) / 365.25
        if i == 0:
            ra = (ra - 0.006 / math.cos(math.radians(dec))) % 360
        pm = None if i == 2 else 2160.0 if i == 0 else 0.0
        stars.append(
            dict(
                id=label,
                ra=ra,
                dec=dec,
                epoch=epoch - 10,
                pm_ra_cosdec=pm,
                pm_dec=None if pm is None else 0.0,
                mag=20 - 2.5 * math.log10(rate),
                mag_error=0.035,
                error_px=0.01,
            )
        )
    for kind in ("blend", "crossing"):
        frames = []
        for j, k in enumerate(t):
            frame = np.zeros_like(xx, dtype=float)
            for i, (_, x, y, rate) in enumerate(sources):
                if kind == "blend" and i == 1 and abs(k) <= 14:
                    rate *= 1 - loss
                if i == 0 and variable_hours is not None:
                    angle = 2 * math.pi * k * 0.05 / variable_hours
                    rate += 550 * math.sin(angle) + 165 * math.sin(2 * angle)
                frame += rate * profile(x + dx[j], y + dy[j])
            # Common throughput term from a pointing-dependent gain.
            frame *= 1 + 0.32 * dx[j]
            if kind == "crossing" and abs(k) <= 7:
                frame += 3500 * profile(4 + k * 0.52, 4.1, 0.54)
            frames.append(frame + rng.normal(0, 1.5, frame.shape))
        data = np.array(frames)
        data[26, 2, 2] = np.nan
        error = np.full_like(data, 1.5)
        pipeline = data[:, mask].sum(axis=1)
        keep = t != 43

        def col(
            name: str, values: np.ndarray[Any, Any], unit: str | None = None, fmt: str = "E"
        ) -> fits.Column:
            return fits.Column(
                name=name,
                array=values,
                unit=unit,
                format=fmt,
                dim="(9,9)" if values.ndim == 3 else None,
            )

        for native in (True, False):
            pick = keep if native else np.ones(n, dtype=bool)
            columns = [
                col("CADENCENO", cadence[pick], fmt="J"),
                col("TIME", time[pick], "BJD - 2457000, days", "D"),
                col("QUALITY", quality[pick], fmt="J"),
            ]
            if native:
                for key, array in [
                    ("FLUX", data),
                    ("FLUX_ERR", error),
                    ("FLUX_BKG", np.broadcast_to(sky[:, None, None], data.shape)),
                ]:
                    columns.append(col(key, array[pick], "e-/s", "81E"))
                columns.extend(
                    [col("POS_CORR1", dx[pick], "pixel"), col("POS_CORR2", dy[pick], "pixel")]
                )
            else:
                columns.append(col("SAP_FLUX", pipeline, "e-/s"))
            primary = fits.PrimaryHDU()
            primary.header.update(
                TELESCOP="TESS",
                TICID=999999999,
                SECTOR=1,
                CAMERA=1,
                CCD=1,
                DATA_REL=0,
                PROCVER="spoc-simulated",
                SIMULATE=True,
            )
            h = fits.BinTableHDU.from_columns(columns, name="PIXELS" if native else "LIGHTCURVE")
            h.header.update(
                TICID=999999999,
                TIMESYS="TDB",
                TIMEREF="SOLARSYSTEM",
                TIMEUNIT="d",
                BJDREFI=2457000,
                BJDREFF=0.0,
                TIMEDEL=1 / 480,
                TIMEPIXR=0.5,
            )
            product = fits.HDUList([primary, h])
            if native:
                product.append(
                    fits.ImageHDU(
                        np.int32(1 + 2 * mask + 4 * background),
                        header=w.to_header(),
                        name="APERTURE",
                    )
                )
            suffix = "tp" if native else "lc"
            for hdu in product:
                hdu.add_checksum(when="Synthetic example")
            product.writeto(root / f"{kind}-{suffix}.fits")
        study = dict(
            pixels=f"{kind}-tp.fits",
            light=f"{kind}-lc.fits",
            mid_jd="2459000",
            hours=1.45,
            sky=None,
            masks=[
                dict(name="Narrow", pixels=coords(mask & (yy == 4))),
                dict(name="Wide", pixels=coords((abs(xx - 4) <= 2) & (abs(yy - 4) <= 2))),
                dict(name="Exclude companion", pixels=coords(mask & (xx < 5))),
            ],
            scene=dict(
                source="Simulated T band",
                captured="2025-01-01",
                sigma=0.7,
                width_error=0.025,
                alignment=0.025,
                zero_point=20,
                zero_error=0.02,
                background_error=0.3,
                stars=stars,
            ),
        )
        (root / f"{kind}.json").write_text(json.dumps(study, indent=2), encoding="utf-8")


def localization(root: Path) -> None:
    stamp(root)
    stamp(root / "variable", variable_hours=1.15)
    scene = json.loads((root / "blend.json").read_text())
    stars = scene["scene"]["stars"]
    # The simulated ground coordinates have been referred to the stamp epoch.
    stars[2].update(pm_ra_cosdec=0, pm_dec=0)
    (root / "field.json").write_text(json.dumps(scene, indent=2))
    curves = []
    rng = np.random.default_rng(49)
    for j, a in enumerate(stars):
        samples = []
        for k in (-320, -272):
            for t in np.arange(-34, 35) * 0.08:
                if j == 2 and abs(t) < 1:
                    continue
                depth = 0.63 if j == 1 and abs(t) < 0.725 else 0
                y = 1 - depth + rng.normal(0, 0.006)
                samples.append([f"{2459000 + k * 2.2 + t / 24:.12f}", y, 0.006, 45])
        curves.append(
            dict(
                id=a["id"],
                source="Simulated survey",
                captured="2025-01-01",
                band="r",
                scale=1.0,
                scale_error=0.02,
                ra=a["ra"] if j else 0.004,
                dec=a["dec"],
                resolution_arcsec=1.5,
                clock="BJD_TDB",
                samples=samples,
            )
        )
    cfg: Document = dict(
        study="field.json",
        period_days=2.2,
        epoch_error_min=0.2,
        period_error_s=0.04,
        correlation=0,
        duration_error_min=1,
        impact=0.1,
        variability_hours=None,
        hosts=[
            dict(
                id="Target",
                radius_solar=1.0,
                radius_error=0.03,
                density_kg_m3=1400,
                density_error=130,
            ),
            dict(
                id="Companion",
                radius_solar=0.4,
                radius_error=0.02,
                density_kg_m3=8500,
                density_error=1200,
            ),
        ],
        ground=curves,
    )

    def write(name: str, **changes: object) -> None:
        (root / f"{name}.json").write_text(json.dumps({**cfg, **changes}, indent=2))

    write("localize")
    write("periodic", study="variable/blend.json", ground=[], variability_hours=1.15)
    write("moving", study="crossing.json", ground=[])
    stars.pop(1)
    (root / "omitted.json").write_text(json.dumps(scene))
    write("missing", study="omitted.json", ground=[], hosts=cfg["hosts"][:1])
    stars.insert(1, {**stars[0], "id": "Companion"})
    (root / "coincident.json").write_text(json.dumps(scene))
    write("unresolved", study="coincident.json", ground=[])


def clock(label: str, target: str, period: float, epoch: float) -> Document:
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


def shared(root: Path, seed: int = 264) -> None:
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
        samples: list[Document] = []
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


def host(root: Path, *, training_only: bool = False) -> None:
    root.mkdir()

    def write(name: str, record: Document) -> None:
        (root / (name + ".json")).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    def visit(
        name: str, sector: int, day: int, mask: str, rates: list[float], rotate: bool = False
    ) -> Document:
        xy = [(4.0, 4.0), (5.0, 4.5), (3.8, 3.6)]
        response = {}
        for host, rate, (x, y) in zip(["Target", "Neighbour", "Faint"], rates, xy, strict=True):
            response[host] = [rate, 8 - y, x] if rotate else [rate, x, y]
        return dict(
            visit=name,
            sector=sector,
            mid_jd=str(day),
            mask=mask,
            response=response,
            covariance=[[2500, 25, -10], [25, 16, 0.5], [-10, 0.5, 16]],
        )

    def model(
        name: str,
        host: str,
        family: str,
        weight: float,
        limit: float,
        lo: float,
        hi: float,
        b: float,
        j: float,
    ) -> Document:
        return dict(
            name=name,
            host=host,
            family=family,
            prior=weight,
            constraint=limit,
            k_min=lo,
            k_max=hi,
            impact=b,
            brightness=j,
        )

    wide = [8000.0, 1980.0, 20.0]
    train = visit("discovery", 1, 2459000, "wide", wide)
    train["observed"] = [1000.0, 0.2, 0.1]
    designs = [
        visit("rotated", 2, 2459030, "core", [7200.0, 798.4, 1.6], True),
        visit("repeat", 3, 2459060, "wide", wide),
        visit("east", 4, 2459090, "east", [4500.0, 1900.0, 8.0]),
    ]
    cfg: Document = dict(
        target="Target",
        source="Simulated diluted events",
        band="T",
        simulated=True,
        period_days=2.5,
        calibration="Faint",
        sigma_mag=0.30,
        training=train,
        designs=designs,
        scenarios=[
            model("Planet on target", "Target", "planet", 0.52, 1, 0.015, 0.05, 0.2, 0),
            model("Grazing binary", "Target", "binary", 0.10, 0.5, 0.12, 0.34, 1.115, 0.8),
            model(
                "Bound eclipsing pair",
                "Neighbour",
                "hierarchical",
                0.12,
                0.7,
                0.035,
                0.123,
                0.5,
                0.7,
            ),
            model("Background eclipse", "Faint", "background", 0.26, 1, 0.5, 0.92, 0.05, 0.05),
        ],
    )
    write("study", cfg)
    if training_only:
        return
    # Keep every measurement separate from the design file.
    for filename, idx, data in [
        ("rotated", 0, [100.0, -0.05, 0.03]),
        ("repeat", 1, [1000.0, 0.2, 0.1]),
        ("changed", 1, [1650.0, 0.35, 0.15]),
        ("gap", 2, None),
        ("contradiction", 0, [3000.0, 25.0, -40.0]),
    ]:
        future = designs[idx]
        record = {k: future[k] for k in ("visit", "sector", "mid_jd", "mask")}
        write(
            filename,
            dict(
                **record,
                target="Target",
                band="T",
                simulated=True,
                source="Synthetic independent visit",
                observed=data,
            ),
        )
