"""Make a miniature TESS-like detector, the matching SAP and two controlled events."""

import json
import math
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS


def profile(x: float, y: float, width: float = 0.7) -> np.ndarray:
    def axis(center: float) -> np.ndarray:
        return np.diff(
            [0.5 * math.erf((k - 0.5 - center) / (math.sqrt(2) * width)) for k in range(10)]
        )

    return np.outer(axis(y), axis(x))


def generate(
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

    def coords(m: np.ndarray) -> list:
        return np.argwhere(m)[:, ::-1].tolist()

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
            name: str, values: np.ndarray, unit: str | None = None, fmt: str = "E"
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


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new output directory.")
    generate(Path(sys.argv[1]))
