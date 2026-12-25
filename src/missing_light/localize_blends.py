"""Centroid alternatives and joint extraction with a response leakage check."""

import math

import numpy as np

from .evidence import Document
from .localize_images import Contrast, profile
from .pixel_inputs import Array, Mask, Stamp, image


def _positions(scene: Document) -> Array:
    return np.array([[a["x"], a["y"]] for a in scene["stars"]], dtype=float)


def _perturbations(scene: Document) -> list[tuple[float, float, float]]:
    cfg = scene["inputs"]
    m = cfg["alignment"]
    w = cfg["width_error"]
    return [(m, 0, 0), (-m, 0, 0), (0, m, 0), (0, -m, 0), (0, 0, w), (0, 0, -w)]


def centres(s: Stamp, c: Contrast, scene: Document) -> Document:
    mask = s.masks[0][c.valid]
    yy, xx = np.nonzero(c.valid)
    coords = np.column_stack([xx, yy])[mask]
    before = c.reference[mask]
    lost = c.loss[mask]
    after = before - lost
    if min(before.sum(), after.sum()) <= 0:
        return dict(status="unusable centroid", tests=[])
    origin = before @ coords / before.sum()
    observed = after @ coords / after.sum() - origin
    jac = (coords - origin - observed) / after.sum()
    cov = (jac * c.noise[mask, None]).T @ (jac * c.noise[mask, None])
    cov += np.eye(2) * 1e-16
    positions = _positions(scene) + c.shift
    sigma = scene["inputs"]["sigma"]
    tests = []
    for a, point in zip(scene["stars"], positions, strict=True):
        perturb = [
            (0.0, 0.0, 0.0),
            *_perturbations(scene),
            (a["error_px"], 0, 0),
            (0, a["error_px"], 0),
        ]
        shifts = []
        for dx, dy, dw in perturb:
            response = profile(c.valid.shape, (point + np.array([dx, dy]))[None, :], sigma + dw)[0][
                s.masks[0]
            ]
            if response.sum() < 1e-8:
                break
            light_center = response @ coords / response.sum()
            shifts.append((origin - light_center) * lost.sum() / after.sum())
        if len(shifts) != len(perturb):
            tests.append(dict(id=a["id"], expected=None))
            continue
        expected = shifts[0]
        diffs = np.array(shifts[1:]) - expected
        extra = diffs[:6].T @ diffs[:6] / 2 + diffs[6:].T @ diffs[6:]
        delta = observed - expected
        distance = math.sqrt(max(0, float(delta @ np.linalg.solve(cov + extra, delta))))
        tests.append(
            dict(
                id=a["id"],
                expected=image(expected),
                distance=distance,
                within=distance <= math.sqrt(5.991),
                model_covariance=extra.tolist(),
            )
        )
    overlaps = sum(bool(t.get("within")) for t in tests)
    return dict(
        status="indistinguishable" if overlaps > 1 else "conditional comparison",
        origin=image(origin),
        observed=image(observed),
        error=image(np.sqrt(np.diag(cov))),
        covariance=cov.tolist(),
        tests=tests,
    )


def extract(s: Stamp, c: Contrast, scene: Document, inside: Mask) -> Document:
    """Fit per-cadence fluxes with simultaneous sky and no positive clipping."""
    stars = scene["stars"]
    xy = _positions(scene)
    width = scene["inputs"]["sigma"]
    count = len(xy)
    common = s.good & ((abs(s.time) >= 0.75 * s.info["hours"]) | inside)
    indices = np.flatnonzero(common)
    result: Document = dict(status="unsupported", sources=[], ids=[a["id"] for a in stars])
    if len(indices) * count * count * c.valid.sum() > 80_000_000:
        result["status"] = "reduce scene for joint extraction"
        return result
    if not np.isfinite(s.shifts[indices]).all() or count + 3 >= c.valid.sum():
        return result
    yy, xx = np.nonzero(c.valid)
    plane = np.column_stack([np.ones(len(xx)), xx - xx.mean(), yy - yy.mean()])
    curves = []
    errors = []
    residuals = []
    maximum = 1.0
    for i in indices:
        templates = profile(c.valid.shape, xy + s.shifts[i], width)[:, c.valid].T
        noise = s.error[i][c.valid]
        design = np.column_stack([templates, plane]) / noise[:, None]
        norm = np.linalg.norm(design, axis=0)
        if np.any(templates.sum(axis=0) < 0.02) or np.any(norm == 0):
            result.update(status="source beyond usable field")
            return result
        normalized = design / norm
        cond = float(np.linalg.cond(normalized))
        if not math.isfinite(cond) or cond > 25:
            result.update(
                status="unresolved blend", condition=cond if math.isfinite(cond) else None
            )
            return result
        maximum = max(maximum, cond)
        operator = np.linalg.pinv(normalized) / norm[:, None]
        data = s.flux[i][c.valid] / noise
        coeff = operator @ data
        reduced = float(np.sum((data - design @ coeff) ** 2) / (len(data) - len(coeff)))
        curves.append(coeff[:count])
        errors.append(np.sqrt(np.sum(operator[:count] ** 2, axis=1) * max(1.0, reduced)))
        residuals.append(reduced)
    # Measure cross-talk at representative registration under calibration changes.
    template = profile(c.valid.shape, xy + c.shift, width)[:, c.valid].T
    e = np.median(s.error[indices][:, c.valid], axis=0)
    op = np.linalg.pinv(np.column_stack([template, plane]) / e[:, None])[:count] / e
    matrices = []
    for dx, dy, dw in _perturbations(scene):
        changed = profile(c.valid.shape, xy + c.shift + [dx, dy], width + dw)[:, c.valid].T
        matrices.append(op @ changed)
    response = np.max(abs(np.array(matrices) - np.eye(count)), axis=0)
    inside_idx = inside[indices]
    flux = np.array(curves)
    err = np.array(errors)
    reduced_median = float(np.median(residuals))
    reliable = reduced_median <= 9
    for j, a in enumerate(stars):
        base = flux[~inside_idx, j]
        high = float(np.median(base))
        low = float(np.mean(flux[inside_idx, j]))
        leakage = response[j].copy()
        leakage[j] = 0
        result["sources"].append(
            dict(
                id=a["id"],
                flux=image(flux[:, j]),
                error=image(err[:, j]),
                baseline=high,
                event=low,
                depth=1 - low / high if high > 0 and reliable else None,
                leakage=image(leakage),
                max_cross_talk=float(max(leakage)),
            )
        )
    result.update(
        status="joint fit" if reliable else "poor field fit",
        condition=maximum,
        indices=indices.tolist(),
        hours=image(s.time[indices]),
        response_error=response.tolist(),
        median_chi2=reduced_median,
    )
    return result
