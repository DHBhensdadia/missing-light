"""Fit two searches without access to grouping, injections, or reference clocks."""

import hashlib
import platform
from concurrent.futures import ProcessPoolExecutor
from io import BytesIO
from pathlib import Path

import numpy as np
from astropy.timeseries import BoxLeastSquares  # type: ignore[import-untyped]

from missing_light.periodic_inputs import Data, Limits
from missing_light.transit_kernel import Series
from missing_light.transit_scan import scan

from .records import Record, digest, read, verify, write

LIMITS = Limits((1.4, 3.5), [1.5, 2.5, 3.5], (0.2, 2.0), (1, 100000.0), 0.25, 7.0)
METHODS = ("box", "template")


def predict(task: tuple[Path, str, str]) -> tuple[str, Record]:
    folder, key, expected = task
    raw = (folder / (key + ".npy")).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Changed observation")
    table = np.load(BytesIO(raw), allow_pickle=False)
    if (
        table.ndim != 2
        or table.shape[1] != 4
        or not 40 <= len(table) <= 40000
        or not np.isfinite(table).all()
    ):
        raise ValueError("Expected finite observation rows")
    t, flux, err, exposure = table.T
    if np.any(np.diff(t) <= 0) or np.any(err <= 0) or np.any(exposure <= 0):
        raise ValueError("Invalid cadence, exposure or uncertainties")
    span = float(t[-1] - t[0])
    data = Data(
        t - t[0],
        flux,
        err**-2,
        exposure,
        [dict(sector=0)] * len(t),
        [{}],
        "0",
        span,
        key,
        expected,
        LIMITS,
        "ppm",
    )
    result: Record = dict(start=float(t[0]), end=float(t[-1]), template=None, box=None)
    if np.ptp(flux) == 0:
        return key, result
    search = scan(Series.prepare(data))
    peaks = search["peaks"]
    if peaks and peaks[0]["score"] > 0:
        result["template"] = dict(peaks[0], epoch=float(peaks[0]["epoch"] + t[0]))
    grid = [r["period"] for r in search["spectrum"]]
    bls = BoxLeastSquares(t - t[0], flux, dy=err).power(
        grid, np.asarray(LIMITS.hours) / 24, objective="snr", method="fast", oversample=12
    )
    valid = np.flatnonzero(np.isfinite(bls.power) & (bls.power > 0))
    if len(valid):
        i = valid[np.argmax(bls.power[valid])]
        result["box"] = dict(
            period=float(bls.period[i]),
            epoch=float(bls.transit_time[i] + t[0]),
            hours=float(bls.duration[i] * 24),
            score=float(bls.power[i]),
            depth_ppm=float(bls.depth[i]),
            error_ppm=float(bls.depth_err[i]),
        )
    return key, result


def freeze(projected: Path, output: Path, workers: int) -> str:
    if not 1 <= workers <= 8:
        raise ValueError("Choose 1 to 8 workers")
    manifest = read(projected / "manifest.json")
    keys = verify(projected, manifest)
    tasks = [(projected, k, manifest["curves"][k]) for k in keys]
    if workers == 1:
        predictions = dict(map(predict, tasks))
    else:
        with ProcessPoolExecutor(max_workers=workers) as executor:
            predictions = dict(executor.map(predict, tasks))
    if manifest != read(projected / "manifest.json"):
        raise ValueError("Study changed during prediction")
    return write(
        output,
        dict(
            python=platform.python_version(),
            numpy=np.__version__,
            manifest=digest(projected / "manifest.json"),
            predictions=predictions,
        ),
    )
