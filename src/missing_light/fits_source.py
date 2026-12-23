"""Read bounded local FITS HDUs, retaining independent checksum verdicts."""

import io
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from .evidence import MAX_ROWS, CaseError, Document, digest

LIMIT = 96 * 1024 * 1024
TESS_KEYS = ("TICID", "SECTOR", "CAMERA", "CCD", "DATA_REL", "PROCVER")


def _sum(data: memoryview) -> int:
    import numpy as np

    # Even the largest permitted file fits in this accumulator before end-around carry.
    value = int(np.frombuffer(data, dtype=">u4").sum(dtype=np.uint64))
    while value >> 32:
        value = (value & 0xFFFFFFFF) + (value >> 32)
    return value


def _check(hdu: Any, raw: memoryview) -> Document:
    info = hdu.fileinfo()
    start, mid = info["hdrLoc"], info["datLoc"]
    end = mid + info["datSpan"]
    if start % 2880 or end % 2880 or end > len(raw):
        raise CaseError("Truncated or misaligned FITS block.")
    header = hdu.header
    stored = header.get("DATASUM")
    checksum = header.get("CHECKSUM")
    whole = (
        None
        if "CHECKSUM" not in header
        else (
            isinstance(checksum, str)
            and len(checksum) == 16
            and checksum.isascii()
            and checksum.isalnum()
            and header.count("CHECKSUM") == 1
            and _sum(raw[start:end]) == 0xFFFFFFFF
        )
    )
    data = (
        None
        if "DATASUM" not in header
        else (
            header.count("DATASUM") == 1
            and str(stored).strip().isdigit()
            and str(_sum(raw[mid:end])) == str(stored).strip().lstrip("0").rjust(1, "0")
        )
    )
    public: bool | str | None
    public_data: bool | str | None
    verdict = {0: False, 1: True, 2: None}
    try:
        public = verdict[hdu.verify_checksum()]
        public_data = verdict[hdu.verify_datasum()]
    except (ValueError, TypeError, OverflowError):
        public = public_data = "error"
    if whole is False or data is False:
        status = "invalid"
    elif whole != public or data != public_data:
        status = "disagreement"
    elif whole is None:
        status = "data_only" if data else "absent"
    else:
        status = "verified"
    return {
        "hdu": hdu.name,
        "status": status,
        "whole": whole,
        "data": data,
        "astropy_whole": public,
        "astropy_data": public_data,
        "end": end,
    }


@contextmanager
def opened(raw: bytes) -> Iterator[tuple[Any, Document]]:
    import astropy  # type: ignore[import-untyped]
    from astropy.io import fits  # type: ignore[import-untyped]
    from astropy.io.fits.verify import VerifyError  # type: ignore[import-untyped]

    if len(raw) > LIMIT or len(raw) % 2880 or not raw.startswith(b"SIMPLE  ="):
        raise CaseError("Expected an uncompressed FITS file up to 96 MiB with whole blocks.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            with fits.open(io.BytesIO(raw), memmap=False, lazy_load_hdus=False) as hdus:
                hdus.verify("exception")
                checks = [_check(h, memoryview(raw)) for h in hdus]
                if not checks or checks[-1]["end"] != len(raw):
                    raise CaseError("Unexpected trailing FITS content.")
                yield (
                    hdus,
                    {"sha256": digest(raw), "astropy": astropy.__version__, "checks": checks},
                )
    except CaseError:
        raise
    except (
        Warning,
        VerifyError,
        ValueError,
        OSError,
        KeyError,
        TypeError,
        IndexError,
        OverflowError,
        AttributeError,
    ) as error:
        raise CaseError(f"Invalid FITS structure or column ({type(error).__name__}).") from error


def integrity(raw: bytes) -> Document:
    with opened(raw) as (_, report):
        return report


def _value(value: Any) -> object:
    if hasattr(value, "item"):
        value = value.item()
    if not isinstance(value, (str, int, float)):
        raise CaseError("Map only scalar FITS columns.")
    return value


def _table(hdu: Any, names: list[str]) -> list[Document]:
    if not 1 <= hdu.header["NAXIS2"] <= MAX_ROWS:
        raise CaseError(f"FITS table must have 1 to {MAX_ROWS} rows.")
    if hdu.header.get("XTENSION") != "BINTABLE" or hdu.header.get("ZIMAGE"):
        raise CaseError("Choose an uncompressed FITS binary table.")
    columns = {}
    for name in names:
        if hdu.columns.names.count(name) != 1:
            raise CaseError(f"Missing or ambiguous FITS column {name}.")
        column = hdu.columns[name]
        if (
            column.dim
            or str(column.format).lstrip("0123456789").startswith(("P", "Q"))
            or column.null is not None
        ):
            raise CaseError(f"Unsupported vector or integer null encoding in {name}.")
        values = hdu.data[name]
        if values.ndim != 1:
            raise CaseError(f"Expected scalar values in {name}.")
        columns[name] = values
    return [
        {name: _value(values[i]) for name, values in columns.items()}
        for i in range(hdu.header["NAXIS2"])
    ]


def _extension(hdus: Any, name: str) -> Any:
    matches = [hdu for hdu in hdus[1:] if hdu.name.upper() == name.upper()]
    if len(matches) != 1:
        raise CaseError("Expected exactly one FITS extension with the specified name.")
    return matches[0]


def _spoc(hdus: Any, extension: str) -> Document:
    p = hdus[0].header
    t = _extension(hdus, extension).header
    if (
        p.get("TELESCOP") != "TESS"
        or not str(p.get("PROCVER", "")).lower().startswith("spoc-")
        or t.get("TICID") != p["TICID"]
        or t["TIMESYS"] != "TDB"
        or t["TIMEREF"] != "SOLARSYSTEM"
        or t["BJDREFI"] != 2457000
        or t["BJDREFF"] != 0
        or t.get("TIMEZERO", 0) != 0
        or t.get("TIMEOFFS", 0) != 0
        or t.get("TREFPOS", "BARYCENTER") != "BARYCENTER"
        or t.get("BJDREF", 2457000) != 2457000
        or t["TIMEUNIT"] != "d"
        or t["TIMEPIXR"] != 0.5
    ):
        raise CaseError("TESS product or clock metadata are inconsistent.")
    return {**{key: p[key] for key in TESS_KEYS}, "TIMEDEL": t["TIMEDEL"]}


def _pair(light: list[Document], identity: Document, raw: bytes) -> Document:
    with opened(raw) as (hdus, report):
        if _spoc(hdus, "PIXELS") != identity:
            raise CaseError("Pixel and light-curve identities or time bases differ.")
        pixels = _table(hdus["PIXELS"], ["CADENCENO", "TIME", "QUALITY"])
    index = {}
    for i, item in enumerate(pixels):
        if item["CADENCENO"] in index:
            raise CaseError("Duplicate pixel cadence.")
        index[item["CADENCENO"]] = (i, item)
    issues = []
    for row in light:
        key = row["CADENCENO"]
        pair = index.pop(key, None)
        if pair is None:
            issues.append({"cadence": key, "reason": "missing pixel"})
            continue
        row["pixel_row"], pixel = pair
        a, b = row["TIME"], pixel["TIME"]
        if a != b and not (a != a and b != b):
            issues.append({"cadence": key, "reason": "time mismatch"})
        if row["QUALITY"] != pixel["QUALITY"]:
            issues.append({"cadence": key, "reason": "quality mismatch"})
    issues.extend({"cadence": key, "reason": "missing light curve"} for key in index)
    return {**report, "rows": len(pixels), "matched": len(pixels) - len(index), "issues": issues}


def tess(raw: bytes, flux: str, pixels: bytes | None) -> tuple[Document, list[Document], Document]:
    if flux not in ("PDCSAP_FLUX", "SAP_FLUX"):
        raise CaseError("Select PDCSAP_FLUX or SAP_FLUX.")
    with opened(raw) as (hdus, report):
        info = _spoc(hdus, "LIGHTCURVE")
        hdu = hdus["LIGHTCURVE"]
        names = ["CADENCENO", "TIME", flux, flux + "_ERR", "QUALITY", "TIMECORR"]
        data = _table(hdu, names)
        unit = hdu.columns[flux].unit
        if not unit or hdu.columns[flux + "_ERR"].unit != unit:
            raise CaseError("Incompatible flux and uncertainty units.")
        report["identity"] = info
        report["header"] = {
            k: hdu.header.get(k)
            for k in (
                "TIMEREF",
                "TIMESYS",
                "BJDREFI",
                "BJDREFF",
                "TIMEUNIT",
                "TIMEPIXR",
                "DEADC",
                "EXPOSURE",
            )
        }
    if pixels is not None:
        report["pixels"] = _pair(data, info, pixels)
    seconds = round(info["TIMEDEL"] * 86400, 9)
    mapping = {
        "target": f"TIC:{info['TICID']}",
        "observation": f"TESS sector {info['SECTOR']}",
        "product": "SPOC LIGHTCURVE",
        "release": str(info["DATA_REL"]),
        "release_notes": info["PROCVER"]
        + " https://heasarc.gsfc.nasa.gov/docs/tess/data_release_notes.html",
        "kind": "flux",
        "unit": unit,
        "clock": "BTJD_TDB",
        "stamp": "middle",
        "cadence_s": seconds,
        "exposure_s": seconds,
        "columns": {
            "time": "TIME",
            "flux": flux,
            "error": flux + "_ERR",
            "cadence": "CADENCENO",
            "quality": "QUALITY",
        },
    }
    return mapping, data, report


def mapped(
    raw: bytes, extension: str, columns: Document, unit: str, clock: str, stamp: str
) -> tuple[list[Document], Document]:
    with opened(raw) as (hdus, report):
        hdu = _extension(hdus, extension)
        data = _table(hdu, list(columns.values()))
        for key, expected in [("time", "d"), ("flux", unit), ("error", unit), ("exposure", "s")]:
            if key in columns and hdu.columns[columns[key]].unit not in (None, "", expected):
                raise CaseError(f"Mapping contradicts FITS units for {key}.")
        t = hdu.header
        if clock != "unknown":
            ref = 2457000 if clock == "BTJD_TDB" else 0
            bary = clock.endswith("_TDB")
            if (
                t.get("TIMEOFFS", 0) != 0
                or t.get("BJDREF", ref) != ref
                or t.get("TREFPOS", "BARYCENTER" if bary else "TOPOCENTER")
                != ("BARYCENTER" if bary else "TOPOCENTER")
                or t.get("TIMEUNIT", "d") != "d"
                or t.get("TIMEZERO", 0) != 0
                or t.get("TIMESYS", "TDB" if bary else "UTC") != ("TDB" if bary else "UTC")
                or t.get("TIMEPIXR", {"middle": 0.5, "start": 0, "end": 1}[stamp])
                != {"middle": 0.5, "start": 0, "end": 1}[stamp]
                or t.get("BJDREFI", ref) != ref
                or t.get("BJDREFF", 0) != 0
                or (
                    t.get("TIMEREF") is not None
                    and t["TIMEREF"]
                    not in (("SOLARSYSTEM", "BARYCENTER") if bary else ("TOPOCENTER", "LOCAL"))
                )
                or any(
                    k in t for k in ("MJDREF", "MJDREFI", "MJDREFF", "JDREF", "JDREFI", "JDREFF")
                )
            ):
                raise CaseError("Mapping contradicts or cannot resolve the FITS clock.")
        return data, report
