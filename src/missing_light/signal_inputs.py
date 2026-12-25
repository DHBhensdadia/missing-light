"""Bounded aperture ensembles with separate astronomical and acquisition times."""

import math
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import numpy as np

from . import fits_source
from .activity import Vector
from .evidence import (
    CaseError,
    Document,
    Observation,
    decimal_days,
    decode,
    digest,
    fields,
    integer,
    number,
    read_input,
    text,
)
from .reference import day, identifier, star
from .targets import _distance, position

type Index = np.typing.NDArray[np.int64]
type Sky = dict[str, tuple[float, float]]


@dataclass
class Series:
    info: Document
    t: Vector
    acquisition: Vector
    flux: Vector
    quality: Index
    cadence: Index
    background: Vector
    dx: Vector
    dy: Vector

    @property
    def target(self) -> str:
        return str(self.info["target"])

    @property
    def key(self) -> str:
        return str(self.info["detector"])


def _native(path: Path, column: str) -> tuple[Document, list[list[float | int | None]]]:
    if column not in ("SAP_FLUX", "PDCSAP_FLUX"):
        raise CaseError("Select a SPOC light-curve flux column.")
    with path.open("rb") as input_file:
        raw = input_file.read(fits_source.LIMIT + 1)
    with fits_source.opened(raw) as (hdus, checks):
        if any(c["status"] == "invalid" for c in checks["checks"]):
            raise CaseError("Invalid FITS checksum.")
        h = fits_source._spoc(hdus, "LIGHTCURVE")
        header = hdus[0].header
        table = hdus["LIGHTCURVE"]
        columns = [
            "CADENCENO",
            "TIME",
            column,
            "QUALITY",
            "SAP_BKG",
            "POS_CORR1",
            "POS_CORR2",
            "TIMECORR",
            "MOM_CENTR1",
            "MOM_CENTR2",
        ]
        rows = fits_source._table(table, columns)
        if table.columns["TIMECORR"].unit != "d":
            raise CaseError("Require TIMECORR in days.")
        coords = position(header["RA_OBJ"], header["DEC_OBJ"])
    pixel = []
    for name in columns[-2:]:
        available = [r[name] for r in rows if math.isfinite(r[name]) and not r["QUALITY"]]
        if available:
            pixel.append(float(np.median(available)))
    info = dict(
        target=f"TIC:{h['TICID']}",
        sector=h["SECTOR"],
        camera=h["CAMERA"],
        ccd=h["CCD"],
        pixel=pixel if len(pixel) == 2 else None,
        sky=coords,
        release=str(h["DATA_REL"]),
        notes=h["PROCVER"] + " https://heasarc.gsfc.nasa.gov/docs/tess/data_release_notes.html",
        source=digest(raw),
        checks=checks["checks"],
        column=column,
        reference="2457000",
        product="SPOC LIGHTCURVE",
        native=True,
    )
    return info, [
        [
            r["CADENCENO"],
            r["TIME"],
            r[column],
            r["QUALITY"],
            r["SAP_BKG"],
            r["POS_CORR1"],
            r["POS_CORR2"],
            r["TIMECORR"] * 86400,
        ]
        for r in rows
    ]


def _prepared(root: Path, item: Document) -> tuple[Document, list[list[float | int | None]]]:
    fields(item, {"table", "sector", "camera", "ccd", "pixel", "ra", "dec", "telemetry"})
    obs = Observation.parse(read_input(root / text(item["table"], "observation path")))
    m = obs.metadata
    info = dict(
        target=star(m["target"]),
        sky=position(item["ra"], item["dec"]),
        source=obs.fingerprint,
        upstream=m["source_sha256"],
        column=m["flux_column"],
        reference=m["reference_jd"],
        release=m["release"],
        notes=m["release_notes"],
        product=m["product"],
        native=False,
        sector=item["sector"],
        camera=item["camera"],
        ccd=item["ccd"],
        pixel=item["pixel"],
    )
    extras: dict[int, list[float | None]] = {}
    if item["telemetry"] is not None:
        raw = read_input(root / text(item["telemetry"], "telemetry path"))
        aux = fields(decode(raw), {"observation_sha256", "rows"})
        if aux["observation_sha256"] != obs.fingerprint or not isinstance(aux["rows"], list):
            raise CaseError("Telemetry must identify its prepared table.")
        info["telemetry"] = digest(raw)
        for values in aux["rows"]:
            if not isinstance(values, list) or len(values) != 5:
                raise CaseError("Supply cadence, background, dx, dy and correction seconds.")
            key = integer(values[0], "cadence")
            if key not in obs.samples or key in extras:
                raise CaseError("Telemetry requires unique matching cadences.")
            extras[key] = [number(v, "telemetry") if v is not None else None for v in values[1:]]
    return info, [
        [
            s.cadence,
            None if s.time is None else float(s.time),
            s.flux,
            s.quality,
            *extras.get(s.cadence, [None] * 4),
        ]
        for s in obs.samples.values()
    ]


def _series(root: Path, item: object, zero: Decimal, span: float) -> Series:
    if isinstance(item, dict) and "fits" in item:
        x = fields(item, {"fits", "column"})
        info, rows = _native(root / text(x["fits"], "FITS path"), x["column"])
    else:
        info, rows = _prepared(
            root,
            fields(item, {"table", "sector", "camera", "ccd", "pixel", "ra", "dec", "telemetry"}),
        )
    sector = integer(info["sector"], "sector", 1, 9999)
    camera = integer(info["camera"], "camera", 1, 4)
    ccd = integer(info["ccd"], "CCD", 1, 4)
    pixel = info["pixel"]
    if pixel is not None and (
        not isinstance(pixel, list)
        or len(pixel) != 2
        or any(not 0 <= number(x, "pixel") <= 4096 for x in pixel)
    ):
        raise CaseError("Provide a detector column and row or null.")
    info["detector"] = f"S{sector} · {camera}/{ccd}"
    cadence = np.array([integer(r[0], "cadence") for r in rows], dtype=np.int64)
    flags = np.array([integer(r[3], "quality", 0, 2**32 - 1) for r in rows], dtype=np.int64)
    if len(np.unique(cadence)) != len(cadence):
        raise CaseError("Duplicate exposure number.")
    a = np.asarray(rows, dtype=float)
    if np.any(np.isinf(a)) or np.any(np.abs(a[:, 4:7]) > 1e30):
        raise CaseError("Check finite flux and telemetry.")
    time = a[:, 1] + float(Decimal(info["reference"]) - zero)
    mask = np.isfinite(time) & (time >= 0) & (time < span)
    t = time[mask]
    corr = a[mask, 7]
    if len(t) < 8 or np.any(np.diff(t) <= 0):
        raise CaseError("Require eight ordered timed samples in the study interval.")
    corrected = bool(np.isfinite(corr).all())
    if (not corrected and np.isfinite(corr).any()) or np.any(np.abs(corr) > 900):
        raise CaseError("Use a consistent acquisition clock for all timed cadences.")
    onboard = t - corr / 86400 if corrected else t.copy()
    if np.any(np.diff(onboard) <= 0):
        raise CaseError("Check acquisition time ordering.")
    flux = a[mask, 2]
    good = np.isfinite(flux) & (flags[mask] == 0)
    if good.sum() >= 6:
        baseline = float(np.median(flux[good]))
        if baseline <= 0 or np.any(np.abs(flux) > baseline * 1e5):
            raise CaseError("Check flux normalization.")
        flux = (flux / baseline - 1) * 1e6
        info["baseline"] = baseline
    else:
        flux = np.full_like(flux, np.nan)
        info["baseline"] = None
    info.update(
        rows=len(rows),
        timed=len(t),
        untimed=int(np.count_nonzero(~np.isfinite(time))),
        flagged=int(np.count_nonzero(flags[mask])),
        corrected=corrected,
        start=float(t[0]),
        stop=float(t[-1]),
    )
    return Series(
        info, t, onboard, flux, flags[mask], cadence[mask], a[mask, 4], a[mask, 5], a[mask, 6]
    )


def _clock(row: object, known: bool, zero: Decimal, span: float, sky: Sky) -> Document:
    keys = {
        "id",
        "target",
        "epoch",
        "period_days",
        "hours",
        "epoch_error_min",
        "period_error_s",
        "correlation",
    }
    if known:
        keys |= {"ra", "dec", "kind", "source", "captured"}
    x = fields(row, keys)
    name = star(x["target"])
    if known:
        day(x["captured"])
        text(x["source"], "catalogue citation", 512)
        if x["kind"] not in ("binary", "planet", "candidate", "other"):
            raise CaseError("Unknown reference class.")
        xy = position(x["ra"], x["dec"])
        if _distance(sky.setdefault(name, xy), xy) > 2:
            raise CaseError("Reference position conflicts with target.")
    elif name not in sky:
        raise CaseError("Identify each candidate target in the field.")
    identifier(x["id"])
    for key in ("period_days", "hours", "epoch_error_min", "period_error_s", "correlation"):
        number(x[key], key)
    p = x["period_days"]
    if (
        not 0.05 <= p <= 1000
        or not 0.01 <= x["hours"] < 4 * p
        or span / p > 512
        or not 0 <= x["epoch_error_min"] <= 1440
        or not 0 <= x["period_error_s"] <= p * 86400
        or abs(x["correlation"]) > 1
    ):
        raise CaseError("Check duration, period, timing errors or study span (512 cycles).")
    epoch = float(Decimal(decimal_days(x["epoch"], "JD TDB")) - zero)
    if abs(epoch) > 1e5:
        raise CaseError("Use a nearby epoch in full JD TDB.")
    return dict(x, target=name, known=known, day=epoch)


def load(path: Path) -> tuple[Document, list[Series], Sky, list[Document]]:
    raw = read_input(path)
    x = fields(
        decode(raw),
        {
            "start_jd",
            "end_jd",
            "bin_minutes",
            "radius_arcsec",
            "series",
            "positions",
            "signals",
            "known",
        },
    )
    zero = Decimal(decimal_days(x["start_jd"], "start"))
    span = float(Decimal(decimal_days(x["end_jd"], "end")) - zero)
    minutes = number(x["bin_minutes"], "bin minutes")
    radius = number(x["radius_arcsec"], "sky radius")
    if not 0.1 <= span <= 3660 or not 2 <= minutes <= 1440 or not 1 <= radius <= 3600:
        raise CaseError("Check survey span, time bin or angular radius.")
    if not all(isinstance(x[k], list) for k in ("series", "positions", "signals", "known")):
        raise CaseError("Supply lists of observations, positions and clocks.")
    if (
        len(x["series"]) > 48
        or len(x["positions"]) > 64
        or len(x["known"]) + len(x["signals"]) > 80
        or not (x["signals"] or x["series"])
    ):
        raise CaseError("Limit the study to 48 series, 64 extra positions and 80 clocks.")
    sky: Sky = {}
    series = []
    seen = set()
    clocks: dict[int, bool] = {}
    count = 0
    for item in x["series"]:
        s = _series(path.parent, item, zero, span)
        count += s.info["rows"]
        if count > 400000 or span * 1440 / minutes > 8192:
            raise CaseError("Limit the survey to 400000 rows and 8192 time bins.")
        key = (s.target, s.info["sector"])
        if key in seen or _distance(sky.setdefault(s.target, s.info["sky"]), s.info["sky"]) > 2:
            raise CaseError("Require one product per target and sector with consistent position.")
        seen.add(key)
        if clocks.setdefault(key[1], s.info["corrected"]) != s.info["corrected"]:
            raise CaseError("Do not mix acquisition and barycentric bins in one sector.")
        series.append(s)
    for item in x["positions"]:
        r = fields(item, {"target", "ra", "dec"})
        name = star(r["target"])
        if name in sky:
            raise CaseError("Duplicate target position.")
        sky[name] = position(r["ra"], r["dec"])
    candidates = [_clock(row, False, zero, span, sky) for row in x["signals"]]
    refs = [_clock(row, True, zero, span, sky) for row in x["known"]]
    all_clocks = sorted(candidates + refs, key=lambda r: r["id"])
    if len({r["id"] for r in all_clocks}) != len(all_clocks):
        raise CaseError("Require distinct signal identifiers.")
    return (
        dict(
            start_jd=x["start_jd"],
            end_jd=x["end_jd"],
            span=span,
            bin_minutes=minutes,
            radius_arcsec=radius,
            specification=digest(raw),
        ),
        sorted(series, key=lambda s: (s.key, s.target)),
        sky,
        all_clocks,
    )
