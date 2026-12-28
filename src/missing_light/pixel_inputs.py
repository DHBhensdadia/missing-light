"""Join one bounded stamp to its actual exposure clock, preserving holes."""

import math
from dataclasses import dataclass
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np

from . import fits_source
from .evidence import (
    CaseError,
    Document,
    decimal_days,
    decode,
    digest,
    fields,
    integer,
    number,
    read_input,
    read_regular,
    text,
)
from .reference import rows

type Array = np.typing.NDArray[np.float64]
type Mask = np.typing.NDArray[np.bool_]


@dataclass
class Stamp:
    spec: Document
    info: Document
    wcs: Any
    time: Array
    flux: Array
    error: Array
    shifts: Array
    background: Array
    good: Mask
    masks: list[Mask]
    sky: Mask
    frames: list[Document]


def bounded(value: object, name: str, low: float, high: float) -> float:
    x = number(value, name)
    if not low <= x <= high:
        raise CaseError(f"{name} outside [{low}, {high}].")
    return x


def finite(x: float) -> float | None:
    return float(x) if math.isfinite(x) else None


def image(a: Array) -> list[float | None]:
    return [finite(x) for x in a.ravel()]


def _read(root: Path, name: object) -> bytes:
    p = root / text(name, "local FITS path", 1024)
    return read_regular(p, fits_source.LIMIT)


def _mask(shape: tuple[int, int], coords: object) -> Mask:
    m = np.zeros(shape, dtype=bool)
    for pair in rows(coords, "pixel list"):
        if not isinstance(pair, list) or len(pair) != 2:
            raise CaseError("Each pixel needs a zero-based [x,y] pair.")
        x = integer(pair[0], "column", 0, shape[1] - 1)
        y = integer(pair[1], "row", 0, shape[0] - 1)
        if m[y, x]:
            raise CaseError("Repeated pixel in mask.")
        m[y, x] = True
    return m


def _clock(hdu: Any) -> dict[int, tuple[int, float, int]]:
    result = {}
    previous = -math.inf
    for i, r in enumerate(fits_source._table(hdu, ["CADENCENO", "TIME", "QUALITY"])):
        k = integer(r["CADENCENO"], "cadence")
        t = float(r["TIME"])
        if k in result or math.isinf(t) or (math.isfinite(t) and t <= previous):
            raise CaseError("Cadences must be unique with increasing finite times.")
        if math.isfinite(t):
            previous = t
        result[k] = (i, t, integer(r["QUALITY"], "quality"))
    return result


def _slots(
    pix: dict[int, tuple[int, float, int]],
    light: dict[int, tuple[int, float, int]] | None,
    mid: float,
    width: float,
    step: float,
) -> tuple[list[Document], int]:
    slots: list[Document] = []
    for k in pix.keys() | (light or {}).keys():
        p = pix.get(k)
        lc = (light or {}).get(k)
        if lc and p and math.isfinite(lc[1]) and math.isfinite(p[1]) and abs(lc[1] - p[1]) > 1e-9:
            raise CaseError("Conflicting light curve and pixel times for the same cadence.")
        t = p[1] if p and math.isfinite(p[1]) else lc[1] if lc else math.nan
        if not math.isfinite(t) or abs(t - mid) > width * 2.5:
            continue
        dt = (t - mid) * 24
        reason = (
            "missing frame"
            if not p or not math.isfinite(p[1])
            else "missing light curve"
            if light is not None and not lc
            else "quality mismatch"
            if lc and lc[2] != p[2]
            else "flagged"
            if p[2]
            else "usable"
        )
        slots.append(
            dict(
                cadence=k,
                time=t,
                hours=dt,
                row=p[0] if p and math.isfinite(p[1]) else None,
                light_row=lc[0] if lc else None,
                quality=p[2] if p else None,
                state=reason,
            )
        )
    if not slots:
        raise CaseError("Event outside timed pixel and light-curve coverage.")
    centers = [s for s in slots if -step / 2 <= mid - s["time"] < step / 2]
    if len(centers) > 1:
        raise CaseError("Ambiguous exposure at event centre.")
    if not centers:
        centers = [
            dict(
                cadence=None,
                time=None,
                hours=0.0,
                row=None,
                light_row=None,
                quality=None,
                state="no exposure",
            )
        ]
        slots.extend(centers)
    slots.sort(key=lambda s: s["hours"])
    if len(slots) > 1600 or any(y["hours"] <= x["hours"] for x, y in pairwise(slots)):
        raise CaseError("Select up to 1600 distinct timed samples in the study window.")
    return slots, slots.index(centers[0])


def _verify(info: Document, required: set[str]) -> None:
    for i, check in enumerate(info["checks"]):
        used = i == 0 or check["hdu"].upper() in required
        if check["status"] == "invalid" or (used and check["whole"] is not True):
            raise CaseError("Verify the primary and science FITS checksums.")


def load(path: Path, *, allow_detector: bool = False) -> Stamp:
    from astropy.wcs import WCS  # type: ignore[import-untyped]

    raw = read_input(path)
    spec = fields(decode(raw), {"pixels", "light", "mid_jd", "hours", "masks", "sky", "scene"})
    mid = float(Decimal(decimal_days(spec["mid_jd"], "mid_jd")) - Decimal(2457000))
    width = bounded(spec["hours"], "hours", 0.01, 72) / 24
    light = None
    sap: Array | None = None
    linfo = None
    if spec["light"] is not None:
        with fits_source.opened(_read(path.parent, spec["light"])) as (hdus, linfo):
            _verify(linfo, {"LIGHTCURVE"})
            identity = fits_source._spoc(hdus, "LIGHTCURVE")
            lc = hdus["LIGHTCURVE"]
            light = _clock(lc)
            if lc.columns.names.count("SAP_FLUX") != 1 or lc.columns["SAP_FLUX"].unit != "e-/s":
                raise CaseError("Expected SAP_FLUX in e-/s.")
            sap = np.array(lc.data["SAP_FLUX"], dtype=float)
            if sap.ndim != 1:
                raise CaseError("Expected scalar SAP flux.")
    with fits_source.opened(_read(path.parent, spec["pixels"])) as (hdus, info):
        _verify(info, {"PIXELS", "APERTURE"})
        p = fits_source._spoc(hdus, "PIXELS")
        if light is not None and identity != p:
            raise CaseError("Light curve and pixel identities or clocks differ.")
        h = hdus["PIXELS"]
        ap = fits_source._extension(hdus, "APERTURE")
        if ap.header.get("NAXIS") != 2 or ap.header.get("TICID", p["TICID"]) != p["TICID"]:
            raise CaseError("Expected the matching aperture image.")
        ny = integer(ap.header["NAXIS2"], "height", 2, 64)
        nx = integer(ap.header["NAXIS1"], "width", 2, 64)
        try:
            if not all(
                key in ap.header for key in ("CRPIX1", "CRPIX2", "CRVAL1", "CRVAL2")
            ) or not (
                all(key in ap.header for key in ("CDELT1", "CDELT2"))
                or all(key in ap.header for key in ("CD1_1", "CD2_2"))
            ):
                raise CaseError("Incomplete aperture WCS.")
            wcs = WCS(ap.header, naxis=2, fix=False)
            if (
                not wcs.has_celestial
                or wcs.wcs.radesys != "ICRS"
                or list(wcs.wcs.ctype) != ["RA---TAN", "DEC--TAN"]
            ):
                raise CaseError("Provide the stamp's celestial RA/Dec tangent WCS.")
            yy, xx = np.indices((ny, nx))
            if not np.isfinite(
                wcs.all_pix2world(np.column_stack([xx.ravel(), yy.ravel()]), 0)
            ).all():
                raise CaseError("Nonfinite sky projection.")
        except (CaseError, ValueError, TypeError, ArithmeticError) as exc:
            if not allow_detector:
                raise CaseError(str(exc)) from exc
            wcs = None
        step = bounded(p["TIMEDEL"], "cadence days", 1e-6, 1)
        clock = _clock(h)
        frames, center = _slots(clock, light, mid, width, step)
        n = len(frames)
        if n * nx * ny > 300000:
            raise CaseError("Reduce the study to at most 300000 pixel measurements.")
        pipeline = (ap.data & 2) != 0
        sky = (ap.data & 4) != 0 if spec["sky"] is None else _mask((ny, nx), spec["sky"])
        masks = [pipeline]
        names = ["Pipeline"]
        for item in rows(spec["masks"], "masks"):
            m = fields(item, {"name", "pixels"})
            name = text(m["name"], "mask name", 50)
            if name in names or len(names) >= 8:
                raise CaseError("Use at most eight uniquely named apertures.")
            names.append(name)
            masks.append(_mask((ny, nx), m["pixels"]))
        if not all(m.any() for m in masks):
            raise CaseError("Apertures must contain pixels.")
        idx = [i for i, f in enumerate(frames) if f["row"] is not None]
        ix = np.array([frames[i]["row"] for i in idx], dtype=int)

        def column(name: str, unit: str, vector: bool = False) -> Array:
            if h.columns.names.count(name) != 1 or h.columns[name].unit != unit:
                raise CaseError(f"Expected {name} in {unit}.")
            a = h.data[name]
            shape = (ny, nx) if vector else ()
            if a.shape != (len(clock), *shape) or a.dtype.kind != "f":
                raise CaseError(f"Inconsistent {name} shape or type.")
            out = np.full((n, *shape), np.nan)
            out[idx] = a[ix]
            if np.isinf(out).any():
                raise CaseError("Infinite measurement in pixel data.")
            return out

        cube = column("FLUX", "e-/s", True)
        err = column("FLUX_ERR", "e-/s", True)
        shifts = np.column_stack([column("POS_CORR1", "pixel"), column("POS_CORR2", "pixel")])
        bkg = column("FLUX_BKG", "e-/s", True)
        info.update(
            identity=p,
            simulated=bool(hdus[0].header.get("SIMULATE", False)),
            crowding=h.header.get("CROWDSAP"),
            throughput=h.header.get("FLFRCSAP"),
            untimed=sum(not math.isfinite(t) for _, t, _ in clock.values()),
            light=linfo,
            study=digest(raw),
            center=center,
            mid_jd=spec["mid_jd"],
            hours=width * 24,
            nx=nx,
            ny=ny,
            masks=names,
            epoch=2000 + (mid + 2457000 - 2451545) / 365.25,
            wcs=wcs.to_header_string() if wcs is not None else None,
            sky=np.flatnonzero(sky).tolist(),
        )
    support = np.isfinite(cube) & np.isfinite(err) & (err > 0)
    for i, f in enumerate(frames):
        j = f["light_row"]
        f["sap"] = finite(float(sap[j])) if sap is not None and j is not None else None
        f["present"] = [bool(support[i][m].all()) for m in masks]
        if f["state"] == "usable" and not all(f["present"]):
            f["state"] = "incomplete aperture"
        f["shift"] = image(shifts[i])
    good = np.array([f["state"] == "usable" for f in frames])
    t = np.array([f["hours"] for f in frames])
    bg = np.array([np.median(r[np.isfinite(r)]) if np.isfinite(r).any() else np.nan for r in bkg])
    return Stamp(spec, info, wcs, t, cube, err, shifts, bg, good, masks, sky, frames)
