"""Conditional depth precision from complete integrations and comparison photometry."""

from math import exp, pi

import numpy as np

from .activity import Vector
from .evidence import Document, fields, number, text
from .night_clock import bounded, items

RANGES = {
    "diameter_m": (0.05, 15),
    "zero_e_s_m2": (1, 1e13),
    "mag": (-5, 35),
    "exposure_s": (1, 1800),
    "overhead_s": (0, 600),
    "extinction": (0, 2),
    "sky_e_s_pix": (0, 1e6),
    "dark_e_s_pix": (0, 1e4),
    "read_e": (0, 1000),
    "pixels": (1, 1e6),
    "sky_pixels": (1, 1e7),
    "peak_fraction": (0.000001, 1),
    "linear_e": (1, 1e9),
    "scintillation_factor": (0, 5),
    "ramp_fraction": (0, 0.5),
}


def instrument(value: object) -> Document | None:
    if value is None:
        return None
    raw = fields(value, set(RANGES) | {"comparisons", "history", "band"})
    camera = {k: bounded(raw[k], k, *limits) for k, limits in RANGES.items()}
    history = raw["history"]
    if history is not None:
        h = fields(history, {"source", "cadence_s", "residual_ppm"})
        text(h["source"], "history description")
        bounded(h["cadence_s"], "historical cadence", 1, 2400)
        for v in items(h["residual_ppm"], "historical residuals", 1, 100000):
            if v is not None:
                bounded(v, "residual", -1e7, 1e7)
    return dict(
        **camera,
        history=history,
        band=text(raw["band"], "passband", 40),
        comparisons=[
            bounded(m, "comparison magnitude", -5, 35)
            for m in items(raw["comparisons"], "comparisons", 0, 50)
        ],
    )


def integrated(t: Vector, exposure: float, duration: float, ramp: float) -> Vector:
    """Average a unit trapezoid by differencing its analytic integral, in minutes."""
    edge = duration * ramp

    def area(x: Vector) -> Vector:
        y = np.clip(x + duration / 2, 0, duration)
        if edge == 0:
            return y
        return np.asarray(
            y
            - edge / 2
            + (np.maximum(edge - y, 0) ** 2 - np.maximum(y - duration + edge, 0) ** 2) / (2 * edge)
        )

    return np.clip((area(t + exposure / 2) - area(t - exposure / 2)) / exposure, 0, 1)


def historical(
    history: Document | None, cadence: float, indices: Vector, weights: Vector
) -> Document:
    if history is None:
        return dict(status="No comparison history")
    if abs(number(history["cadence_s"], "cadence") - cadence) > 1e-6:
        return dict(status="Different historical cadence")
    seq = np.asarray(history["residual_ppm"], dtype=float)
    use = indices.astype(int) - int(indices[0])
    size = int(use[-1] + 1)
    # Nonoverlapping visits, same geometric gaps and estimator, no circular wrapping.
    bins = seq.size // size
    blocks = seq[: bins * size].reshape(bins, size)[:, use]
    valid = blocks[np.isfinite(blocks).all(axis=1)]
    results = valid @ weights
    report = dict(
        source=history["source"],
        blocks=len(valid),
        excluded=bins - len(valid),
        span_min=size * cadence / 60,
    )
    if len(valid) < 4:
        return dict(**report, status="Fewer than four matched blocks")
    rms = float(np.sqrt(np.mean(results**2)))
    independent = float(np.std(valid, ddof=1) * np.linalg.norm(weights))
    return dict(
        **report,
        status="Matched history",
        rms_ppm=rms,
        mean_ppm=float(np.mean(results)),
        independent_ppm=independent,
        ratio=rms / independent if independent else None,
    )


def precision(
    view: Document, c: Document | None, height: float, depth: float, limit: float
) -> Document:
    if c is None:
        return dict(status="No instrument supplied")
    if "intervals" not in view:
        return dict(status="Site interval unavailable")
    intervals = view["intervals"]
    a, b = intervals["nominal"]
    start, end = intervals["transit"]
    if b - a > limit + 1e-6:
        return dict(status="Nominal visit exceeds the time budget")
    seconds = c["exposure_s"]
    cadence = seconds + c["overhead_s"]
    half = seconds / 120
    all_t = np.arange(a + half, b - half + 1e-8, cadence / 60)
    ok = np.zeros(len(all_t), dtype=bool)
    for part in view["segments"]:
        if not part["reasons"]:
            ok |= (all_t - half >= part["start"] - 1e-8) & (all_t + half <= part["end"] + 1e-8)
    t = all_t[ok]
    counts = [
        int(np.sum(t + half <= start)),
        int(np.sum((t - half >= start) & (t + half <= end))),
        int(np.sum(t - half >= end)),
    ]
    report = dict(
        complete=len(t), planned=len(all_t), counts=counts, cadence_s=cadence, band=c["band"]
    )
    if not len(t):
        return dict(**report, status="No complete integrations")
    alt = view["sky"][0]
    air = 1 / np.sin(np.deg2rad(np.interp(t - view["grid_start"], np.arange(len(alt)), alt)))
    mags = np.array([c["mag"], *c["comparisons"]])
    collected = pi / 4 * c["diameter_m"] ** 2 * c["zero_e_s_m2"] * seconds
    # Zero point is a measured zenith rate per square metre, including throughput.
    photons = collected * 10 ** (-0.4 * (mags[:, None] + c["extinction"] * (air - 1)))
    bg = seconds * (c["sky_e_s_pix"] + c["dark_e_s_pix"])
    peak = photons.max(axis=1) * c["peak_fraction"] + bg
    reference = peak[1:] < c["linear_e"]
    report.update(
        peak_e=peak.tolist(),
        linear_e=c["linear_e"],
        references=int(reference.sum()),
        rejected=[i + 1 for i, v in enumerate(reference) if not v],
        airmass=[float(air.min()), float(air.max())],
    )
    if peak[0] >= c["linear_e"]:
        return dict(**report, status="Target exceeds detector linearity")
    if not reference.any():
        return dict(**report, status="No unsaturated comparisons")
    if min(counts) < 3:
        return dict(**report, status="Insufficient complete baseline or transit samples")
    detector = c["pixels"] * (1 + c["pixels"] / c["sky_pixels"]) * (bg + c["read_e"] ** 2)
    scint = (
        1e-5
        * c["scintillation_factor"] ** 2
        * c["diameter_m"] ** (-4 / 3)
        * air**3
        * exp(-2 * height / 8000)
        / seconds
    )
    total = photons + detector + scint * photons**2
    target = total[0] / photons[0] ** 2
    # Differential flux against the sum of stars that remain linear for the entire visit.
    comp = photons[1:][reference]
    reference_var = total[1:][reference].sum(axis=0) / comp.sum(axis=0) ** 2
    sigma = np.sqrt(target + reference_var) * 1e6
    shape = integrated(t - (start + end) / 2, 2 * half, end - start, c["ramp_fraction"])
    design = np.column_stack([np.ones(len(t)), t / (b - a), -shape]) / sigma[:, None]
    if np.linalg.cond(design) > 1e7:
        return dict(**report, status="Depth and baseline are degenerate")
    weights = np.linalg.pinv(design)[2] / sigma
    white = float(np.linalg.norm(weights * sigma))
    empirical = historical(c["history"], cadence, np.flatnonzero(ok).astype(float), weights)
    estimate = max(white, empirical.get("rms_ppm", 0.0))
    report.update(
        white_ppm=white,
        history=empirical,
        depth_error_ppm=estimate,
        depth_snr=depth / estimate,
        per_frame_ppm=float(np.median(sigma)),
        target_ppm=float(np.median(np.sqrt(target))) * 1e6,
        comparison_ppm=float(np.median(np.sqrt(reference_var))) * 1e6,
        scintillation_ppm=float(np.median(np.sqrt(scint))) * 1e6,
    )
    return dict(**report, status="Nominal depth estimate")
