"""Keep single-observation exploration separate from paired search experiments."""

from decimal import Decimal
from importlib.metadata import version
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np

from .activity import Stream, flares, rotation, scatter_curve
from .baseline import predicted
from .evidence import CaseError, Document, Observation, decode, read_input
from .job_plan import fingerprint
from .linked import Clock
from .trial_design import _series, curve_at, manifest_at
from .trial_models import NULLS
from .trial_score import match
from .variation_models import Fit, shared
from .variation_search import METHODS, reductions, sensitivity


def inspect(
    obs: Observation,
    grid: Document,
    gap: float,
    bounds: tuple[float, float],
    seconds: float,
    clock: Clock | None,
    comparisons: list[Observation],
    holdouts: list[Observation],
) -> Document:
    t, y, meta = _series(obs)
    mask = set()
    if clock:
        mask = predicted(
            t,
            float(Decimal(clock.epoch) - Decimal(meta["origin"])),
            float(clock.period),
            float(clock.duration),
        )
    s = Stream.make(t, y, gap, mask)
    rot = rotation(s, *bounds)
    start = perf_counter()
    try:
        fit = shared(s, obs, comparisons, holdouts)
    except (CaseError, np.linalg.LinAlgError) as exc:
        fit = Fit(np.zeros_like(s.flux), dict(reason=str(exc)))
    elapsed = perf_counter() - start
    rows = reductions(s, grid, rot, fit, traces=True)
    if "seconds" in rows["shared"]:
        rows["shared"]["seconds"] += elapsed
    ordered = sorted(
        (Decimal(p.time), str(p.cadence), p.time)
        for p in obs.samples.values()
        if p.time is not None and p.flux is not None and not p.quality
    )
    return dict(
        version="variability/1",
        source=obs.fingerprint,
        metadata=obs.metadata,
        normalization=meta,
        grid=grid,
        gap_hours=gap,
        exposure_s=seconds,
        rotation_days=bounds,
        mask=dict(epoch=clock.epoch, period=clock.period) if clock else None,
        time=t,
        flux_ppm=(s.flux * 1e6).tolist(),
        cadences=[p[1] for p in ordered],
        offsets=[p[2] for p in ordered],
        excluded=sorted(mask),
        segments=s.segments,
        white_ppm=s.white * 1e6,
        noise=scatter_curve(s, grid["hours"]),
        rotation=rot,
        flares=flares(s, seconds),
        reductions=rows,
        summary=sensitivity(rows),
    )


def _trial(
    curves: dict[str, Document],
    target: Document,
    grid: Document,
    gap: float,
    bounds: tuple[float, float],
) -> Document:
    time = curves["original"]["time"]
    by_arm = {}
    for arm, curve in curves.items():
        if curve["time"] != time:
            raise CaseError("Trial times differ across arms.")
        s = Stream.make(time, curve["flux"], gap, set())
        rot = rotation(s, *bounds)
        models = reductions(
            s,
            grid,
            rot,
            Fit(np.zeros_like(s.flux), dict(reason="No independent references in trial")),
            traces=True,
        )
        by_arm[arm] = models
    base = by_arm["original"]
    injected = by_arm["injected"]
    deficit = np.asarray(curves["original"]["flux"]) - np.asarray(curves["injected"]["flux"])
    power = float(deficit @ deficit)
    veto = target["control"]["veto"]
    reference = float(deficit.max()) * 1e6
    for name, row in injected.items():
        if row["status"] == "ok":
            row["match"] = match(target, row)
            if base[name]["status"] == "ok" and power:
                removed = (
                    np.asarray(base[name]["baseline_ppm"]) - np.asarray(row["baseline_ppm"])
                ) / 1e6
                row["retained_percent"] = float(100 * (1 - removed @ deficit / power))
            if row["match"] == "exact" and reference:
                row["bias_ppm"] = row["depth_ppm"] - reference
        if base[name]["status"] == "ok":
            base[name]["match"] = match(target, base[name])
            veto |= base[name]["alert"] and base[name]["match"] != "none"
    for models in by_arm.values():
        for item in models.values():
            item.pop("baseline_ppm", None)
            item.pop("sigma_ppm", None)
            item.pop("in_box", None)
    supported = (
        target["support"]["eligible"] and target["control"]["score"] is not None and power > 0
    )
    complete = all(
        by_arm[arm][name]["status"] == "ok"
        for arm in by_arm
        for name in ("input", "joint", "sequential")
    )
    status = "eligible"
    if not supported or not complete:
        status = "unsupported"
    elif veto:
        status = "pre-existing"
    return dict(
        target=target["target"],
        group=target["group"],
        stage=target["stage"],
        status=status,
        peak_ppm=reference,
        arms=by_arm,
        family={arm: sensitivity(rows) for arm, rows in by_arm.items()},
    )


def summarize(items: list[Document], threshold: float) -> Document:
    eligible = [r for r in items if r["status"] == "eligible"]
    stats = {}
    maxima = [r["family"][arm]["maximum"] for r in eligible for arm in NULLS]
    for name in METHODS:
        common = [r for r in eligible if all(v[name]["status"] == "ok" for v in r["arms"].values())]
        pairs = [r["arms"]["injected"][name] for r in common]
        hits = [v for v in pairs if v["match"] == "exact" and v["alert"]]
        controls = [r["arms"][k][name] for r in common for k in NULLS]
        times = [v["seconds"] for v in pairs + controls]
        stats[name] = dict(
            eligible=len(common),
            controls=len(controls),
            alerts=sum(c["alert"] for c in controls),
            recovered=len(hits),
            median_bias_ppm=median(r["bias_ppm"] for r in hits) if hits else None,
            median_retained_percent=median(v["retained_percent"] for v in pairs) if pairs else None,
            median_seconds=median(times) if times else None,
            above_family_max=sum(v["score"] > max(maxima) and v["match"] == "exact" for v in pairs)
            if maxima and common
            else None,
        )
    return dict(
        methods=stats,
        eligible=len(eligible),
        controls=len(maxima),
        family_alerts=sum(m >= threshold for m in maxima),
        family_max=max(maxima, default=None),
    )


def audit(directory: Path, gap: float, bounds: tuple[float, float]) -> Document:
    if not 0 < gap <= 240000 or not 0.001 <= bounds[0] < bounds[1] <= 10000:
        raise CaseError("Check gap hours and rotation limits.")
    public = directory / "curves"
    manifest = manifest_at(public)
    truth = decode(read_input(directory / "truth.json"))
    if fingerprint(truth) != manifest["commitment"]:
        raise CaseError("The answer key and trial inputs differ.")
    grid = manifest["search"]
    items = []
    for target in truth["targets"]:
        keys = target["arms"]
        if any(k not in manifest["curves"] for k in keys.values()):
            raise CaseError("Missing trial arm.")
        inputs = {k: curve_at(public, manifest, keys[k]) for k in (*NULLS, "injected")}
        try:
            items.append(_trial(inputs, target, grid, gap, bounds))
        except CaseError as exc:
            items.append(
                dict(
                    target=target["target"],
                    group=target["group"],
                    stage=target["stage"],
                    status="unsupported",
                    reason=str(exc),
                    arms={},
                    family={},
                )
            )
    return dict(
        version="variability-audit/1",
        study=fingerprint(manifest),
        grid=grid,
        gap_hours=gap,
        rotation_days=bounds,
        astropy=version("astropy"),
        numpy=version("numpy"),
        targets=items,
        summary=summarize(items, grid["threshold"]),
    )
