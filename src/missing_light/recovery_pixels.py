"""A fixed-noise intervention and an independent, clock-blind aperture reduction."""

import math
from dataclasses import dataclass

import numpy as np

from .evidence import CaseError, Document
from .pixel_inputs import Array, Mask, Stamp, bounded
from .pixel_scene import _profile, _stars
from .trial_methods import search
from .trial_models import Orbit, overlap


def implant(t: Array, orbit: Orbit, exposure: float) -> tuple[Array, Document]:
    """Average the occulted area across the portion of each integration in transit."""
    half = orbit.duration / 2
    phase = t - orbit.epoch
    cycles = np.rint(phase / orbit.period)
    phase -= cycles * orbit.period
    lo = np.maximum(-half, phase - exposure / 2)
    hi = np.minimum(half, phase + exposure / 2)
    loss = np.zeros_like(t)
    amplitude = math.sqrt(orbit.scaled_axis**2 - orbit.impact**2)
    for i in np.flatnonzero(hi > lo):
        step = (hi[i] - lo[i]) / 31
        for j in range(31):
            angle = 2 * math.pi * (lo[i] + (j + 0.5) * step) / orbit.period
            z = math.hypot(orbit.impact, amplitude * math.sin(angle))
            loss[i] += overlap(z, orbit.radius) * step / exposure
    labels, counts = np.unique(cycles[loss > 0], return_counts=True)
    return loss, dict(
        duration=2 * half,
        cycles=labels[counts >= 2].astype(int).tolist(),
        samples=int(np.count_nonzero(loss)),
        intrinsic_ppm=float(loss.max() * 1e6),
    )


def response(s: Stamp, star: Document, support: Mask, width: float) -> Array:
    """Pixel integral, without normalizing away flux outside the cutout."""
    dx, dy = s.shifts[s.good].T
    y, x = np.where(support)
    sigma = np.full(len(dx), width)
    px = _profile(star["x"] + dx, sigma, s.flux.shape[2])
    py = _profile(star["y"] + dy, sigma, s.flux.shape[1])
    return px[:, x] * py[:, y] * float(star["rate"])


@dataclass
class Field:
    stamp: Stamp
    time: Array
    flux: Array
    error: Array
    basis: Array
    support: Mask
    aperture: Mask
    stars: list[Document]
    profiles: list[Array]

    def residual(self, y: Array) -> Array:
        return y - self.basis @ (self.basis.T @ y)

    def measure(self, pixels: Array, grid: Document) -> Document:
        """Only the measured cube, search configuration and assumed field are visible."""
        y = pixels[:, self.aperture].sum(axis=1)
        clean = self.residual(y)
        peaks = {}
        for arm, values in (("raw", y), ("clean", clean)):
            peaks[arm] = search(dict(time=self.time.tolist(), flux=values.tolist()), grid, "box")
        peak = peaks["clean"]
        if peak["score"] >= grid["threshold"]:
            peak["vet"] = self.vet(pixels, clean, peak, grid["hours"])
        return peaks

    def vet(self, pixels: Array, clean: Array, peak: Document, hours: float) -> Document:
        phase = self.time - peak["epoch"]
        cycle = np.rint(phase / peak["period"])
        inside = abs(phase - cycle * peak["period"]) < hours / 48
        out: Document = dict(host=None, cause="unresolved", reason="Insufficient repeated support")
        off = ~inside
        if off.sum() < 8 or inside.sum() < 4:
            return out
        background = np.median(clean[off])
        dips = 0
        for label in np.unique(cycle[inside]):
            use = inside & (cycle == label)
            if use.sum() >= 2 and np.mean(clean[use]) < background:
                dips += 1
        out["dips"] = dips
        # Residualize the box against exactly the nuisance model used for photometry.
        box = self.residual(inside.astype(float))
        norm = float(box @ box)
        if norm < 1:
            return out
        weights = -box / norm
        diff = weights @ pixels
        residual = self.residual(pixels + inside[:, None] * diff)
        robust = 1.4826 * np.median(abs(residual - np.median(residual, axis=0)), axis=0)
        err = np.maximum(
            np.linalg.norm(weights[:, None] * self.error, axis=0), robust / math.sqrt(norm)
        )
        signal = diff / err
        fits = []
        for star, profile in zip(self.stars, self.profiles, strict=True):
            model = -(weights[inside] @ profile[inside]) / err
            size = float(np.linalg.norm(model))
            if size <= 1e-10:
                continue
            snr = max(0.0, float(model @ signal) / size)
            mismatch = float(np.mean((signal - model * (snr / size)) ** 2))
            fits.append(
                dict(star=star["id"], depth=snr / size, error=1 / size, snr=snr, residual=mismatch)
            )
        fits.sort(key=lambda f: -f["snr"])
        out["fits"] = fits
        if len(fits) < 2:
            out["reason"] = "No alternative source to test"
            return out
        best = fits[0]
        margin = best["snr"] ** 2 - fits[1]["snr"] ** 2
        out["margin"] = margin
        if best["snr"] < 5 or margin < 9:
            out["reason"] = "Weak or ambiguous difference image"
        elif best["residual"] > 4:
            out["reason"] = "Image shape conflicts with the field model"
        else:
            out["host"] = best["star"]
            if dips < 2:
                out["reason"] = "Fewer than two dim cycles"
            elif best["depth"] - 3 * best["error"] > 0.04:
                out.update(cause="too deep", reason="Too deep for the small dark disk model")
            else:
                out.update(cause="compatible", reason="Repeated and compatible with a small disk")
        return out


def prepare(s: Stamp) -> Field:
    take = s.good
    if take.sum() < 24 or not np.isfinite(s.shifts[take]).all():
        raise CaseError("Require 24 usable frames and measured pointing for each.")
    good = np.isfinite(s.flux[take]) & np.isfinite(s.error[take]) & (s.error[take] > 0)
    support = good.all(axis=0)
    if support.sum() < 6 or not support[s.masks[0]].all():
        raise CaseError("Need at least six common pixels including the pipeline mask.")
    flux = s.flux[take][:, support]
    err = s.error[take][:, support]
    aperture = s.masks[0][support]
    if float(np.median(flux[:, aperture].sum(axis=1))) <= 0:
        raise CaseError("Require positive aperture baseline.")
    time = (s.time[take] - s.time[take][0]) / 24
    dx, dy = s.shifts[take].T
    terms = [np.ones(len(time))]
    for x in (time, dx, dy, dx * dy, dx**2, dy**2):
        if x.std() > 1e-9:
            terms.append((x - x.mean()) / x.std())
    u, values, _ = np.linalg.svd(np.column_stack(terms), full_matrices=False)
    basis = u[:, values > values[0] * 1e-7]
    scene = s.spec["scene"]
    if not isinstance(scene, dict) or not {"sigma", "stars", "zero_point"} <= scene.keys():
        raise CaseError("Supply scene width, stars and zero point.")
    width = bounded(scene["sigma"], "model width", 0.1, 4)
    zero = bounded(scene["zero_point"], "zero point", 0, 35)
    stars = _stars(s, scene, np.median(s.flux[take], axis=0))
    if len(stars) * flux.size > 4_000_000:
        raise CaseError("Use a smaller field for the profile comparison.")
    for star in stars:
        star["rate"] = 10 ** (0.4 * (zero - star["mag"]))
    profiles = [response(s, star, support, width) for star in stars]
    return Field(s, time, flux, err, basis, support, aperture, stars, profiles)
