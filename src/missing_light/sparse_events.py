"""Single transit searches on contiguous measurements with local slope removal."""

import math
from dataclasses import dataclass
from decimal import Decimal

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document
from .periodic_inputs import Data
from .transit_kernel import shape


def jd(data: Data, day: float) -> str:
    return format(Decimal(data.origin) + Decimal(str(day)), "f")


def segments(data: Data) -> list[tuple[int, int]]:
    """Never use one side of a sector break to support a dip on the other."""
    if not data.rows:
        return []
    starts = [0]
    sector = np.array([r["sector"] for r in data.rows])
    dt = np.diff(data.time)
    split = sector[:-1] != sector[1:]
    for i in range(len(data.sectors)):
        same = (sector[:-1] == i) & (sector[1:] == i)
        if same.any():
            split |= same & (dt > 4 * np.median(dt[same]))
    starts.extend(int(i) + 1 for i in np.flatnonzero(split))
    return list(zip(starts, [*starts[1:], len(data.rows)], strict=True))


@dataclass
class Window:
    start: int
    time: Vector
    exposure: Vector
    flux: Vector
    weight: Vector
    mean: float
    t: Vector
    denom: float

    @classmethod
    def around(
        cls, data: Data, bounds: tuple[int, int], day: float, radius: float
    ) -> "Window | None":
        left, right = np.searchsorted(data.time, [day - radius, day + radius])
        i, j = max(bounds[0], int(left)), min(bounds[1], int(right))
        if j - i < 8:
            return None
        dates, w = data.time[i:j], data.weight[i:j]
        t = dates - np.average(dates, weights=w)
        return cls(
            i, dates, data.exposure[i:j], data.flux[i:j], w, float(w.sum()), t, float(w @ (t * t))
        )

    def residual(self, x: Vector) -> Vector:
        return np.asarray(
            x - (self.weight @ x) / self.mean - self.t * ((self.weight * self.t) @ x / self.denom),
            dtype=float,
        )

    def column(self, day: float, width: float) -> Vector:
        return shape("central", self.time - day, width, self.exposure)

    def counts(self, day: float, width: float) -> tuple[int, int, int]:
        before = self.time + self.exposure / 2 <= day - width / 2
        after = self.time - self.exposure / 2 >= day + width / 2
        return int(before.sum()), int(after.sum()), int((~(before | after)).sum())

    def filter(self, x: Vector) -> tuple[Vector, float] | None:
        r = self.residual(x)
        norm = float(self.weight @ (r * r))
        if norm <= self.mean * 1e-12:
            return None
        return -r * np.sqrt(self.weight / norm), norm**-0.5

    def fit(self, day: float, width: float) -> Document | None:
        left, right, n = self.counts(day, width)
        if n < 3 or max(left, right) < 4:
            return None
        col = self.column(day, width)
        item = self.filter(col)
        if item is None or np.sum(col > 0.05) < 3:
            return None
        kernel, error = item
        score = float(kernel @ (self.flux * np.sqrt(self.weight)))
        return dict(
            center=day,
            width=width,
            left=left,
            right=right,
            inside=n,
            score=score,
            depth_ppm=score * error,
            error_ppm=error,
        )

    def competitor(self, fit: Document) -> Document:
        """Find a change point or a single outlier on exactly the same samples."""
        t = self.time
        error = self.residual(self.flux) * np.sqrt(self.weight)
        center, width = fit["center"], fit["width"]
        best: Document = dict(kind="flat trend", day=None, gain=0.0)

        def test(name: str, at: float, x: Vector) -> None:
            kernel = self.filter(x)
            if kernel is None:
                return
            gain = float(kernel[0] @ error) ** 2
            if gain > best["gain"]:
                best.update(kind=name, day=at, gain=gain)

        spike = int(np.argmax(abs(error)))
        test("single outlier", float(t[spike]), np.asarray(t == t[spike], dtype=float))
        for at in np.unique(
            np.r_[
                np.linspace(t[0], t[-1], 81),
                np.linspace(center - 0.75 * width, center + 0.75 * width, 49),
            ]
        ):
            # Rectangular exposure averages of a step and a hinge.
            low, high = t - at - self.exposure / 2, t - at + self.exposure / 2
            test("step", float(at), np.clip(high / self.exposure, 0, 1))
            ramp = (np.maximum(0, high) ** 2 - np.maximum(0, low) ** 2) / (
                2 * self.exposure * width
            )
            test("ramp", float(at), ramp)
        best["delta_chi2"] = fit["score"] ** 2 - best["gain"]
        return best

    def bounds(self, day: float, width: float) -> Document:
        """Conservative visible extent conditional on an extrapolated local baseline."""
        off = abs(self.time - day) >= (width + self.exposure) / 2
        if off.sum() < 4:
            return {}
        w = self.weight[off]
        x = self.time - np.average(self.time[off], weights=w)
        norm = float(w @ (x[off] ** 2))
        slope = float((w * x[off]) @ self.flux[off]) / norm
        loss = np.average(self.flux[off], weights=w) + x * slope - self.flux
        margin = loss - 3 * np.sqrt(1 / self.weight + 1 / w.sum() + x * x / norm)
        low = np.flatnonzero((~off) & (margin > 0))
        if len(low) < 2:
            return {}
        a, b = low[0], low[-1]
        span = self.time[b] - self.time[a] - (self.exposure[a] + self.exposure[b]) / 2
        return dict(
            min_hours=max(0.0, float(span * 24)),
            min_depth_ppm=float(max(margin[low])),
            indices=[self.start + int(k) for k in low],
        )


def detail(data: Data, win: Window, seed: Document) -> Document:
    w = seed["width"]
    day = seed["center"]
    fits = [
        f for v in np.linspace(-0.15, 0.15, 37) if (f := win.fit(day + float(v) * w, w)) is not None
    ]
    fit = max(fits, key=lambda f: f["score"])
    center = fit["center"]
    alt = win.competitor(fit)
    x = win.column(center, w)
    corrected = win.flux + fit["depth_ppm"] * x
    residual = win.residual(corrected)
    z = residual * np.sqrt(win.weight)
    scatter = max(1.0, float(np.median(abs(z - np.median(z))) * 1.4826))
    outside = x < 1e-5
    pairs = outside[1:] & outside[:-1]
    lag = None
    if pairs.sum() >= 16:
        a, b = z[:-1][pairs], z[1:][pairs]
        if np.ptp(a) > 1e-6 and np.ptp(b) > 1e-6:
            lag = float(np.corrcoef(a, b)[0, 1])
    # Profile level, slope and depth out of the timing derivative.
    dt = w / 1000
    derivative = win.residual((win.column(center + dt, w) - win.column(center - dt, w)) / (2 * dt))
    base = win.residual(x)
    derivative -= base * float((win.weight * base) @ derivative) / float((win.weight * base) @ base)
    info = float(win.weight @ derivative**2) * fit["depth_ppm"] ** 2
    error = max(w / 240, scatter / math.sqrt(info)) if info > 1e-10 else None
    partial = min(fit["left"], fit["right"]) < 4
    status = "isolated candidate"
    if partial:
        status = "missing earlier baseline" if fit["left"] < 4 else "missing later baseline"
        error = None
    elif fit["score"] / scatter < data.limits.threshold or (lag is not None and abs(lag) >= 0.5):
        status = "unresolved variability"
    elif error is None or error > w / 4:
        status = "uncertain timing"
    if alt["delta_chi2"] <= 6 * scatter**2:
        status = "artifact alternative"
    return dict(
        fit,
        partial=partial,
        status=status,
        jd=jd(data, center) if not partial else None,
        sigma_days=error,
        alternative=alt,
        lag_one=lag,
        scatter=scatter,
        segment_start=win.start,
        baseline=(corrected - residual).tolist(),
        model=(win.flux - residual).tolist(),
        bounds={} if status == "artifact alternative" else win.bounds(center, w),
    )


def visit_lag(data: Data, bounds: tuple[int, int], events: list[Document]) -> float | None:
    """Use a longer off-event baseline when a local correlation is poorly measured."""
    start, end = bounds
    t = data.time[start:end]
    use = np.ones(len(t), dtype=bool)
    for event in events:
        use &= abs(t - event["center"]) > (event["width"] + data.exposure[start:end]) / 2
    dt = np.diff(t)
    typical = np.median(dt)
    adjacent = use[1:] & use[:-1] & (abs(dt - typical) <= 0.1 * typical)
    if adjacent.sum() < 30:
        return None
    weight = data.weight[start:end]
    w = weight[use]
    x = t - np.average(t[use], weights=w)
    y = data.flux[start:end]
    slope = float((w * x[use]) @ y[use]) / float(w @ (x[use] ** 2))
    z = np.clip((y - np.average(y[use], weights=w) - slope * x) * np.sqrt(weight), -3, 3)
    a, b = z[:-1][adjacent], z[1:][adjacent]
    if np.ptp(a) < 1e-6 or np.ptp(b) < 1e-6:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def detect(data: Data, runs: list[tuple[int, int]]) -> Document:
    """Keep local peaks across all widths. Do not attach a period to any event."""
    seeds = []
    tested = valid = 0
    visits = 0
    for bounds in runs:
        i, j = bounds
        if j - i < 8:
            continue
        for hours in data.limits.hours:
            w = hours / 24
            step = min(data.limits.drift, 1 / 12) * w
            start = data.time[i] - w / 2
            count = 1 + math.ceil((data.time[j - 1] + w / 2 - start) / step)
            tested += count
            if tested > 120000:
                raise CaseError("Narrow the duration bank or time range for local screening.")
            for pos in range(count):
                day = float(start + pos * step)
                win = Window.around(data, bounds, day, 2 * w)
                if win is None:
                    continue
                visits += len(win.time)
                if visits > 24_000_000:
                    raise CaseError("Local windows exceed the sample budget.")
                fit = win.fit(day, w)
                if fit is None:
                    continue
                valid += 1
                if fit["score"] >= data.limits.threshold:
                    seeds.append((fit, bounds))
    events: list[Document] = []
    groups: dict[tuple[int, int], list[Document]] = {}
    for seed, bounds in sorted(seeds, key=lambda pair: -pair[0]["score"]):
        if any(
            abs(seed["center"] - e["center"]) < 0.75 * (seed["width"] + e["width"]) for e in events
        ):
            continue
        if len(events) >= 64:
            raise CaseError("More than 64 events. Narrow the visits or raise the score threshold.")
        window = Window.around(data, bounds, seed["center"], 2 * seed["width"])
        assert window is not None
        event = detail(data, window, seed)
        events.append(event)
        groups.setdefault(bounds, []).append(event)
    for bounds, group in groups.items():
        lag = visit_lag(data, bounds, group)
        for event in group:
            event["visit_lag_one"] = lag
            if lag is not None and abs(lag) >= 0.5 and event["status"] == "isolated candidate":
                event["status"] = "unresolved variability"
    events.sort(key=lambda e: e["center"])
    for index, event in enumerate(events, 1):
        event["id"] = index
    return dict(
        events=events, valid_trials=valid, trials=tested, crossings=len(seeds), visits=visits
    )
