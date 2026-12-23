"""Local observation import. Native evidence and analysis projections stay separate."""

import csv
import io
import math
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from . import fits_source
from .clocks import convert
from .coverage import audit
from .evidence import (
    MAX_BYTES,
    MAX_ROWS,
    CaseError,
    Document,
    Observation,
    decimal_days,
    digest,
    encode,
    integer,
    number,
    text,
)

META = ("target", "observation", "product", "release", "release_notes")
REQUIRED = {*META, "columns", "kind", "unit", "clock", "stamp", "cadence_s"}
OPTIONAL = {"reference_mag", "exposure_s", "site", "extension"}
CHANNELS = {"time", "flux", "error", "exposure", "quality", "cadence", "normalization"}


def _mapping(data: object) -> Document:
    if not isinstance(data, dict) or not REQUIRED <= data.keys() <= REQUIRED | OPTIONAL:
        raise CaseError("Check the required observation mapping fields.")
    for name in (*META, "unit", "clock", "stamp"):
        text(data[name], name, 1024 if name == "release_notes" else 256)
    if "extension" in data:
        text(data["extension"], "extension")
    if not 0 < number(data["cadence_s"], "cadence_s") <= 86400 * 365:
        raise CaseError("Expected a positive nominal cadence in seconds up to one year.")
    columns = data["columns"]
    if not isinstance(columns, dict) or not {"time", "flux"} <= columns.keys() <= CHANNELS:
        raise CaseError("Map time and flux plus supported optional channels.")
    names = [text(n, "column") for n in columns.values()]
    if len(set(names)) != len(names):
        raise CaseError("Each mapped column must be distinct.")
    if ("exposure" in columns) == ("exposure_s" in data):
        raise CaseError("Provide an exposure column or one exposure_s value.")
    if "exposure_s" in data and not 0 < number(data["exposure_s"], "exposure_s") <= 31536000:
        raise CaseError("Exposure length must be positive.")
    if data["kind"] == "magnitude":
        if data["unit"] != "mag" or "reference_mag" not in data:
            raise CaseError("Magnitude input requires mag units and reference_mag.")
        number(data["reference_mag"], "reference_mag")
    elif data["kind"] != "flux" or "reference_mag" in data or "mag" in data["unit"].lower():
        raise CaseError("Declare linear flux or magnitude with consistent units.")
    return data


def _csv(raw: bytes, names: list[str]) -> list[Document]:
    if len(raw) > MAX_BYTES:
        raise CaseError("CSV exceeds 8 MiB.")
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        header = next(reader, [])
        if len(set(header)) != len(header) or not set(names) <= set(header):
            raise CaseError("Missing or duplicate CSV column.")
        indices = [header.index(n) for n in names]
        result = []
        for i, row in enumerate(reader):
            if i >= MAX_ROWS or len(row) != len(header):
                raise CaseError(f"Unexpected CSV row length or too many rows at index {i}.")
            result.append({name: row[j] for name, j in zip(names, indices, strict=True)})
        if not result:
            raise CaseError("Expected at least one observation.")
        return result
    except (UnicodeError, csv.Error) as error:
        raise CaseError("Invalid UTF-8 CSV.") from error


def _index(value: object, name: str) -> int:
    if isinstance(value, str) and re.fullmatch("[0-9]{1,19}", value.strip()):
        value = int(value)
    return integer(value, name)


def _numeric(value: object) -> float | None:
    if value is None or str(value).strip().lower() in ("", "nan", "null", "na"):
        return None
    try:
        v = float(str(value))
    except (ValueError, OverflowError) as error:
        raise CaseError("Invalid numeric cell. Use an empty value for missing data.") from error
    return number(v, "cell")


def _sample(index: int, raw: Document, m: Document, tess: bool) -> Document:
    col = m["columns"]
    native = {k: raw[v] for k, v in col.items()}
    when = native["time"]
    time = None
    if _numeric(when) is not None:
        token = format(Decimal(str(when)), "f") if isinstance(when, float) else str(when).strip()
        time = decimal_days(token, "time")
    flux = _numeric(native["flux"])
    sigma = _numeric(native.get("error"))
    width = _numeric(native.get("exposure", m.get("exposure_s")))
    issues = []
    if width is None or not 0 < width <= 31536000:
        width = None
        issues.append("invalid exposure")
    if "error" in col and flux is not None and (sigma is None or sigma <= 0):
        issues.append("invalid uncertainty")
    if m["kind"] == "magnitude" and flux is not None:
        try:
            flux = 10 ** (-0.4 * (flux - m["reference_mag"]))
        except OverflowError as error:
            raise CaseError("Magnitude ratio overflow. Check reference_mag.") from error
        if not math.isfinite(flux) or flux <= 0:
            raise CaseError("Magnitude ratio outside usable range.")
        if sigma is not None:
            sigma = number(math.log(10) * 0.4 * flux * sigma, "propagated uncertainty")
    normalized = text(str(native.get("normalization", m["unit"])), "normalization")
    sample = {
        "row": index,
        "cadence": _index(native.get("cadence", index), "cadence"),
        "native_time": time,
        "time": None,
        "flux": flux,
        "error": sigma,
        "exposure_s": width,
        "quality": _index(native.get("quality", 0), "quality"),
        "normalization": normalized,
        "issues": issues,
        "native": {k: str(v) for k, v in native.items()},
    }
    if tess:
        sample.update(pixel_row=raw.get("pixel_row"), timecorr_days=_numeric(raw["TIMECORR"]))
    return sample


@dataclass(frozen=True)
class ImportResult:
    report: Document
    prepared: bytes | None

    def save(self, directory: Path, raw: bytes, pixels: bytes | None = None) -> None:
        """Create a fresh bundle. The report is the last file written."""
        if (
            digest(raw) != self.report["source_sha256"]
            or (digest(pixels) if pixels is not None else None) != self.report["pixel_sha256"]
        ):
            raise CaseError("Original input changed since inspection.")
        if directory.exists():
            raise CaseError("Choose a new directory. Previous imports remain intact.")
        directory.mkdir(mode=0o700)
        (directory / self.report["source_file"]).write_bytes(raw)
        if pixels is not None:
            (directory / "pixels.fits").write_bytes(pixels)
        if "identity" not in self.report["fits"]:
            (directory / "mapping.json").write_text(
                encode(self.report["mapping"]), encoding="utf-8"
            )
        if self.prepared is not None:
            (directory / "table.json").write_bytes(self.prepared)
        (directory / "audit.json").write_text(encode(self.report), encoding="utf-8")


def ingest(
    raw: bytes,
    *,
    mapping: object = None,
    flux: str = "PDCSAP_FLUX",
    pixels: bytes | None = None,
    exclude: dict[int, str] | None = None,
    reorder: bool = False,
    events: list[Document] | None = None,
) -> ImportResult:
    tess = mapping is None
    fits: Document = {}
    if tess:
        mapping, data, fits = fits_source.tess(raw, flux, pixels)
        m = _mapping(mapping)
    else:
        m = _mapping(mapping)
        if pixels is not None:
            raise CaseError("Only native TESS light curves support paired pixel files.")
        if "extension" in m:
            data, fits = fits_source.mapped(
                raw, m["extension"], m["columns"], m["unit"], m["clock"], m["stamp"]
            )
        else:
            data = _csv(raw, list(m["columns"].values()))
    rows = [_sample(i, r, m, tess) for i, r in enumerate(data)]
    clock = convert(rows, m["clock"], m["stamp"], m.get("site"))
    support, selected = audit(
        rows,
        m["cadence_s"],
        tess,
        exclude or {},
        reorder,
        [] if events is None else events,
        "cadence" in m["columns"],
    )
    blockers = []
    notices = []
    if clock["output"] is None:
        blockers.append("unresolved time standard or observer")
    for label, product in (("source", fits), ("pixels", fits.get("pixels", {}))):
        for check in product.get("checks", []):
            status = check["status"]
            if status == "invalid":
                blockers.append(f"invalid FITS checksum in {label} {check['hdu']}")
            elif status != "verified":
                notices.append(f"{label} {check['hdu']} checksum {status}")
    if fits.get("pixels", {}).get("issues"):
        blockers.append("unreconciled pixel counterparts")
    view = support["selected"]
    if view["duplicates"]:
        blockers.append("duplicate cadences or times")
    if view["reversals"] or view["out_of_order"]:
        blockers.append("reversed time or cadence")
    if len(view["normalizations"]) > 1:
        blockers.append("mixed normalizations")
    if not support["usable"]:
        blockers.append("no usable measurements")
    if any(s["issues"] for s in selected):
        blockers.append("invalid uncertainties or exposures")
    if view["interval_changes"]:
        notices.append("unexpected cadence changes")
    if "cadence" not in m["columns"]:
        notices.append("row ordinals only, unrecorded intervals cannot be counted")
    fingerprint = digest(raw)
    prepared = None
    if not blockers:
        table = {k: m[k] for k in META}
        table.update(
            source_sha256=fingerprint,
            time_scale="TDB",
            reference_jd="2457000",
            flux_column=m["columns"]["flux"],
            flux_unit="relative" if m["kind"] == "magnitude" else m["unit"],
            samples=[
                {k: s[k] for k in ("row", "cadence", "time", "flux", "quality")} for s in selected
            ],
        )
        prepared = encode(table).encode()
        Observation.parse(prepared)
    report = {
        "schema": 1,
        "source_sha256": fingerprint,
        "source_file": "source.fits" if fits else "source.csv",
        "pixel_sha256": digest(pixels) if pixels is not None else None,
        "prepared_sha256": digest(prepared) if prepared is not None else None,
        "mapping": m,
        "clock": clock,
        "fits": fits,
        "coverage": support,
        "rows": rows,
        "blockers": blockers,
        "notices": notices,
    }
    return ImportResult(report, prepared)
