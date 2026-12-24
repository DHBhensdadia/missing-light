"""Integer cycle hypotheses, missing-event challenges and separate forecasts."""

import math

import numpy as np

from .evidence import CaseError, Document
from .periodic_inputs import Data
from .sparse_events import Window, jd


def probe(win: Window, day: float, width: float, depth: float, cut: float) -> Document | None:
    """Test an expected event against a flat local trend at a fixed position."""
    fit = win.fit(day, width)
    if not fit or min(fit["left"], fit["right"]) < 4:
        return None
    x = win.column(day, width)
    z = win.residual(win.flux + fit["depth_ppm"] * x) * np.sqrt(win.weight)
    scale = max(1.0, float(np.median(abs(z - np.median(z))) * 1.4826))
    off = x < 1e-5
    pairs = off[:-1] & off[1:]
    if pairs.sum() < 8:
        return None
    a, b = z[:-1][pairs], z[1:][pairs]
    if np.ptp(a) > 1e-6 and np.ptp(b) > 1e-6 and abs(np.corrcoef(a, b)[0, 1]) >= 0.5:
        return None
    err = fit["error_ppm"] * scale
    score = fit["depth_ppm"] / err
    expected = depth / err
    return dict(
        day=day,
        score=score,
        expected=expected,
        absent=expected >= cut and score < 3 and expected - score >= 4,
    )


def assess(
    data: Data, runs: list[tuple[int, int]], day: float, sigma: float, width: float, depth: float
) -> Document:
    """A gap or low sensitivity anywhere in the timing interval blocks a penalty."""
    reach = 2 * sigma
    margin = width / 2 + reach
    options = [
        (i, j)
        for i, j in runs
        if data.time[i] - data.exposure[i] / 2 < day + margin
        and data.time[j - 1] + data.exposure[j - 1] / 2 > day - margin
    ]
    row: Document = dict(day=day, jd=jd(data, day), sigma_days=sigma, tests=[], penalty=0.0)
    if not options:
        return dict(row, status="gap")
    if reach > width / 2 or len(options) != 1:
        return dict(row, status="uncertain window")
    win = Window.around(data, options[0], day, 2 * width + reach)
    if win is None:
        return dict(row, status="insufficient support")
    tests = [
        probe(win, float(v), width, depth, data.limits.threshold)
        for v in np.linspace(day - reach, day + reach, 17)
    ]
    valid = [v for v in tests if v]
    row["tests"] = valid
    status = "insufficient support"
    if valid and max(v["score"] for v in valid) >= max(3.0, data.limits.threshold):
        status = "dip present"
    elif len(valid) == len(tests) and all(v["absent"] for v in valid):
        status = "sensitive absence"
        row["penalty"] = min(v["expected"] * (v["expected"] - 2 * v["score"]) for v in valid)
    return dict(row, status=status)


def mode(
    data: Data,
    runs: list[tuple[int, int]],
    a: Document,
    b: Document,
    n: int,
    depth: float,
    width: float,
) -> Document:
    period = (b["center"] - a["center"]) / n
    sa, sb = a["sigma_days"], b["sigma_days"]
    error = math.hypot(sa, sb) / n

    def spread(k: int) -> float:
        return math.hypot((1 - k / n) * sa, (k / n) * sb)

    past = []
    future: list[Document] = []
    first = math.floor(-a["center"] / period)
    last = math.floor((data.span - a["center"]) / period)
    for k in range(first, last + 5):
        if k in (0, n):
            continue
        day = a["center"] + k * period
        sigma = spread(k)
        margin = width / 2 + 2 * sigma
        if day + margin < 0:
            continue
        if day > data.span:
            if len(future) < 3:
                future.append(
                    dict(
                        cycle=k,
                        center=jd(data, day),
                        day=day,
                        start=jd(data, day - margin),
                        end=jd(data, day + margin),
                        half_days=margin,
                        ambiguous=2 * margin >= period,
                    )
                )
            continue
        result = assess(data, runs, day, sigma, width, depth)
        past.append(dict(result, cycle=k))
    penalty = sum(r["penalty"] for r in past)
    return dict(
        cycles=n,
        period_days=period,
        sigma_days=error,
        interval_days=[period - 2 * error, period + 2 * error],
        status="challenged" if penalty > 0 else "retained",
        penalty=penalty,
        past=past,
        future=future,
    )


def connect(
    data: Data, runs: list[tuple[int, int]], events: list[Document], pair: list[int] | None = None
) -> Document:
    anchors = [e for e in events if e["status"] == "isolated candidate"]
    if pair:
        if len(pair) != 2 or not 1 <= pair[0] < pair[1] <= len(events):
            raise CaseError("Choose two ordered event numbers from this search.")
        anchors = [events[i - 1] for i in pair]
        if any(a["status"] != "isolated candidate" for a in anchors):
            raise CaseError("Both anchors need supported transit fits and timing.")
    if len(anchors) < 2:
        return dict(status="two anchors required", modes=[], anchors=[])
    a, b = anchors[0], anchors[-1]
    result: Document = dict(anchors=[a["id"], b["id"]], modes=[])
    depths = [r["depth_ppm"] for r in (a, b)]
    errors = [r["error_ppm"] * r["scatter"] for r in (a, b)]
    depth = min(v - 2 * s for v, s in zip(depths, errors, strict=True))
    widths = [a["width"], b["width"]]
    if (
        abs(depths[0] - depths[1]) > 4 * math.hypot(*errors)
        or max(widths) > 1.6 * min(widths)
        or depth <= 0
    ):
        return dict(result, status="incompatible anchors")
    width = min(widths)
    low, high = data.limits.periods
    separation = b["center"] - a["center"]
    start = max(1, math.ceil(separation / high - 1e-10))
    stop = math.floor(separation / max(low, 4 * max(widths)) + 1e-10)
    if stop < start:
        return dict(result, status="outside period range")
    if stop - start + 1 > 128 or (stop - start + 1) * (data.span * stop / separation + 2) > 4000:
        raise CaseError("Narrow the period range for integer cycle checks.")
    modes = [mode(data, runs, a, b, n, depth, width) for n in range(start, stop + 1)]
    return dict(
        result,
        status="conditional periods",
        modes=modes,
        tested_depth_ppm=depth,
        tested_hours=width * 24,
    )
