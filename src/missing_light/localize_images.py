"""Predict the control field at event pointings and localize its signed residual."""

import math
from dataclasses import dataclass

import numpy as np

from .evidence import Document
from .pixel_inputs import Array, Mask, Stamp, image
from .pixel_scene import _profile


@dataclass
class Contrast:
    reference: Array
    loss: Array
    noise: Array
    valid: Mask
    shift: Array
    waves: list[tuple[Array, Array, Array]]
    audit: Document


def _plane(s: Stamp, base: Mask, inside: Mask, period: float | None) -> tuple[Array, Document]:
    t = s.time
    columns = [np.ones(len(t)), t / s.info["hours"]]
    names = ["level", "time"]
    audit: Document = dict(
        terms=names, frequency="not requested", motion="unavailable", extrapolation=False
    )
    if np.isfinite(s.shifts[base | inside]).all():
        audit["motion"] = "constant"
        x, y = s.shifts.T
        for name, v in (("x", x), ("y", y), ("xx", x * x), ("xy", x * y), ("yy", y * y)):
            if np.std(v[base]) < 1e-10:
                if len(name) == 1 and np.max(abs(v[inside] - v[base].mean())) > 1e-6:
                    audit["extrapolation"] = True
                continue
            a = (v - v[base].mean()) / v[base].std()
            if len(name) == 1 and (
                min(a[inside]) < min(a[base]) - 0.5 or max(a[inside]) > max(a[base]) + 0.5
            ):
                audit["extrapolation"] = True
            if (
                base.sum() >= 3 * (len(columns) + 1)
                and np.linalg.cond(np.column_stack([*columns, a])[base]) < 200
            ):
                columns.append(a)
                names.append(name)
                if audit["motion"] != "confounded":
                    audit["motion"] = "matched"
            elif len(name) == 1:
                audit["motion"] = "confounded"
                audit["extrapolation"] = True
    if period is not None:
        audit["frequency"] = "insufficient cycles or sampling"
        if period >= 4 * s.info["identity"]["TIMEDEL"] * 24 and np.ptp(t[base]) >= 2 * period:
            angle = 2 * np.pi * t / period
            terms = [g(k * angle) for k in (1, 2) for g in (np.cos, np.sin)]
            trial = np.column_stack([*columns, *terms])
            if base.sum() >= 3 * trial.shape[1] and np.linalg.cond(trial[base]) < 100:
                columns.extend(terms)
                names.extend(["cos", "sin", "cos2", "sin2"])
                audit["frequency"] = "fitted"
            else:
                audit["frequency"] = "confounded"
    return np.column_stack(columns), audit


def contrast(s: Stamp, inside: Mask, period: float | None) -> Contrast | None:
    base = s.good & (abs(s.time) >= 0.75 * s.info["hours"])
    active = base | inside
    ok = np.isfinite(s.flux[active]) & np.isfinite(s.error[active]) & (s.error[active] > 0)
    valid = ok.all(axis=0)
    if valid.sum() < 12 or not valid[s.masks[0]].all():
        return None
    design, audit = _plane(s, base, inside, period)
    x = design[base]
    pinv = np.linalg.pinv(x)
    data = s.flux[base][:, valid]
    fit = pinv @ data
    residual = data - x @ fit
    variance = (residual**2).sum(axis=0) / (len(data) - len(fit))
    var = np.maximum(variance, np.median(s.error[base][:, valid] ** 2, axis=0))
    # The predicted mean uses the event distribution of pointing and time,
    # including any variability learned only from the control windows.
    predicted = design[inside] @ fit
    diff = predicted - s.flux[inside][:, valid]
    n = len(diff)
    weights = design[inside].mean(axis=0) @ pinv
    ctrl = var * (weights @ weights)
    event = (
        np.maximum(diff.var(axis=0, ddof=1), np.mean(s.error[inside][:, valid] ** 2, axis=0)) / n
    )
    # A lag-one inflation is bounded to keep highly correlated controls visible.
    adjacent = np.diff(s.time[base]) < 1.5 * s.info["identity"]["TIMEDEL"] * 24
    cross = np.sum((residual[:-1] * residual[1:])[adjacent], axis=0)
    rho = np.clip(cross / np.maximum(1e-20, np.sum(residual**2, axis=0)), 0, 0.95)
    inflate = (1 + rho) / (1 - rho)
    waves = []
    if audit["frequency"] == "fitted":
        for index in (len(fit) - 4, len(fit) - 2):
            errors = np.sqrt(np.sum(pinv[index : index + 2] ** 2, axis=1)[:, None] * var * inflate)
            waves.append((fit[index], fit[index + 1], errors))
    shifts = s.shifts[inside]
    offset = np.mean(shifts, axis=0) if np.isfinite(shifts).all() else np.zeros(2)
    audit.update(
        event=int(n),
        controls=len(data),
        shift=image(offset),
        pixels=int(valid.sum()),
        maximum_inflation=float(inflate.max()),
        condition=float(np.linalg.cond(x)),
    )
    return Contrast(
        predicted.mean(axis=0),
        diff.mean(axis=0),
        np.sqrt((ctrl + event) * inflate),
        valid,
        offset,
        waves,
        audit,
    )


def profile(shape: tuple[int, ...], xy: Array, sigma: float) -> Array:
    width = np.full(len(xy), sigma, dtype=float)
    px = _profile(xy[:, 0], width, shape[1])
    py = _profile(xy[:, 1], width, shape[0])
    return py[:, :, None] * px[:, None, :]


def raster(c: Contrast, data: Array) -> list[float | None]:
    full = np.full(c.valid.shape, np.nan)
    full[c.valid] = data
    return image(full)


def locate(c: Contrast, scene: Document, index: int = 0) -> Document:
    """Profile the unknown amplitude and a sky plane at each trial position."""
    cfg = scene["inputs"]
    ny, nx = c.valid.shape
    yy, xx = np.nonzero(c.valid)
    starxy = np.array([[a["x"], a["y"]] for a in scene["stars"]])
    if index:
        cosine, sine, err = c.waves[index - 1]
        values = np.stack([cosine, sine])
        errors = err
        display = np.hypot(cosine, sine)
        shift = np.zeros(2)
    else:
        values = c.loss[None, :]
        errors = c.noise[None, :]
        display = c.loss
        shift = c.shift
    width = cfg["sigma"]
    plane = np.column_stack([np.ones(len(xx)), xx - xx.mean(), yy - yy.mean()])
    inverses = [np.linalg.pinv(plane / e[:, None]) for e in errors]
    flat = []
    for k, e in enumerate(errors):
        q = values[k] / e
        flat.append(q - (plane / e[:, None]) @ (inverses[k] @ q))
    null = float(np.sum(np.square(flat)))

    def evaluate(pos: Array, sigma: float) -> tuple[Array, Array]:
        templates = profile(c.valid.shape, pos + shift, sigma)[:, c.valid]
        scores = np.zeros(len(pos))
        amps = []
        for j, noise in enumerate(errors):
            p = templates / noise
            clean = p - (p @ inverses[j].T) @ (plane / noise[:, None]).T
            norm = (clean**2).sum(axis=1)
            dot = clean @ flat[j]
            if not index:
                dot = np.maximum(dot, 0)
            amp = np.divide(dot, norm, out=np.zeros_like(dot), where=norm > 1e-12)
            scores += dot * amp
            amps.append(amp)
        return scores, np.column_stack(amps)

    # Search beyond the stamp as well. A partly observed wing is never precise.
    def search(sigma: float) -> tuple[Array, float, Array]:
        best = np.zeros(2)
        for step, radius in ((0.5, 0), (0.1, 0.5), (0.02, 0.1), (0.004, 0.02)):
            x, y = (
                (np.arange(-1, nx + 0.1, step), np.arange(-1, ny + 0.1, step))
                if not radius
                else (np.arange(-5, 6) * step + best[0], np.arange(-5, 6) * step + best[1])
            )
            grid = np.array(np.meshgrid(x, y)).reshape(2, -1).T
            score, amps = evaluate(grid, sigma)
            k = int(np.argmax(score))
            best = grid[k]
        return best, float(score[k]), amps[k]

    best, gain, amp = search(width)
    model = profile(c.valid.shape, best[None, :] + shift, width)[0][c.valid]
    diff = values - amp[:, None] * model
    sky = np.array([inv @ (diff[j] / errors[j]) for j, inv in enumerate(inverses)])
    residual = diff - sky @ plane.T
    scale = max(1.0, (null - gain) / max(1, values.size - 4 * len(values) - 2))
    # Curvature after profiling the sky and amplitudes. Add a calibration
    # envelope from width stress, registration and finite grid resolution.
    h = 0.01
    probes = np.array([[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [-1, 1], [1, -1], [-1, -1]])
    s = evaluate(best + h * probes, width)[0]
    xy = (s[4] - s[5] - s[6] + s[7]) / 4
    curvature = -np.array([[s[0] + s[1] - 2 * gain, xy], [xy, s[2] + s[3] - 2 * gain]]) / (
        2 * h * h
    )
    eigen = np.linalg.eigvalsh(curvature)
    noise_radius = math.sqrt(5.991 * scale / eigen[0]) if eigen[0] > 1e-10 else None
    stress = [search(max(0.1, width + sign * cfg["width_error"]))[0] for sign in (-1, 1)]
    spread = max(float(np.linalg.norm(a - best)) for a in stress)
    radius = (
        None if noise_radius is None else noise_radius + 2.45 * cfg["alignment"] + spread + 0.005
    )
    snr = math.sqrt(gain / scale)
    edge = bool(min(*best, nx - 1 - best[0], ny - 1 - best[1]) < width)
    reason = (
        "weak"
        if snr < 6
        else "truncated"
        if edge
        else "unstable"
        if radius is None or radius > 1
        else "pointing uncertain"
        if c.audit["extrapolation"] or c.audit["motion"] == "unavailable"
        else "profile mismatch"
        if scale > 9
        else "localized"
    )
    scores, amplitudes = evaluate(starxy, width)
    candidates = []
    for row, pos, score, a in zip(scene["stars"], starxy, scores, amplitudes, strict=True):
        distance = float(np.linalg.norm(pos - best))
        candidates.append(
            dict(
                id=row["id"],
                offset=distance,
                delta_chi2=max(0.0, float((gain - score) / scale)),
                amplitudes=image(a),
                overlaps=bool(
                    reason == "localized"
                    and radius is not None
                    and distance <= radius + 2.45 * row["error_px"]
                ),
            )
        )
    near = [r["id"] for r in candidates if r["overlaps"]]
    return dict(
        status=reason,
        position=image(best) if gain > 0 else None,
        edge=edge,
        radius=radius,
        statistical_radius=noise_radius,
        width_positions=[image(a) for a in stress],
        amplitudes=image(amp),
        strength=snr,
        variance_factor=scale,
        background=sky.tolist(),
        photocentres=candidates,
        near=near,
        image=raster(c, display),
        error=raster(c, np.linalg.norm(errors, axis=0)),
        residual=raster(c, np.linalg.norm(residual, axis=0) if index else residual[0]),
        coefficients=[raster(c, a) for a in values],
        harmonic=index,
    )
