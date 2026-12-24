"""Segment-local baseline estimates on observed timestamps, in relative days."""

import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from itertools import pairwise
from statistics import median

from .evidence import CaseError

METHODS = ("median", "biweight", "spline")
Trend = list[float | None]


@dataclass(frozen=True)
class Settings:
    method: str
    window_hours: float
    gap_hours: float

    def __post_init__(self) -> None:
        if self.method not in METHODS or not all(
            0 < x <= 240000 for x in (self.window_hours, self.gap_hours)
        ):
            raise CaseError("Choose a known method and positive hours up to 240000.")


def location(values: list[float], robust: bool) -> float | None:
    if len(values) < 5:
        return None
    center = median(values)
    if robust:
        scale = 5 * median(abs(y - center) for y in values)
        if scale:
            weight = offset = 0.0
            for y in values:
                u = (y - center) / scale
                if abs(u) < 1:
                    w = (1 - u * u) ** 2
                    weight += w
                    offset += w * (y - center)
            center += offset / weight
    return center if center > 0 else None


def _cubic(x: list[float], y: Trend, t: float) -> float | None:
    j = bisect_left(x, t)
    if x[j] == t:
        return y[j]
    i = j - 1
    a, b = y[i], y[j]
    if a is None or b is None:
        return None
    h = x[j] - x[i]
    slope = (b - a) / h

    def tangent(k: int, neighbor: int, value: float) -> float:
        if neighbor < 0 or neighbor >= len(y):
            return slope
        other = y[neighbor]
        if other is None:
            return slope
        step = x[neighbor] - x[k]
        adj = (other - value) / step
        if slope * adj <= 0:
            return 0.0
        w = 2 * abs(step) + h
        v = 2 * h + abs(step)
        return (w + v) / (w / slope + v / adj)

    u = (t - x[i]) / h
    return (
        a
        + (b - a) * u * u * (3 - 2 * u)
        + h * u * (1 - u) * ((1 - u) * tangent(i, i - 1, a) - u * tangent(j, j + 1, b))
    )


@dataclass
class Series:
    time: list[float]
    flux: list[float]
    config: Settings
    segments: list[tuple[int, int]]

    @classmethod
    def prepare(
        cls, time: list[float], flux: list[float], config: Settings, breaks: tuple[int, ...] = ()
    ) -> "Series":
        if not time or len(time) != len(flux) or any(b <= a for a, b in pairwise(time)):
            raise CaseError("Use distinct, increasing usable sample times.")
        cuts = {0, len(time), *breaks}
        cuts.update(
            i + 1
            for i, (a, b) in enumerate(pairwise(time))
            if (b - a) * 24 > config.gap_hours + 1e-10
        )
        return cls(time, flux, config, list(pairwise(sorted(cuts))))

    @property
    def radius(self) -> float:
        return self.config.window_hours / 48

    def bounds(self, i: int, start: int, end: int) -> tuple[int, int]:
        t = self.time[i]
        return (
            bisect_left(self.time, t - self.radius, start, end),
            bisect_right(self.time, t + self.radius, start, end),
        )

    def fit(self, excluded: set[int], *, omit_self: set[int] | None = None) -> Trend:
        """With omit_self, each requested point gets its own one-point deletion fit."""
        answer: Trend = [None] * len(self.time)
        spline = self.config.method == "spline"
        work = 0
        for start, end in self.segments:
            if end - start < 5:
                continue
            anchors: list[float] = []
            levels: Trend = []
            support = []
            anchor_ids = []
            counts = [0]
            for k in range(start, end):
                counts.append(counts[-1] + (k not in excluded))
            for i in range(start, end):
                a, b = self.bounds(i, start, end)
                count = counts[b - start] - counts[a - start]
                support.append(count)
                if (
                    spline
                    and anchors
                    and i != end - 1
                    and self.time[i] - anchors[-1] < self.radius * 2 / 3
                ):
                    continue
                anchor_ids.append(i)
                work += b - a
                if work > 40_000_000:
                    raise CaseError("Reduce the window or split the table to limit fitting cost.")
                anchors.append(self.time[i])
                values = (
                    self.flux[a:b]
                    if not excluded
                    else [self.flux[k] for k in range(a, b) if k not in excluded]
                )
                if not spline and omit_self and i in omit_self:
                    values.remove(self.flux[i])
                levels.append(location(values, self.config.method != "median"))
            if spline:
                for i, n in enumerate(support, start):
                    # Never fill an unsupported hole merely because distant knots exist.
                    if n < 5:
                        continue
                    if not omit_self or i not in omit_self:
                        answer[i] = _cubic(anchors, levels, self.time[i])
                    elif n > 5:
                        j = bisect_left(anchor_ids, i)
                        left = max(0, j - 2)
                        local: Trend = []
                        for k in anchor_ids[left : j + 2]:
                            a, b = self.bounds(k, start, end)
                            work += b - a
                            if work > 40_000_000:
                                raise CaseError("Reduce the window or split the table.")
                            local.append(
                                location(
                                    [
                                        self.flux[p]
                                        for p in range(a, b)
                                        if p != i and p not in excluded
                                    ],
                                    True,
                                )
                            )
                        answer[i] = _cubic(anchors[left : j + 2], local, self.time[i])
            else:
                answer[start:end] = levels
        return answer

    def flags(self, trend: Trend) -> dict[int, str]:
        flags = {}
        for a, b in self.segments:
            residuals = {
                i: self.flux[i] / level - 1 for i in range(a, b) if (level := trend[i]) is not None
            }
            if len(residuals) < 5:
                continue
            center = median(residuals.values())
            sigma = max(1e-12, 1.4826 * median(abs(y - center) for y in residuals.values()))
            z = {i: (r - center) / sigma for i, r in residuals.items()}
            for i, s in z.items():
                if s >= 5 and i not in flags:
                    j = i + 1
                    while z.get(j, 0) >= 2:
                        flags[j] = "positive tail"
                        j += 1
                    flags[i] = "positive spike" if j == i + 1 else "positive peak"
                elif s <= -5 and min(z.get(i - 1, 0), z.get(i + 1, 0)) > -2:
                    flags[i] = "isolated negative"
        return flags

    def initial(self) -> tuple[Trend, dict[int, str], set[int], Trend]:
        intact = self.fit(set())
        flags = self.flags(intact)
        masked = {i for i, flag in flags.items() if flag.startswith("positive")}
        return intact, flags, masked, self.fit(masked) if masked else intact

    def corrected(self, trend: Trend) -> list[float]:
        if None in trend:
            raise CaseError("Insufficient baseline support.")
        return [y / v for y, v in zip(self.flux, trend, strict=True) if v is not None]


def predicted(times: list[float], epoch: float, period: float, hours: float) -> set[int]:
    return {i for i, t in enumerate(times) if abs(math.remainder(t - epoch, period)) <= hours / 48}
