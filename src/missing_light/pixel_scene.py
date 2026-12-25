"""Compare aperture light budgets without assigning the dimming to a star."""

import math

import numpy as np

from .evidence import CaseError, Document, fields, number, text
from .pixel_inputs import Array, Mask, Stamp, bounded, image
from .reference import day, rows, star
from .targets import _distance, _move, position

DRAWS = 512
_GRID = np.linspace(-9, 9, 36001)
_CDF = np.array([0.5 * math.erfc(-x / math.sqrt(2)) for x in _GRID])


def _interval(values: Array) -> list[float]:
    return [float(a) for a in np.percentile(values, [2.5, 50, 97.5])]


def _profile(center: Array, width: Array, size: int) -> Array:
    edges = np.arange(size + 1) - 0.5
    answer: Array = np.diff(
        np.interp((edges[None, :] - center[:, None]) / width[:, None], _GRID, _CDF), axis=1
    )
    return answer


def _stars(s: Stamp, spec: Document, ref: Array) -> list[Document]:
    result: list[Document] = []
    names: set[str] = set()
    for item in rows(spec["stars"], "stars"):
        a = fields(
            item,
            {"id", "ra", "dec", "epoch", "pm_ra_cosdec", "pm_dec", "mag", "mag_error", "error_px"},
        )
        name = star(a["id"])
        if name.casefold() in names or len(names) >= 24:
            raise CaseError("Use at most 24 distinct stars with the intended target first.")
        names.add(name.casefold())
        ra, dec = position(a["ra"], a["dec"])
        year = bounded(a["epoch"], "reference year", 1800, 2200)
        dx, dy = a["pm_ra_cosdec"], a["pm_dec"]
        if (dx is None) != (dy is None):
            raise CaseError("Supply both motion components or neither.")
        scale = math.radians((s.info["epoch"] - year) / 3600000)
        point = (
            (ra, dec)
            if dx is None
            else _move(ra, dec, number(dx, "east") * scale, number(dy, "north") * scale)
        )
        x, y = s.wcs.all_world2pix([point], 0)[0]
        if not math.isfinite(x + y):
            raise CaseError("Star cannot be projected on the stamp tangent plane.")
        ny, nx = ref.shape
        on = bool(-0.5 <= x < nx - 0.5 and -0.5 <= y < ny - 0.5)
        # A local peak is a registration diagnostic, never a source assignment.
        peak = None
        if on:
            yy, xx = np.indices(ref.shape)
            nearby = np.isfinite(ref) & (np.hypot(xx - x, yy - y) < 1.8)
            if nearby.any():
                pos = np.unravel_index(np.argmax(np.where(nearby, ref, -np.inf)), ref.shape)
                peak = float(math.hypot(pos[1] - x, pos[0] - y))
        result.append(
            dict(
                id=name,
                position=point,
                x=float(x),
                y=float(y),
                on_stamp=on,
                motion_missing=dx is None and year != s.info["epoch"],
                peak_distance=peak,
                moved_arcsec=_distance((ra, dec), point),
                mag=bounded(a["mag"], "T magnitude", -8, 40),
                mag_error=bounded(a["mag_error"], "magnitude error", 0, 3),
                error_px=bounded(a["error_px"], "position error", 0, 10),
                budgets=[],
            )
        )
    if not result:
        raise CaseError("Supply a target first.")
    for row in result:
        row.update(
            separation=_distance(row["position"], result[0]["position"]),
            contrast=row["mag"] - result[0]["mag"],
        )
    return result


def model(s: Stamp, phot: Document, ref: Array, cov: Array, inside: Mask, seed: int) -> Document:
    cfg = fields(
        s.spec["scene"],
        {
            "source",
            "captured",
            "sigma",
            "width_error",
            "alignment",
            "zero_point",
            "zero_error",
            "background_error",
            "stars",
        },
    )
    text(cfg["source"], "catalogue source")
    day(cfg["captured"])
    width = bounded(cfg["sigma"], "Gaussian sigma", 0.15, 6)
    spread = bounded(cfg["width_error"], "width error", 0, width / 2)
    calibration = bounded(cfg["zero_point"], "T zero point", 0, 35)
    zero_error = bounded(cfg["zero_error"], "zero point error", 0, 3)
    offset = bounded(cfg["alignment"], "registration error", 0, 10)
    sky_error = bounded(cfg["background_error"], "background error", 0, 1e7)
    stars = _stars(s, cfg, ref)
    apertures = phot["apertures"]
    scene: Document = dict(
        inputs=cfg,
        stars=stars,
        seed=seed,
        draws=DRAWS,
        budgets=[],
        status="target in stamp" if stars[0]["on_stamp"] else "target outside stamp",
    )
    if not apertures:
        scene["status"] += " · depth unavailable"
        return scene
    rng = np.random.default_rng(seed)
    shifts = s.shifts[inside]
    has_shift = bool(np.isfinite(shifts).all())
    motion = shifts.mean(axis=0) if has_shift else np.zeros(2)
    scene.update(shift=image(motion), pointing_available=has_shift)
    registration = rng.normal(0, offset, (DRAWS, 2)) + motion
    sigma = np.maximum(0.05, rng.normal(width, spread, DRAWS))
    zero = rng.normal(calibration, zero_error, DRAWS)
    bg = rng.normal(0, sky_error, (DRAWS, 1))
    size = np.array([m.sum() for m in s.masks])
    baseline = np.array([a["baseline"] for a in apertures])
    available = baseline - bg * size
    # A common baseline error in e-/s also moves the measured deficit.
    depth = np.array([a["depth"] for a in apertures])
    ev, v = np.linalg.eigh(cov)
    samples = depth + (rng.normal(size=(DRAWS, len(ev))) * np.sqrt(np.maximum(ev, 0))) @ v.T
    losses = samples * baseline
    total = np.zeros_like(losses)
    contributions = []
    ny, nx = ref.shape
    for a in stars:
        x, y = (registration + rng.normal(0, a["error_px"], (DRAWS, 2)) + [a["x"], a["y"]]).T
        px = _profile(x, sigma, nx)
        py = _profile(y, sigma, ny)
        throughput = np.column_stack([np.sum((py @ m) * px, axis=1) for m in s.masks])
        scale = 10 ** (0.4 * (zero - rng.normal(a["mag"], a["mag_error"], DRAWS)))
        rates = throughput * scale[:, None]
        contributions.append((rates, throughput))
        total += rates
    for j in range(len(s.masks)):
        residual = available[:, j] - total[:, j]
        limits = _interval(residual)
        deficit = bool(limits[-1] < 0)
        scene["budgets"].append(
            dict(
                predicted=_interval(total[:, j]),
                unexplained=limits,
                measured=float(baseline[j]),
                background_sigma=float(sky_error * size[j]),
                status="model too bright"
                if deficit
                else "unassigned light"
                if limits[0] > 0
                else "consistent",
            )
        )
        for a, (rates, throughput) in zip(stars, contributions, strict=True):
            rate = rates[:, j]
            valid = (rate > 1e-12) & (available[:, j] > 0)
            entry: Document = dict(
                throughput=_interval(throughput[:, j]),
                rate=_interval(rate),
                fraction=None,
                required=None,
                expected=None,
                status="insufficient light constraint",
            )
            if valid.all():
                fraction = rate / available[:, j]
                loss = losses[:, j] / rate
                bounds = _interval(loss)
                uncertain = (
                    deficit
                    or a["motion_missing"]
                    or not has_shift
                    or not a["on_stamp"]
                    or bool(phot["tracks"])
                )
                state = (
                    "no measured dip"
                    if bounds[1] <= 0
                    else "uncertain model"
                    if uncertain
                    else "exceeds full loss"
                    if bounds[0] > 1
                    else "boundary possible"
                    if bounds[2] >= 1
                    else "possible"
                )
                entry.update(fraction=_interval(fraction), required=bounds, status=state)
                if (rates[:, 0] > 1e-12).all():
                    # Transfer the same physical loss in the pipeline aperture to this one.
                    predicted = losses[:, 0] / rates[:, 0] * rate / baseline[j]
                    entry.update(
                        expected=_interval(predicted), mismatch=_interval(samples[:, j] - predicted)
                    )
            a["budgets"].append(entry)
    return scene
