"""Fit a local profile and, for difficult dips, an independent projected-disk grid."""

from dataclasses import dataclass

import numpy as np

from .event_sequence import Curve
from .evidence import Document
from .physical_disk import moments
from .pixel_inputs import Array


def trapezoid(x: Array, length: Array, ingress: Array) -> Array:
    """Exact boxcar integral of a unit trapezoid with contacts at -0.5 and 0.5."""

    def area(z: Array) -> Array:
        s = np.clip(z + 0.5, 0.0, 1.0)
        return np.asarray(
            (
                np.maximum(s, 0) ** 2
                - np.maximum(s - ingress, 0) ** 2
                - np.maximum(s - 1 + ingress, 0) ** 2
            )
            / (2 * ingress),
            dtype=float,
        )

    return np.asarray((area(x + length / 2) - area(x - length / 2)) / length, dtype=float)


@dataclass
class Cut:
    t: Array
    exp: Array
    y: Array
    slope: Array

    def flatten(self, x: Array) -> Array:
        return np.asarray(
            x
            - x.mean(axis=-1, keepdims=True)
            - (x * self.slope).sum(axis=-1, keepdims=True) * self.slope
        )


def cut(c: Curve, event: Document) -> Cut | None:
    h, w = event["hour"], event["hours"]
    selected = abs(c.t - h) <= 1.8 * w
    t = c.t[selected] - h
    if len(t) < 9 or len(t) > 1500 or (t < -0.55 * w).sum() < 2 or (t > 0.55 * w).sum() < 2:
        return None
    s = t - t.mean()
    return Cut(t, c.exp[selected], 1 - c.flux[selected], s / np.linalg.norm(s))


def measure(c: Curve, event: Document) -> Document | None:
    window = cut(c, event)
    if window is None:
        return None
    w = event["hours"]
    shifts, widths, edges = np.meshgrid(
        np.linspace(-0.45, 0.45, 13) * w,
        np.geomspace(0.55, 1.85, 12) * w,
        [0.1, 0.26, 0.44],
        indexing="ij",
    )
    center = shifts.reshape(-1, 1)
    dur = widths.reshape(-1, 1)
    profiles = trapezoid((window.t - center) / dur, window.exp / dur, edges.reshape(-1, 1))
    basis = window.flatten(profiles)
    target = window.flatten(window.y)
    norm = np.sqrt((basis * basis).sum(1))
    score = np.where(
        norm > 0.25, (basis * target).sum(1) / np.maximum(norm, 0.25) / c.sigma, -np.inf
    )
    i = int(np.argmax(score))
    if score[i] <= 0:
        return None
    depth = float(score[i] * c.sigma / norm[i])
    d = float(dur[i, 0])
    delta = float(center[i, 0])
    t = window.t - delta
    n = int((abs(t) < 0.5 * d).sum())
    close = t[abs(t) < 0.8 * d]
    gap = float(np.diff(np.r_[-0.8 * d, close, 0.8 * d]).max() / d)
    ratio = float(np.median(window.exp)) / d
    scatter = float(np.sqrt(np.mean(((target - depth * basis[i]) / c.sigma) ** 2)))
    flags = []
    if n < 5 or gap > 0.35 or min((t < -0.65 * d).sum(), (t > 0.65 * d).sum()) < 3:
        flags.append("Incomplete window")
    if ratio > 0.16 or ratio < 0.002:
        flags.append("Exposure outside training support")
    if not 1.1 <= d <= 6.5 or not 0.0003 <= depth <= 0.018:
        flags.append("Shape outside training support")
    if score[i] < 6 or scatter > 1.8:
        flags.append("Weak or structured residuals")
    if abs(delta) >= 0.449 * w or d / w < 0.56 or d / w > 1.84:
        flags.append("Profile at grid boundary")
    return dict(
        hour=event["hour"] + delta,
        hours=d,
        depth=depth,
        snr=float(score[i]),
        ingress=float(edges.flat[i]),
        scatter=scatter,
        ratio=ratio,
        gap=gap,
        inside=n,
        flags=flags,
    )


def physical(c: Curve, event: Document) -> Document:
    """Constant sky speed, unit dilution and quadratic intensity u1=.4, u2=.2."""
    window = cut(c, event)
    if window is None:
        return dict(status="withheld", reason="Need two baseline wings and 9-1500 local samples.")
    w = event["hours"]
    h = event["hour"]
    shifts, widths = np.meshgrid(w * np.linspace(-0.4, 0.4, 9), w * np.geomspace(0.55, 1.85, 10))
    d = widths.reshape(-1, 1)
    z = (window.t - shifts.reshape(-1, 1)) / d
    length = window.exp / d
    left = z - length / 2
    right = z + length / 2
    y = window.flatten(window.y)
    null = float(np.sum((y / c.sigma) ** 2))
    trials = []
    u = np.linspace(-0.5, 0.5, 257)
    for k in np.geomspace(0.012, 0.235, 16):
        for impact in (0.05, 0.55, 0.85, 0.97, 1.0):
            sep = np.sqrt(impact**2 + 4 * u * u * ((1 + k) ** 2 - impact**2))
            loss = (
                moments(sep, np.full_like(u, k))
                @ np.array([0.4, 0.8, -0.2])
                / (1 - 0.4 / 3 - 0.2 / 6)
            )
            area = np.r_[0.0, np.cumsum((loss[1:] + loss[:-1]) / (2 * (len(u) - 1)))]
            model = (np.interp(right, u, area) - np.interp(left, u, area)) / length
            residual = (y - window.flatten(model)) / c.sigma
            chi = (residual * residual).sum(axis=1)
            j = int(chi.argmin())
            trials.append(
                dict(
                    chi2=float(chi[j]),
                    k=float(k),
                    impact=impact,
                    center=c.jd(h + float(shifts.flat[j])),
                    hours=float(d[j, 0]),
                    depth_ppm=float(loss[128] * 1e6),
                    grazing=bool(impact > 1 - k),
                    boundary=bool(j % 9 in (0, 8) or j // 9 in (0, 9) or k <= 0.012 or k >= 0.235),
                )
            )
    best = min(trials, key=lambda a: a["chi2"])
    other = min((x for x in trials if x["grazing"] != best["grazing"]), key=lambda a: a["chi2"])
    return dict(
        status="checked",
        best=best,
        alternative=other,
        delta_chi2=null - best["chi2"],
        samples=len(window.t),
    )
