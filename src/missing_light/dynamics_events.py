"""Measure changes without conflating a clock edit or aperture change with dynamics."""

from decimal import Decimal
from math import hypot, sqrt
from pathlib import Path

import numpy as np

from .activity import Vector
from .contact_fit import Samples, symmetric
from .evidence import CaseError, Document, fields, integer, text
from .follow_photometry import extract
from .night_clock import bounded, epoch, items

DAY = 1440


def measure(
    raw: Document, centre: Decimal, path: Path, plan: Document, seen: set[tuple[str, str]]
) -> Document:
    w = fields(raw, {"selection", "duration_min", "exposure_s", "noise_ppm"})
    width = bounded(w["duration_min"], "initial duration", 2, 700)
    exp = bounded(w["exposure_s"], "exposure", 0.1, 3600) / 60
    sigma = bounded(w["noise_ppm"], "scatter", 0.01, 1e6)
    window = dict(
        bjd_tdb=format(centre, ".16f"), aperture=plan["target"], exposure_s=w["exposure_s"]
    )
    table = extract(path, w["selection"], window, plan["kind"])
    keys = {
        (v, c)
        for v in (table["upstream"], table["table_sha256"], "id:" + table["observation"])
        if v
        for c in table["cadences"]
    }
    if keys & seen:
        raise CaseError("Do not reuse an exposure in different events.")
    seen.update(keys)
    if len(seen) > 240000:
        raise CaseError("Reduce the total number of selected exposures.")
    t = np.array(table["times"])
    record: Document = dict(table=table, reason="Insufficient baseline or transit samples")
    if len(t) < 14:
        return record
    series = Samples(t, np.full(len(t), exp), np.array(table["ppm"]), np.full(len(t), sigma), width)
    result = symmetric(series)
    offset, duration, flat, _ = result.params
    depth = result.coef[2]
    cov = result.covariance()
    record["model_ppm"] = (series.flux - result.residual * sigma).tolist()
    mid = t - offset
    if (
        min(
            np.sum(mid + exp / 2 <= -duration / 2),
            np.sum(mid - exp / 2 >= duration / 2),
            np.sum(abs(mid) + exp / 2 < duration / 2),
        )
        < 3
    ):
        return record
    if (
        not result.converged
        or cov is None
        or abs(offset) > 0.49 * width
        or duration <= 0.501 * width
        or duration >= 1.649 * width
        or flat <= 0.001
        or flat >= 0.979
    ):
        return dict(record, reason="Unresolved contact fit")
    redchi = result.chi / (len(t) - 6)
    cov *= max(1.0, redchi)
    se = np.sqrt(np.diag(cov))
    if depth < 5 * se[2] or se[3] > 0.2 * duration or se[4] > 0.3 * duration:
        return dict(record, reason="Weak or poorly timed dip")
    # Positive residual structure within the profile is a warning, not spot identification.
    resid = np.where(result.loss > 0.2, result.residual, 0.0)
    peak = max(float(max(resid)), float(max(np.convolve(resid, np.ones(3) / sqrt(3), "valid"))))
    return dict(
        record,
        reason=None,
        bjd_tdb=format(centre + Decimal(str(offset)) / DAY, ".14f"),
        sigma_min=float(se[3]),
        duration=[float(duration), float(se[4])],
        depth=[float(depth), float(se[2])],
        reduced_chi2=redchi,
        peak=peak,
        anomaly=bool(peak > 5 or redchi > 4),
        covariance=cov[np.ix_([3, 4, 2], [3, 4, 2])].tolist(),
    )


def measurement(raw: object) -> Document:
    value = fields(raw, {"bjd_tdb", "sigma_min", "depth", "duration"})
    epoch(value["bjd_tdb"])
    bounded(value["sigma_min"], "timing error", 0.00001, 1e4)
    for what in ("depth", "duration"):
        if value[what] is not None:
            pair = items(value[what], what, 2, 2)
            for x in pair:
                bounded(x, what, 1e-7, 1e6)
    return dict(value, reason=None)


def read_series(plan: Document, path: Path) -> list[Document]:
    planets = []
    sources: set[str] = set()
    seen: set[tuple[str, str]] = set()
    labels = set()
    cutoff = Decimal(plan["train_through"])
    for item in items(plan["planets"], "signals", 1, 8):
        planet = fields(item, {"name", "epoch", "period_days", "events"})
        name = text(planet["name"], "signal", 80)
        if name in labels:
            raise CaseError("Provide distinct signal names.")
        labels.add(name)
        epoch(planet["epoch"])
        origin = Decimal(planet["epoch"])
        period = bounded(planet["period_days"], "period", 0.1, 5000)
        rows = []
        cycles = set()
        for value in items(planet["events"], "events", 1, 512):
            direct = isinstance(value, dict) and "measurement" in value
            key = "measurement" if direct else "window"
            raw = fields(
                value,
                {
                    "cycle",
                    "source",
                    "setting",
                    "correction_min",
                    "clock_sigma_min",
                    "spot",
                    "share",
                    "share_sigma",
                    key,
                },
            )
            n = integer(raw["cycle"], "cycle", 0, 100000)
            source = text(raw["source"], "event source", 120)
            if n in cycles or source in sources:
                raise CaseError("Duplicate cycle or event source.")
            cycles.add(n)
            sources.add(source)
            if len(sources) > 2048:
                raise CaseError("Reduce the event count.")
            setting = text(raw["setting"], "band and aperture", 96)
            if type(raw["spot"]) is not bool:
                raise CaseError("Specify a spot flag.")
            share = bounded(raw["share"], "fraction", 0.001, 1)
            ds = bounded(raw["share_sigma"], "fraction uncertainty", 0, 0.5)
            correction = bounded(raw["correction_min"], "clock adjustment", -720, 720)
            error = bounded(raw["clock_sigma_min"], "clock uncertainty", 0, 720)
            expected = origin + n * Decimal(str(period))
            epoch(format(expected, ".14f"))
            if not direct:
                window = fields(raw[key], {"duration_min", "exposure_s", "noise_ppm", "selection"})
                if bounded(window["duration_min"], "duration", 2, 700) >= period * DAY / 2:
                    raise CaseError("Use one transit per fitted window.")
                limits = fields(window["selection"], {"table", "limits_min", "mask"})
                if any(
                    abs(bounded(v, "time limit", -1440, 1440)) >= period * DAY / 2
                    for v in items(limits["limits_min"], "limits", 2, 2)
                ):
                    raise CaseError("Select less than half a cycle on either side.")
            info = (
                measurement(raw[key]) if direct else measure(raw[key], expected, path, plan, seen)
            )
            row = dict(
                cycle=n,
                source=source,
                expected=format(expected, ".14f"),
                setting=setting,
                early=expected <= cutoff,
                correction_min=correction,
                share=share,
                flagged=raw["spot"] or info.get("anomaly", False),
                **info,
            )
            if direct and row["duration"] and row["duration"][0] >= period * DAY / 2:
                raise CaseError("Duration exceeds the single-event window.")
            if not row["reason"]:
                observed = Decimal(row["bjd_tdb"])
                offset = float(observed - expected) * DAY
                sigma = hypot(row["sigma_min"], error)
                if max(abs(offset), abs(offset + correction)) + 3 * sigma >= period * DAY / 2:
                    row["reason"] = "Ambiguous cycle"
                else:
                    row.update(raw_min=offset, corrected_min=offset + correction, error_min=sigma)
                    if row["depth"]:
                        d, s = row["depth"]
                        row["intrinsic"] = [d / share, hypot(s / share, d * ds / share**2)]
            rows.append(row)
        rows.sort(key=lambda r: r["cycle"])
        planets.append(dict(name=name, epoch=planet["epoch"], period_days=period, rows=rows))
    return planets


def regression(design: Vector, y: Vector, error: Vector) -> tuple[Vector, Vector, Vector] | None:
    x = design / error[:, None]
    u, s, vt = np.linalg.svd(x, full_matrices=False)
    if len(y) <= x.shape[1] or s[-1] <= s[0] * 1e-10:
        return None
    basis = vt.T / s
    coef = basis @ (u.T @ (y / error))
    z = (y - design @ coef) / error
    return coef, basis @ basis.T, z


def trend(rows: list[Document], metric: str, controlled: bool) -> Document:
    key = "intrinsic" if metric == "depth" and controlled else metric
    group = [
        r for r in rows if not r["reason"] and r.get(key) and not (controlled and r["flagged"])
    ]
    output: Document = dict(count=len(group), slope=None, reason="Need four supported measurements")
    if len(group) < 4:
        return output
    t = np.array(
        [float(Decimal(r["expected"]) - Decimal(group[0]["expected"])) / 365.25 for r in group]
    )
    values, err = np.array([r[key] for r in group]).T
    settings = sorted({r["setting"] for r in group}) if controlled else []
    if len(settings) > 32:
        return dict(output, reason="Too many observing settings")
    columns = [np.ones(len(t)), t - t.mean()]
    columns.extend(np.array([float(r["setting"] == s) for r in group]) for s in settings[1:])
    design = np.column_stack(columns)
    fit = regression(design, values, err)
    if fit is None or len(t) - len(columns) < 2:
        return dict(output, reason="Trend confounded with observing settings")
    coef, cov, res = fit
    chi = float(res @ res)
    se = sqrt(cov[1, 1] * max(1.0, chi / (len(t) - len(columns))))
    # Case deletion from the weighted hat matrix, including leverage-one failures.
    normalized = design / err[:, None]
    influence = normalized @ cov
    leverage = np.sum(influence * normalized, axis=1)
    omitted = None
    if np.max(leverage) < 1 - 1e-9:
        slopes = coef[1] - influence[:, 1] * res / (1 - leverage)
        omitted = [float(min(slopes)), float(max(slopes))]
    return dict(
        count=len(t),
        slope=float(coef[1]),
        error=se,
        chi2=chi,
        reason=None,
        omitted=omitted,
        settings=settings,
        span_years=float(np.ptp(t)),
        persistent=bool(omitted and omitted[0] * omitted[1] > 0 and abs(coef[1]) >= 3 * se),
        fitted=dict(zip([r["source"] for r in group], (design @ coef).tolist(), strict=True)),
    )


def clock(planet: Document, mode: str, delays: dict[int, float] | None = None) -> Document:
    """Profile only on earlier centres. Later residuals include shared prediction covariance."""
    selected = [
        r for r in planet["rows"] if not r["reason"] and (mode != "Clean" or not r["flagged"])
    ]
    cycles = np.array([r["cycle"] for r in selected], dtype=float)
    early = np.array([r["early"] for r in selected], dtype=bool)
    if sum(early) < 3:
        return dict(points=[], reason="Need three earlier centres")
    obs = np.array([r["raw_min" if mode == "Original" else "corrected_min"] for r in selected])
    timing = np.array([r["error_min"] for r in selected])
    model = np.array([delays[r["cycle"]] if delays else 0.0 for r in selected])
    pivot = float(np.mean(cycles[early]))
    x = np.column_stack((np.ones(len(obs)), cycles - pivot))
    fit = regression(x[early], (obs - model)[early], timing[early])
    if fit is None:
        raise CaseError("Singular timing fit.")
    coef, cov, z = fit
    predicted = x @ coef + model
    residual = obs - predicted
    var = np.sum((x @ cov) * x, axis=1)
    late = residual[~early]
    new = x[~early]
    forecast = np.diag(timing[~early] ** 2) + new @ cov @ new.T
    score = float(late @ np.linalg.solve(forecast, late)) if len(late) else None
    points = []
    for j, r in enumerate(selected):
        points.append(
            dict(
                source=r["source"],
                cycle=r["cycle"],
                early=r["early"],
                residual_min=float(residual[j]),
                prediction_min=float(predicted[j]),
                prediction_error_min=sqrt(max(0.0, var[j])),
                error_min=r["error_min"],
                time=r["expected"],
                flagged=r["flagged"],
            )
        )
    ref = Decimal(planet["epoch"]) + Decimal(str((coef[0] - pivot * coef[1]) / DAY))
    return dict(
        points=points,
        reason=None,
        epoch=format(ref, ".14f"),
        pivot=pivot,
        period_days=planet["period_days"] + coef[1] / DAY,
        correction=coef.tolist(),
        covariance=cov.tolist(),
        training_chi2=float(z @ z),
        training_dof=len(z) - 2,
        test_chi2=score,
        test_count=len(late),
        test_rms=float(np.sqrt(np.mean(late**2))) if len(late) else None,
    )


def pairing(a: Document, b: Document, mode: str) -> Document:
    # Match without reusing an epoch. This is descriptive, not a significance test.
    x, y = (r["clocks"][mode]["points"] for r in (a, b))
    tolerance = min(a["period_days"], b["period_days"]) / 2
    pairs = []
    if x and y:
        times = np.array([float(r["time"]) for r in x])
        used = set()
        for row in y:
            diff = np.abs(times - float(row["time"]))
            j = int(np.argmin(diff))
            if j not in used and diff[j] <= tolerance:
                used.add(j)
                pairs.append(
                    [x[j]["residual_min"], row["residual_min"], x[j]["cycle"], row["cycle"]]
                )
    correlation = None
    if len(pairs) >= 4:
        offsets = np.array(pairs)[:, :2]
        if min(np.std(offsets, axis=0)) > 1e-8:
            correlation = float(np.corrcoef(offsets.T)[0, 1])
    return dict(first=a["name"], second=b["name"], pairs=pairs, correlation=correlation)


def analyze(plan: Document, path: Path) -> Document:
    from .dynamics_gravity import compare

    fields(plan, {"target", "format", "clock", "kind", "planets", "train_through", "dynamics"})
    epoch(plan["train_through"])
    planets = read_series(plan, path)
    modes = ("Original", "Adjusted", "Clean")
    for planet in planets:
        planet["clocks"] = {mode: clock(planet, mode) for mode in modes}
        planet["changes"] = {
            k: dict(raw=trend(planet["rows"], k, False), clean=trend(planet["rows"], k, True))
            for k in ("duration", "depth")
        }
    pairs = {
        m: [pairing(a, b, m) for j, a in enumerate(planets) for b in planets[j + 1 :]]
        for m in modes
    }
    return dict(planets=planets, pairs=pairs, comparison=compare(planets, plan["dynamics"]))
