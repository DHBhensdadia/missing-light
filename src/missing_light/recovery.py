"""Phase-conditioned completeness for a single observed field."""

from dataclasses import asdict
from pathlib import Path
from random import Random

import numpy as np

from .evidence import CaseError, Document, decode, digest, fields, integer, read_input, text
from .pixel_inputs import Array, bounded, load
from .recovery_counts import MIN_DRAWS, flow, summarize, survey
from .recovery_pixels import Field, implant, prepare, response
from .reference import rows, star
from .trial_design import settings
from .trial_models import Orbit, control_test
from .trial_score import match


def verdict(d: Document, host: str, grid: Document, queue: list[float]) -> tuple[str, str]:
    raw = d["peaks"]["raw"]
    peak = d["peaks"]["clean"]
    if peak["score"] < grid["threshold"] or peak["match"] != "exact":
        if raw["score"] >= grid["threshold"] and raw["match"] == "exact":
            return "cleaning", "The raw search recovered this clock. The corrected search lost it."
        if peak["score"] < grid["threshold"]:
            return "search", "The best corrected peak fell below threshold."
        if peak["match"] in ("double", "half"):
            return "search", "Only a period alias won."
        return "search", "Another clock won the corrected search."
    vet = peak["vet"]
    if vet["host"] is None:
        return "host", str(vet["reason"])
    if vet["host"] != host:
        return "host", "Difference image favoured a different star."
    if vet["cause"] != "compatible":
        return "classification", str(vet["reason"])
    ahead = sum(score > peak["score"] for score in queue)
    tied = queue.count(peak["score"])
    d["rank"] = [ahead + 1, ahead + tied + 1]
    if ahead + tied >= grid["capacity"]:
        if ahead < grid["capacity"]:
            return "ranking", "A tie straddled the review limit."
        return "ranking", "Other candidates filled the review queue."
    return "recovered", "Clock and host passed the small-disk screen and reached review."


def trace(
    field: Field,
    profile: Array,
    host: str,
    orbit: Orbit,
    exposure: float,
    grid: Document,
    control: Document,
    queue: list[float],
) -> Document:
    d: Document = dict(orbit=asdict(orbit))
    if orbit.scaled_axis <= 1 + orbit.radius or orbit.impact > orbit.scaled_axis:
        raise CaseError("Require a detached orbit with possible inclination.")
    if orbit.impact >= 1 + orbit.radius:
        return dict(d, stop="geometry", reason="The projected disks never overlap.")
    loss, support = implant(field.time, orbit, exposure)
    d["support"] = support
    if len(support["cycles"]) < 2:
        return dict(d, stop="coverage", reason="Fewer than two cycles have two affected samples.")
    threshold = grid["threshold"]
    y = field.flux[:, field.aperture].sum(axis=1)
    baseline = field.residual(y)
    test = control_test(field.time.tolist(), baseline.tolist(), orbit, threshold)
    test["matches"] = {
        arm: match(d, peak) for arm, peak in control.items() if peak["score"] >= threshold
    }
    d["control"] = test
    if (
        test["score"] is None
        or test["veto"]
        or any(result != "none" for result in test["matches"].values())
    ):
        return dict(
            d, stop="control", reason="The original clock is already present or untestable."
        )
    removed = loss[:, None] * profile
    delta = removed[:, field.aperture].sum(axis=1)
    d["peak_rate"] = float(delta.max())
    d["aperture_ppm"] = float(delta.max() / np.median(y) * 1e6)
    power = float(delta @ delta)
    d["retained_power"] = (
        min(1.0, float(np.linalg.norm(field.residual(delta)) ** 2) / power) if power > 0 else None
    )
    peaks = field.measure(field.flux - removed, grid)
    for peak in peaks.values():
        peak["match"] = match(d, peak)
    d["peaks"] = peaks
    d["stop"], d["reason"] = verdict(d, host, grid, queue)
    return d


def design(spec: Document, field: Field) -> list[Document]:
    """Bound storage and computation before executing the first draw."""
    slices = []
    seen: set[tuple[str, float]] = set()
    total = 0
    descriptors: dict[str, tuple[float, float | None]] = {}
    for item in rows(spec["slices"], "slices"):
        row = fields(item, {"star", "density", "activity_ppm", "impact", "cells"})
        name = star(row["star"])
        b = bounded(row["impact"], "impact", 0, 2)
        density = bounded(row["density"], "density", 0.05, 50)
        activity = (
            None
            if row["activity_ppm"] is None
            else bounded(row["activity_ppm"], "activity", 0, 1e6)
        )
        if descriptors.setdefault(name, (density, activity)) != (density, activity):
            raise CaseError("Keep the same stellar descriptors across slices.")
        if (name, b) in seen:
            raise CaseError("Repeated star and impact slice.")
        seen.add((name, b))
        target = next((x for x in field.stars if x["id"] == name), None)
        if target is None or not target["on_stamp"]:
            raise CaseError("Select an on-stamp star in the supplied scene.")
        cells: dict[tuple[float, float], int] = {}
        for entry in rows(row["cells"], "cells"):
            if not isinstance(entry, list) or len(entry) != 3:
                raise CaseError("Each cell requires period, radius ratio and phase count.")
            p = bounded(entry[0], "period", 0.1, 100)
            r = bounded(entry[1], "radius", 0.001, 0.8)
            n = integer(entry[2], "phase draws", 1, 256)
            if (p, r) in cells:
                raise CaseError("Repeated phase cell.")
            cells[p, r] = n
            total += n
        if not cells or max(len({k[i] for k in cells}) for i in (0, 1)) > 16:
            raise CaseError("Supply cells with at most 16 coordinates per axis.")
        slices.append(
            dict(
                star=name,
                impact=b,
                density=density,
                mag=target["mag"],
                activity_ppm=activity,
                cells=cells,
            )
        )
    grid = spec["search"]
    bins = grid["periods"][-1] * 240 / grid["hours"]
    if (
        not 1 <= len(slices) <= 32
        or total > 4096
        or total * field.flux.size > 160_000_000
        or (total * len(grid["periods"]) * (bins + len(field.time)) > 300_000_000)
    ):
        raise CaseError("Use 1 to 32 slices and reduce the phase grid or search workload.")
    return slices


def analyze(path: Path) -> Document:
    raw = read_input(path)
    plan = fields(
        decode(raw),
        {"study", "seed", "exposure_s", "inject_sigma", "slices", "search", "queue", "survey"},
    )
    grid = settings(plan["search"])
    seed = integer(plan["seed"], "seed")
    queue = [
        bounded(x, "review score", grid["threshold"], 1e9)
        for x in rows(plan["queue"], "other vetted scores")
    ]
    if len(queue) > 10000:
        raise CaseError("Limit competing scores to 10000.")
    width = bounded(plan["inject_sigma"], "injection width", 0.1, 4)
    s = load(path.parent / text(plan["study"], "pixel study", 1024))
    field = prepare(s)
    step = s.info["identity"]["TIMEDEL"]
    exposure = bounded(plan["exposure_s"], "exposure", 0.01, min(3600, step * 86400 + 1e-5)) / 86400
    budget = survey(plan["survey"], s.info["identity"]["SECTOR"])
    slices = design(plan, field)
    control = field.measure(field.flux, grid)
    phases = Random(seed)
    pairing = [phases.random() for _ in range(256)]
    history: list[Document] = []
    for i, layer in enumerate(slices):
        name = layer["star"]
        target = next(x for x in field.stars if x["id"] == name)
        profile = response(s, target, field.support, width)
        if not np.any(profile[:, field.aperture] > 0):
            raise CaseError("No modelled light in the pipeline aperture.")
        output = []
        for j, ((p, k), n) in enumerate(sorted(layer["cells"].items())):
            draws = []
            for index, phase in enumerate(pairing[:n]):
                orbit = Orbit(p, phase * p, k, layer["impact"], layer["density"], 1)
                draw = trace(field, profile, name, orbit, exposure, grid, control, queue)
                draw.update(id=f"{i + 1}.{j + 1}.{index + 1}", phase=phase)
                draws.append(draw)
            output.append(dict(period=p, radius=k, **summarize(draws)))
            history.extend(draws)
        layer["cells"] = output
    return dict(
        version="recovery/1",
        plan=digest(raw),
        stamp=s.info,
        seed=seed,
        start_jd_offset=next(a["time"] for a, g in zip(s.frames, s.good, strict=True) if g),
        frames=len(field.time),
        excluded=len(s.frames) - len(field.time),
        pixels=int(field.support.sum()),
        basis=field.basis.shape[1],
        stars=field.stars,
        scene_source=text(s.spec["scene"].get("source"), "scene source"),
        scene_date=text(s.spec["scene"].get("captured"), "scene date"),
        inject_sigma=width,
        model_sigma=s.spec["scene"]["sigma"],
        exposure_s=plan["exposure_s"],
        grid=grid,
        queue=queue,
        original=control,
        slices=slices,
        flow=flow(history),
        draws=len(history),
        minimum=MIN_DRAWS,
        survey=budget,
    )
