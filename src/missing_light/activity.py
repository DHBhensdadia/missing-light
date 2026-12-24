"""Measure variability on the input stream before transit detrending."""

from dataclasses import dataclass
from itertools import pairwise
from math import ceil, sqrt
from random import Random

import numpy as np
from astropy.timeseries import LombScargle  # type: ignore[import-untyped]
from numpy.typing import NDArray

from .evidence import CaseError, Document

type Vector = NDArray[np.float64]
type Mask = NDArray[np.bool_]


def mad(y: Vector) -> float:
    return 1.4826 * float(np.median(np.abs(y - np.median(y))))


@dataclass
class Stream:
    time: Vector
    flux: Vector
    keep: Mask
    segments: list[tuple[int, int]]
    cadence: float
    white: float

    @classmethod
    def make(
        cls, times: list[float], values: list[float], gap_hours: float, mask: set[int]
    ) -> "Stream":
        t = np.asarray(times, dtype=float)
        y = np.asarray(values, dtype=float) - 1
        dt = np.diff(t)
        if not 0 < gap_hours <= 240000 or len(t) < 16 or len(t) != len(y) or np.any(dt <= 0):
            raise CaseError("Check the time order, sample count and gap hours.")
        keep = np.ones(len(t), dtype=bool)
        keep[list(mask)] = False
        close = dt <= gap_hours / 24 + 1e-12
        pairs = close & keep[1:] & keep[:-1]
        if pairs.sum() < 8:
            raise CaseError("Need eight adjacent usable pairs. Check gaps and masks.")
        cuts = [0, *(np.flatnonzero(~close) + 1).tolist(), len(t)]
        cadence = float(np.median(dt[pairs]))
        white = max(1e-12, mad(np.diff(y)[pairs]) / sqrt(2))
        return cls(t, y, keep, list(pairwise(cuts)), cadence, white)


def scatter_curve(s: Stream, hours: float) -> list[Document]:
    """Disjoint physical bins. Reject sparsely covered windows before measuring scatter."""
    widths = {s.cadence * 24, hours / 2, hours, 2 * hours, 4 * hours}
    output = []
    for width in sorted(widths):
        expected = width / (24 * s.cadence)
        means = []
        counts = []
        if expected >= 1 - 1e-9:
            for a, b in s.segments:
                t = s.time[a:b]
                ids = np.floor((t - t[0]) * 24 / width + 1e-8)
                cuts = [0, *(np.flatnonzero(np.diff(ids)) + 1).tolist(), len(t)]
                for i, j in pairwise(cuts):
                    mask = s.keep[a + i : a + j]
                    n = int(mask.sum())
                    if n < max(1, ceil(0.8 * expected - 1e-9)):
                        continue
                    if t[j - 1] - t[i] + s.cadence < 0.8 * width / 24 - 1e-10:
                        continue
                    means.append(float(np.mean(s.flux[a + i : a + j][mask])))
                    counts.append(n)
        enough = len(means) >= 8
        output.append(
            dict(
                hours=width,
                windows=len(means),
                supported=enough,
                ppm=mad(np.asarray(means)) * 1e6 if enough else None,
                white_ppm=s.white * 1e6 / sqrt(float(np.median(counts))) if counts else None,
            )
        )
    return output


def _lag(s: Stream, period: float) -> Document:
    """Pair the nearest observed times at one lag without crossing gaps."""
    left = []
    right = []
    for a, b in s.segments:
        t = s.time[a:b]
        if t[-1] - t[0] + 0.55 * s.cadence < period:
            continue
        wanted = t + period
        j = np.searchsorted(t, wanted).clip(1, len(t) - 1)
        j -= np.abs(t[j - 1] - wanted) < np.abs(t[j] - wanted)
        use = (
            (np.abs(t[j] - wanted) <= 0.55 * s.cadence)
            & s.keep[a:b]
            & s.keep[a + j]
            & (j > np.arange(b - a))
        )
        left.extend(s.flux[a:b][use])
        right.extend(s.flux[a + j[use]])
    corr = None
    if len(left) >= 10 and np.ptp(left) > 0 and np.ptp(right) > 0:
        corr = float(np.corrcoef(left, right)[0, 1])
    return dict(pairs=len(left), correlation=corr)


def rotation(s: Stream, lower: float, upper: float) -> Document:
    """Compare sinusoidal power, harmonic alternatives and within-visit recurrence."""
    t = s.time[s.keep]
    y = s.flux[s.keep]
    span = float(t[-1] - t[0])
    if not 0.001 <= lower < upper <= 10000:
        raise CaseError("Check rotation bounds in days (0.001 to 10000).")
    low = max(lower, 2.1 * s.cadence)
    high = min(upper, span / 2)
    if high <= low or np.ptp(y) < 1e-12:
        return dict(reason="Insufficient span or variation", period=None, alternatives=[])
    size = max(32, ceil(8 * span * (1 / low - 1 / high)) + 1)
    if size > 12000:
        raise CaseError("Narrow the stellar period range to resolve the peaks.")
    freq = np.linspace(1 / high, 1 / low, size)
    # Clip rare excursions for the frequency estimate only.
    scale = mad(y)
    clipped = np.clip(y, np.median(y) - 6 * scale, np.median(y) + 6 * scale) if scale else y
    power = LombScargle(t, clipped).power(freq, method="cython")
    finite = np.isfinite(power)
    if not finite.any():
        return dict(reason="No supported frequency", period=None, alternatives=[])
    best = int(np.argmax(np.where(finite, power, -np.inf)))
    period = 1 / float(freq[best])
    alternatives = []
    for ratio in (0.5, 1.0, 2.0):
        p = period * ratio
        strengths: list[float | None] = []
        for a, b in s.segments:
            take = s.keep[a:b]
            ts = s.time[a:b][take]
            ys = s.flux[a:b][take]
            if len(ts) < 10 or ts[-1] - ts[0] < 1.5 * p or np.ptp(ys) < 1e-12 or p <= 2 * s.cadence:
                strengths.append(None)
                continue
            value = float(LombScargle(ts, ys).power(1 / p, method="cython"))
            strengths.append(value if np.isfinite(value) else None)
        alternatives.append(
            dict(period=p, ratio=ratio, in_range=low <= p <= high, segments=strengths, **_lag(s, p))
        )
    peaks = [i for i in range(1, size - 1) if power[i] > power[i - 1] and power[i] >= power[i + 1]]
    return dict(
        period=period,
        power=float(power[best]),
        alternatives=alternatives,
        edge=best in (0, size - 1),
        grid_size=size,
        peaks=[
            dict(period=1 / float(freq[i]), power=float(power[i]))
            for i in sorted(peaks, key=lambda i: -power[i])[:5]
        ],
    )


def _detect(y: Vector, noise: float, keep: Mask) -> list[tuple[int, int, int]]:
    if len(y) < 9:
        return []
    if not keep.any():
        return []
    # Remove excluded samples from the local reference as well as the trigger.
    clean = np.interp(np.arange(len(y)), np.flatnonzero(keep), y[keep])
    windows = np.lib.stride_tricks.sliding_window_view(np.pad(clean, 15, mode="reflect"), 31)
    residual = (y - np.median(windows, axis=1)) / noise
    active = (residual >= 2) & keep
    cuts = np.diff(np.r_[0, active.astype(int), 0])
    results = []
    for i, j in zip(np.flatnonzero(cuts == 1), np.flatnonzero(cuts == -1), strict=True):
        if j - i >= 2:
            peak = i + np.argmax(residual[i:j])
            if (
                peak >= 2
                and keep[peak - 2 : peak].all()
                and residual[peak] >= 5
                and (y[peak] - min(y[peak - 1], y[peak - 2]) >= 3 * noise)
            ):
                results.append((int(i), int(peak), int(j)))
    return results


def flares(s: Stream, seconds: float, seed: int = 79) -> Document:
    """Run independent positive injections at random sub-cadence phases."""
    exposure = seconds / 86400
    if not 0 < seconds <= 3600 or exposure > s.cadence * 1.05:
        raise CaseError("Check exposure seconds against typical cadence.")
    rng = Random(seed)
    events = []
    possible: list[tuple[int, int, int]] = []
    veto: set[int] = set()
    for a, b in s.segments:
        for i, peak, j in _detect(s.flux[a:b], s.white, s.keep[a:b]):
            events.append(
                dict(
                    index=a + peak,
                    day=float(s.time[a + peak]),
                    samples=j - i,
                    duration_minutes=float(s.time[a + j - 1] - s.time[a + i] + exposure) * 1440,
                )
            )
            veto.update(range(a + i - 3, a + j + 3))
        possible.extend(
            (k, a, b)
            for k in range(a + 20, b - 20)
            if k not in veto
            and s.keep[k - 2 : k + 5].all()
            and s.time[k + 4] - s.time[k - 2] <= 7 * s.cadence
        )
    trials = []
    for amplitude in (6.0, 15.0):
        for decay in (0.3, 2.0):
            selected = rng.sample(possible, min(48, len(possible)))
            hits = 0
            for k, a, b in selected:
                # A local cut contains the full 31-sample median for all scored peaks.
                start = max(a, k - 36)
                stop = min(b, k + 37)
                t = s.time[start:stop]
                onset = s.time[k] + rng.uniform(-0.5, 0.5) * s.cadence
                tau = decay * s.cadence
                left = np.maximum(t - exposure / 2 - onset, 0)
                right = np.maximum(t + exposure / 2 - onset, 0)
                avg = tau / exposure * (np.exp(-left / tau) - np.exp(-right / tau))
                y = s.flux[start:stop] + amplitude * s.white * avg
                found = _detect(y, s.white, s.keep[start:stop])
                hits += any(k - 1 <= start + p <= k + 2 for _, p, _ in found)
            trials.append(
                dict(
                    peak_sigma=amplitude,
                    decay_minutes=decay * s.cadence * 1440,
                    attempted=len(selected),
                    recovered=hits,
                    missed=len(selected) - hits,
                )
            )
    return dict(
        events=events,
        seed=seed,
        available=len(possible),
        trials=trials,
        observed_days=float(s.keep.sum()) * exposure,
        intervals_days=np.diff([e["day"] for e in events]).tolist(),
    )
