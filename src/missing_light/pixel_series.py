"""Measure on the intersection of apertures, with protected event times."""

import math

import numpy as np

from .evidence import Document
from .pixel_inputs import Array, Mask, Stamp, finite, image


def _summary(y: Array, valid: Mask) -> tuple[Array, Array]:
    flat = y[valid].reshape(int(valid.sum()), y.shape[1] * y.shape[2])
    center = np.full(flat.shape[1], np.nan)
    scale = center.copy()
    for j in range(flat.shape[1]):
        col = flat[:, j]
        col = col[np.isfinite(col)]
        if len(col) >= 3:
            center[j] = np.median(col)
            scale[j] = 1.4826 * np.median(np.abs(col - center[j]))
    return center.reshape(y.shape[1:]), scale.reshape(y.shape[1:])


def _tracks(s: Stamp, reference: Array, noise: Array) -> list[Document]:
    # One compact positive maximum per frame. Retain separate extraction
    # and sky footprints, with no second subtraction of the pipeline sky.
    yy, xx = np.indices(reference.shape, dtype=float)
    points: list[Document] = []
    runs: list[list[Document]] = []
    for i in np.flatnonzero(s.good):
        excess = s.flux[i] - reference
        sigma = np.maximum(noise, s.error[i])
        z = np.divide(
            excess,
            sigma,
            out=np.full_like(excess, -np.inf),
            where=np.isfinite(excess) & (sigma > 0) & (s.error[i] > 0),
        )
        y, x = np.unravel_index(np.argmax(z), z.shape)
        if z[y, x] < 7:
            continue
        patch = (abs(xx - x) <= 1) & (abs(yy - y) <= 1) & (z >= 3)
        if patch.sum() < 2:
            continue
        w = np.where(patch, excess, 0.0)
        total = w.sum()
        pos = [float((w * a).sum() / total) for a in (xx, yy)]
        if points and (
            s.time[i] - points[-1]["hours"] > 2.2 * s.info["identity"]["TIMEDEL"] * 24
            or math.dist(pos, points[-1]["xy"]) > 1.6
        ):
            runs.append(points)
            points = []
        points.append(
            dict(
                index=int(i),
                hours=float(s.time[i]),
                xy=pos,
                peak=float(z[y, x]),
                sky=float(w[s.sky].sum()) if s.sky.any() else None,
                source=[float(w[m].sum()) for m in s.masks],
            )
        )
    runs.append(points)
    found = []
    for run in runs:
        if len(run) < 5:
            continue
        xy = np.array([pt["xy"] for pt in run])
        t = np.array([pt["hours"] for pt in run])
        line = np.column_stack([np.ones(len(t)), t - t.mean()])
        coeff = np.linalg.lstsq(line, xy, rcond=None)[0]
        rms = float(np.sqrt(np.mean(np.sum((line @ coeff - xy) ** 2, axis=1))))
        length = float(np.linalg.norm(coeff[1]) * np.ptp(t))
        if rms > 0.45 or length < 2:
            continue
        for pt in run:
            s.frames[pt["index"]].update(
                track=pt["xy"], track_sky=pt["sky"], track_source=pt["source"]
            )
        found.append(
            dict(
                points=run,
                speed=coeff[1].tolist(),
                length=length,
                rms=rms,
                in_sky=any(pt["sky"] for pt in run) if s.sky.any() else None,
                in_masks=[any(pt["source"][j] > 0 for pt in run) for j in range(len(s.masks))],
            )
        )
    return found


def _fit(x: Array, y: Array) -> Array:
    weights = np.ones(len(y))
    for _ in range(4):
        root = np.sqrt(weights)
        coef = np.linalg.lstsq(root[:, None] * x, root * y, rcond=None)[0]
        r = y - x @ coef
        limit = max(1e-9, 2.5 * 1.4826 * float(np.median(abs(r - np.median(r)))))
        weights = limit / np.maximum(abs(r), limit)
    return coef


def _choose(s: Stamp, values: Array, base: Mask, inside: Mask) -> tuple[Array, Document]:
    # Only external predictors may remove motion. The measured centroid
    # remains an independent diagnostic even when a blended source fades.
    x = np.column_stack([np.ones(len(values)), s.time / s.info["hours"]])
    audit: Document = dict(applied=False, reason="missing pointing", predictors=[])
    if base.sum() < 20 or not np.isfinite(s.shifts[s.good]).all():
        return x, audit
    extra = []
    for name, v in zip(("dx", "dy", "sky"), (*s.shifts.T, s.background), strict=True):
        if not np.isfinite(v[s.good]).all() or np.std(v[base]) < 1e-9:
            continue
        u = (v - np.mean(v[base])) / np.std(v[base])
        if u[inside].min() < u[base].min() - 0.5 or u[inside].max() > u[base].max() + 0.5:
            if name == "sky":
                audit["omitted"] = "sky outside control range"
                continue
            audit["reason"] = "event outside control range"
            return x, audit
        extra.append(u)
        audit["predictors"].append(name)
    if not extra or audit["predictors"] == ["sky"]:
        audit["reason"] = "no pointing variation"
        return x, audit
    full = np.column_stack([x, *extra])
    if np.linalg.cond(full[base]) > 1e5:
        audit["reason"] = "degenerate controls"
        return x, audit
    scores = []
    for design in (x, full):
        errors: list[float] = []
        for held in np.array_split(np.flatnonzero(base), 5):
            train = base.copy()
            train[held] = False
            if np.linalg.cond(design[train]) > 1e5:
                audit["reason"] = "unsupported fold"
                return x, audit
            coef = _fit(design[train], values[train])
            errors.extend(abs(values[held] - design[held] @ coef))
        scores.append(float(np.median(errors)))
    adopt = scores[0] > 1e-8 and scores[1] < 0.9 * scores[0]
    audit.update(
        applied=adopt,
        reason="held-out improvement" if adopt else "no clear gain",
        linear_mae=scores[0],
        motion_mae=scores[1],
    )
    return full if adopt else x, audit


def _covariance(s: Stamp, weights: Array, residual: Array, active: Mask, inside: Mask) -> Array:
    # Cluster influence contributions in runs of three. Retain a joint
    # pixel-noise floor in directions that the empirical estimate undershoots.
    blocks = []
    block = np.zeros(len(s.masks))
    previous = -2
    count = 0
    for i in np.flatnonzero(active):
        if (
            i != previous + 1
            or count == 3
            or inside[i] != inside[previous]
            or s.time[i] - s.time[previous] > 1.5 * s.info["identity"]["TIMEDEL"] * 24
        ):
            blocks.append(block)
            block = np.zeros(len(s.masks))
            count = 0
        block += weights[i] * residual[i]
        previous = int(i)
        count += 1
    blocks.append(block)
    matrix = np.array(blocks)
    empirical = matrix.T @ matrix
    formal = np.zeros_like(empirical)
    for j, a in enumerate(s.masks):
        for k, b in enumerate(s.masks):
            var = np.sum(s.error[active][:, a & b] ** 2, axis=1)
            formal[j, k] = np.sum(weights[active, j] * weights[active, k] * var)
    ev, v = np.linalg.eigh(empirical - formal)
    return formal + (v * np.maximum(ev, 0)) @ v.T


def measure(s: Stamp) -> tuple[Document, Array, Array, Mask]:
    phase = s.time / s.info["hours"]
    base = s.good & (abs(phase) >= 0.75)
    inside = s.good & (abs(phase) <= 0.5)
    ref, noise = _summary(s.flux, base)
    tracks = _tracks(s, ref, noise)
    flux = np.column_stack([s.flux[:, m].sum(axis=1) for m in s.masks])
    errors = np.column_stack([np.sqrt((s.error[:, m] ** 2).sum(axis=1)) for m in s.masks])
    yy, xx = np.indices(ref.shape, dtype=float)
    sap = []
    for i, f in enumerate(s.frames):
        f.update(
            flux=image(s.flux[i]),
            errors=image(s.error[i]),
            sky=finite(s.background[i]),
            region="event"
            if abs(phase[i]) <= 0.5
            else "control"
            if abs(phase[i]) >= 0.75
            else "guard",
            sums=[finite(x) if ok else None for x, ok in zip(flux[i], f["present"], strict=True)],
            sigma=[
                finite(x) if ok else None for x, ok in zip(errors[i], f["present"], strict=True)
            ],
        )
        if f["sap"] and f["present"][0] and s.good[i]:
            sap.append(abs(1 - flux[i, 0] / f["sap"]) * 1e6)
        m = s.masks[0]
        f["centroid"] = (
            [float(np.sum(s.flux[i, m] * a[m]) / flux[i, 0]) for a in (xx, yy)]
            if f["present"][0] and flux[i, 0] > 0
            else None
        )
    counts = np.sum(np.isfinite(s.flux[base]), axis=0)
    ref_error = 1.2533 * noise / np.sqrt(np.maximum(counts, 1))
    result: Document = dict(
        reference_error=image(ref_error),
        event=int(inside.sum()),
        controls=int(base.sum()),
        common=int(s.good.sum()),
        reference=image(ref),
        tracks=tracks,
        apertures=[],
        sap_samples=len(sap),
        sap_max_ppm=float(max(sap)) if sap else None,
        status="insufficient common exposures",
        covariance=None,
    )
    draws = np.empty((0, len(s.masks)))
    if (
        inside.sum() < 3
        or not (phase[inside].min() <= 0 <= phase[inside].max())
        or any((base & (phase * sign > 0)).sum() < 6 for sign in (-1, 1))
    ):
        return result, ref, draws, inside
    derivatives = np.zeros_like(flux)
    residual = np.zeros_like(flux)
    active = base | inside
    entries = []
    for j, m in enumerate(s.masks):
        y = flux[:, j]
        design, audit = _choose(s, y, base, inside)
        coeff = _fit(design[base], y[base])
        model = design @ coeff
        b = float(model[inside].mean())
        raw = np.column_stack([np.ones(len(y)), phase])
        raw_base = float(raw[inside].mean(axis=0) @ _fit(raw[base], y[base]))
        if min(b, raw_base) <= 0:
            result["status"] = "nonpositive baseline"
            return result, ref, draws, inside
        event = float(y[inside].mean())
        depth = 1 - event / b
        derivatives[inside, j] = -1 / (b * inside.sum())
        derivatives[base, j] = (event / b**2) * (
            design[inside].mean(axis=0) @ np.linalg.pinv(design[base])
        )
        residual[base, j] = y[base] - model[base]
        residual[inside, j] = y[inside] - model[inside] + depth * b
        corrected = y - model + b
        entries.append(
            dict(
                name=s.info["masks"][j],
                baseline=b,
                depth=depth,
                raw_depth=1 - event / raw_base,
                pixels=np.flatnonzero(m).tolist(),
                correction=audit,
                coefficients=coeff.tolist(),
                curve=[finite(v) if ok else None for v, ok in zip(corrected, s.good, strict=True)],
            )
        )
    cov = _covariance(s, derivatives, residual, active, inside)
    for j, item in enumerate(entries):
        item.update(
            error=math.sqrt(max(0, cov[j, j])),
            delta=item["depth"] - entries[0]["depth"],
            delta_error=math.sqrt(max(0, cov[0, 0] + cov[j, j] - 2 * cov[j, 0])),
        )
    centers = np.array([f["centroid"] or [np.nan, np.nan] for f in s.frames])
    if np.isfinite(centers[active]).all() and np.isfinite(s.shifts[active]).all():
        model_inputs = np.column_stack([np.ones(len(phase)), phase, s.shifts])
        if np.linalg.cond(model_inputs[base]) < 1e6:
            expected = np.column_stack(
                [model_inputs @ _fit(model_inputs[base], c[base]) for c in centers.T]
            )
            offsets = centers - expected
            for i, f in enumerate(s.frames):
                if s.good[i]:
                    f["centroid_residual"] = image(offsets[i])
            result["centroid_shift"] = image(np.mean(offsets[inside], axis=0))
    result.update(status="measured", apertures=entries, covariance=cov.tolist())
    return result, ref, cov, inside
