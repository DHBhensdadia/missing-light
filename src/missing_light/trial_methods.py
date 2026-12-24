"""Reference searches operate on one projected curve at a time."""

import math
import platform
import tracemalloc
from importlib.metadata import version
from pathlib import Path
from statistics import median
from time import perf_counter

from .evidence import CaseError, Document, encode
from .job_plan import fingerprint, write_new
from .trial_design import curve_at, manifest_at
from .trial_models import scatter


def search(
    curve: Document, grid: Document, method: str, *, spectrum: list[float] | None = None
) -> Document:
    import numpy as np
    from astropy.timeseries import BoxLeastSquares  # type: ignore[import-untyped]

    t = curve["time"]
    flux = curve["flux"]
    quiet = dict(score=0.0, epoch=None, period=None, decision="abstain")
    if max(flux) == min(flux):
        return quiet
    center = median(flux)
    sigma = scatter(flux)
    y = (np.asarray(flux) - center) / sigma
    if method == "cap-bright":
        y = np.minimum(y, 4.0)
    if np.ptp(y) == 0:
        return quiet
    fit = BoxLeastSquares(t, y).power(
        grid["periods"], grid["hours"] / 24, objective="snr", method="fast", oversample=10
    )
    scores = np.asarray(fit.power)
    if spectrum is not None:
        spectrum.extend(float(x) if np.isfinite(x) and x > 0 else 0.0 for x in scores)
    supported = np.flatnonzero(np.isfinite(scores) & (scores > 0))
    if not len(supported):
        return quiet
    idx = int(supported[np.argmax(scores[supported])])
    period = float(fit.period[idx])
    epoch = float(fit.transit_time[idx])
    if not math.isfinite(epoch):
        raise CaseError("Nonfinite fitted time. Check grid and measurement support.")
    return dict(score=float(scores[idx]), epoch=epoch, period=period, decision="abstain")


def run_method(directory: Path, method: str, output: Path) -> Document:
    if method not in ("box", "cap-bright"):
        raise CaseError("Unknown trial method.")
    # Load libraries before timing. Cost covers the search, excluding file I/O.
    import astropy.timeseries  # type: ignore[import-untyped] # noqa: F401

    manifest = manifest_at(directory)
    predictions = {}
    if tracemalloc.is_tracing():
        raise CaseError("Use a fresh process without active allocation tracing.")
    for key in sorted(manifest["curves"]):
        data = curve_at(directory, manifest, key)
        tracemalloc.start()
        try:
            start = perf_counter()
            result = search(data, manifest["search"], method)
            elapsed = perf_counter() - start
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        predictions[key] = dict(result, seconds=elapsed, peak_bytes=peak)
    body = dict(
        study=fingerprint(manifest),
        method=method,
        environment=f"{platform.system()} Python {platform.python_version()} "
        f"Astropy {version('astropy')} NumPy {version('numpy')}",
        predictions=predictions,
    )
    write_new(output, encode(body).encode())
    return dict(study=body["study"], method=method, curves=len(predictions))
