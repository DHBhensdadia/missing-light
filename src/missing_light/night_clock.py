"""Propagate each ephemeris at its own pivot, retaining the timing hypotheses."""

from math import hypot, sqrt
from statistics import NormalDist

import numpy as np

from .evidence import CaseError, Document, decimal_days, fields, integer, number, text

MINUTES = 1440
Z = NormalDist().inv_cdf(0.975)
EDGE = NormalDist().inv_cdf(0.9875)


def bounded(value: object, name: str, low: float, high: float) -> float:
    v = number(value, name)
    if not low <= v <= high:
        raise CaseError(f"{name} must be between {low} and {high}.")
    return v


def items(value: object, name: str, low: int, high: int) -> list[object]:
    if not isinstance(value, list) or not low <= len(value) <= high:
        raise CaseError(f"Supply {low} to {high} entries for {name}.")
    return value


def epoch(value: object) -> float:
    return bounded(float(decimal_days(value, "BJD TDB")), "full BJD TDB", 2400000, 2600000)


def linear(s: Document, n: int) -> Document:
    fields(s, {"epoch", "period_days", "covariance_days2", "duration_min", "duration_error_min"})
    period = bounded(s["period_days"], "period in days", 0.05, 10000)
    length = bounded(s["duration_min"], "duration in minutes", 1, 720)
    error = bounded(s["duration_error_min"], "duration uncertainty", 0, 360)
    if length <= EDGE * error or length + EDGE * error >= period * MINUTES:
        raise CaseError("Use physical joint draws for these uncertain durations.")
    cov = [
        [bounded(q, "covariance", -1e5, 1e5) for q in items(row, "matrix row", 2, 2)]
        for row in items(s["covariance_days2"], "covariance matrix", 2, 2)
    ]
    (a, b), (c, d) = cov
    if (
        a < 0
        or d < 0
        or abs(b - c) > 1e-10 * max(abs(b), abs(c))
        or abs(b) > sqrt(a * d) * (1 + 1e-12)
    ):
        raise CaseError("Supply a symmetric positive semidefinite timing covariance.")
    centre = epoch(s["epoch"]) + period * n
    sigma = sqrt(max(0, a + 2 * n * b + n * n * d)) * MINUTES
    spread = hypot(sigma, error / 2)
    return dict(
        mid=centre,
        sigma_min=sigma,
        period_days=period,
        duration_min=length,
        centre_min=[-Z * sigma, Z * sigma],
        ingress_min=[-length / 2 - EDGE * spread, -length / 2 + EDGE * spread],
        egress_min=[length / 2 - EDGE * spread, length / 2 + EDGE * spread],
        covariance_days2=cov,
        method="Gaussian covariance",
    )


def threshold(w: Document, limit: float) -> int | None:
    """First cycle from here where the central 95% span reaches a fixed length."""
    if "covariance_days2" not in w:
        return None
    (a, b), (_, d) = w["covariance_days2"]
    low = int(w["cycle"])
    high = 1000000

    def reached(cycle: int) -> bool:
        n = cycle - w["pivot"]
        width = 2 * (Z * (sqrt(max(0.0, a + 2 * n * b + n * n * d)) * MINUTES))
        return bool(width >= limit)

    if reached(low):
        return low
    if not reached(high):
        return None
    # The sublevel set of the convex variance quadratic is a single interval.
    # The initial cycle is inside it, even when uncertainty initially decreases.
    while high - low > 1:
        trial = (low + high) // 2
        if reached(trial):
            high = trial
        else:
            low = trial
    return high


def sampled(s: Document, n: int) -> Document:
    fields(s, {"draws"})
    values = []
    for sample in items(s["draws"], "joint draws", 80, 20000):
        t, p, drift, length = items(sample, "epoch, period, period increment and duration", 4, 4)
        days = bounded(p, "period", 0.05, 10000)
        inc = bounded(drift, "period increment", -1, 1)
        duration = bounded(length, "duration", 1, 720)
        if min(days, days + n * inc) * MINUTES <= duration:
            raise CaseError("The sampled period must exceed the duration throughout.")
        values.append([epoch(t) + n * days + 0.5 * n * (n - 1) * inc, days + n * inc, duration])
    times, periods, width = np.asarray(values).T
    centre = float(np.median(times))
    mid = (times - centre) * MINUTES
    return dict(
        mid=centre,
        period_days=float(np.median(periods)),
        duration_min=float(np.median(width)),
        sigma_min=float(np.std(mid, ddof=1)),
        centre_min=np.quantile(mid, [0.025, 0.975]).tolist(),
        ingress_min=np.quantile(mid - width / 2, [0.0125, 0.9875]).tolist(),
        egress_min=np.quantile(mid + width / 2, [0.0125, 0.9875]).tolist(),
        method="Joint draws",
        sample_count=len(values),
    )


def forecasts(
    models: object, before: float, after: float, fit: Document | None = None
) -> list[Document]:
    windows: list[Document] = []
    names = set()
    used = False
    for value in items(models, "clock hypotheses", 1, 12):
        model = fields(value, {"name", "cycles", "solution"})
        name = text(model["name"], "model name", 80)
        if name in names:
            raise CaseError("Use distinct model names.")
        names.add(name)
        sol = model["solution"]
        if not isinstance(sol, dict):
            raise CaseError("Provide a clock solution.")
        warnings = []
        if "contact" in sol:
            fields(sol, {"contact", "duration_min", "duration_error_min"})
            if fit is None or not fit["clock"]["primary"]:
                raise CaseError("This model requires a verified case with a fitted period.")
            choices = [fit["clock"]["primary"], *fit["clock"]["alternatives"]]
            i = integer(sol["contact"], "clock index", 0, len(choices) - 1)
            source = choices[i]
            if source["status"] in ("timing tension", "ambiguous forecast"):
                raise CaseError(
                    "This contact clock lacks a defensible forecast. Revisit the timing fit."
                )
            if source["status"] != "linear fit":
                warnings.append(source["status"])
            if len(choices) > 1:
                warnings.append("Other cycle assignments exist")
            if fit["clock"]["truncated"]:
                warnings.append("Cycle enumeration was truncated")
            sol = {k: sol[k] for k in ("duration_min", "duration_error_min")}
            sol.update(
                {k: source[k] for k in ("epoch", "period_days", "pivot", "covariance_days2")}
            )
            used = True
        if "pivot" not in sol:
            raise CaseError("Provide the cycle of the reference epoch.")
        pivot = integer(sol["pivot"], "pivot", -1000000, 1000000)
        params = {k: v for k, v in sol.items() if k != "pivot"}
        previous = None
        for cycle in items(model["cycles"], "requested cycles", 1, 32):
            k = integer(cycle, "cycle", -1000000, 1000000)
            if previous is not None and k <= previous:
                raise CaseError("Provide increasing, distinct cycle numbers for each model.")
            previous = k
            if len(windows) >= 32:
                raise CaseError("Select at most 32 windows.")
            w = (sampled if "draws" in params else linear)(params, k - pivot)
            bounded(w["mid"], "forecast BJD TDB", 2400000, 2600000)
            half = w["duration_min"] / 2
            band = w["centre_min"]
            span = band[1] - band[0]
            notes = warnings.copy()
            if span >= 2 * half:
                notes.append("Timing span reaches the transit duration")
            if span >= MINUTES * w["period_days"]:
                notes.append("Timing spans adjacent cycles")
            padded = [
                min(-half, w["ingress_min"][0]) - before,
                max(half, w["egress_min"][1]) + after,
            ]
            if padded[1] - padded[0] >= w["period_days"] * MINUTES:
                notes.append("Visit envelope reaches one orbital period")
            w.update(
                model=name,
                cycle=k,
                pivot=pivot,
                span_min=span,
                visit_min=padded,
                nominal_min=[-half - before, half + after],
                warnings=notes,
                bjd_tdb=f"{w['mid']:.9f}",
                stale=span >= 2 * half,
            )
            w["duration_threshold_cycle"] = threshold(w, 2 * half)
            windows.append(w)
    if fit is not None and not used:
        raise CaseError("Select at least one contact clock when using a case.")
    return windows


def compare(windows: list[Document], values: object) -> list[Document]:
    available = {(w["model"], w["cycle"]): w for w in windows}
    results = []
    for value in items(values, "later times", 1, 32):
        obs = fields(value, {"model", "cycle", "bjd_tdb", "sigma_min"})
        k = integer(obs["cycle"], "cycle", -1000000, 1000000)
        name = text(obs["model"], "model", 80)
        w = available.pop((name, k), None)
        if w is None:
            raise CaseError("Match each later observation to one requested model and cycle.")
        delta = (epoch(obs["bjd_tdb"]) - w["mid"]) * MINUTES
        sd = bounded(obs["sigma_min"], "timing error", 0, 1440)
        error = hypot(w["sigma_min"], sd)
        left, right = w["centre_min"]
        results.append(
            dict(
                **obs,
                delta_min=delta,
                combined_sigma_min=error,
                inside=left - 1e-6 <= delta <= right + 1e-6,
                standardized=delta / error if error else None,
                stale=w["stale"],
            )
        )
    return results
