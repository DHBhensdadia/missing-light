"""Keep stellar solutions intact and gate validation products before file access."""

import math
import re
from pathlib import Path
from xml.etree import ElementTree as ET

from .evidence import (
    CaseError,
    Document,
    decode,
    digest,
    fields,
    integer,
    number,
    read_input,
    read_regular,
    text,
)

UNITS = {
    "radius": "R_sun",
    "mass": "M_sun",
    "temperature": "K",
    "density": "rho_sun",
    "luminosity": "L_sun",
}


def _estimate(value: object) -> Document:
    data = fields(value, {"value", "minus", "plus"})
    center = number(data["value"], "estimate")
    if not 1e-12 <= center <= 1e12:
        raise CaseError("Expected a positive stellar estimate.")
    out: Document = {"value": center, "low": None, "high": None}
    for key, direction, bound in (("minus", -1, "low"), ("plus", 1, "high")):
        if data[key] is not None:
            error = number(data[key], key)
            end = center + direction * error
            if error < 0 or not 1e-12 <= end <= 1e12:
                raise CaseError("Invalid stellar uncertainty.")
            out[bound] = end
    return out


def _derived(values: Document) -> Document:
    # Monotone envelopes over the supplied bounds, without a covariance assumption.
    result: Document = {}
    radius = values["radius"]
    if radius is None:
        return result
    for name, argument in (("density", "mass"), ("luminosity", "temperature")):
        quantity = values[argument]
        if quantity is None:
            continue
        bounds: Document = {}
        for end, opposite in (("value", "value"), ("low", "high"), ("high", "low")):
            x = quantity[end]
            r = radius[opposite if name == "density" else end]
            if x is None or r is None:
                bounds[end] = None
                continue
            y = x / r**3 if name == "density" else r**2 * (x / 5772) ** 4
            if not math.isfinite(y) or y <= 0:
                raise CaseError("Unrepresentable stellar calculation.")
            bounds[end] = y
        result[name] = bounds
    return result


def stellar_profile(path: Path, tic: int, solution: str) -> Document:
    raw = read_input(path)
    data = fields(decode(raw), {"tic", "solutions"})
    if integer(data["tic"], "TIC", 1) != integer(tic, "TIC", 1):
        raise CaseError("Catalogue target mismatch.")
    records = data["solutions"]
    if not isinstance(records, list) or not 1 <= len(records) <= 128:
        raise CaseError("Supply 1 to 128 source solutions.")
    models: dict[str, Document] = {}
    for item in records:
        entry = fields(item, {"id", "reference", "estimates"})
        key = text(entry["id"], "solution")
        estimates = entry["estimates"]
        if key in models or not isinstance(estimates, dict) or not estimates.keys() <= UNITS.keys():
            raise CaseError("Duplicate solution or unknown stellar field.")
        values = {k: None if estimates.get(k) is None else _estimate(estimates[k]) for k in UNITS}
        models[key] = dict(
            reference=text(entry["reference"], "source", 1024),
            reported=values,
            derived=_derived(values),
            missing=[k for k, v in values.items() if v is None],
        )
    if solution not in models:
        raise CaseError("Select a solution ID from this target.")
    active = models[solution]["reported"]
    comparisons: Document = {}
    for name, model in models.items():
        if name == solution:
            continue
        diffs: Document = {}
        for field, x in active.items():
            y = model["reported"][field]
            if x is None or y is None:
                continue
            disjoint = None
            if None not in (x["low"], x["high"], y["low"], y["high"]):
                disjoint = x["high"] < y["low"] or y["high"] < x["low"]
            diffs[field] = dict(other_minus_selected=y["value"] - x["value"], disjoint=disjoint)
        comparisons[name] = diffs
    return dict(
        tic=tic,
        sha256=digest(raw),
        selected=solution,
        solutions=models,
        units=UNITS,
        comparisons=comparisons,
    )


DV = "{http://www.nasa.gov/2018/TESS/DV}"
RUN = re.compile(r"(tess\d{13}-s(\d{4})-s(\d{4})-(\d{16}))-(\d{5})_dvr\.xml")
PARAMETERS = {"transitEpochBtjd", "orbitalPeriodDays", "transitDurationHours", "transitDepthPpm"}


def _pdf(path: Path) -> Document:
    if not path.exists():
        return dict(status="missing", name=path.name)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 64 * 1024 * 1024:
        return dict(status="invalid", name=path.name)
    body = read_regular(path, 64 * 1024 * 1024)
    if not body.startswith(b"%PDF-") or b"%%EOF" not in body[-1024:]:
        return dict(status="invalid", name=path.name)
    return dict(status="present", name=path.name, sha256=digest(body))


def _signal(node: ET.Element, ordinal: int) -> Document:
    candidates = node.findall(DV + "planetCandidate")
    if len(candidates) != 1 or int(candidates[0].attrib["planetNumber"]) != ordinal:
        raise CaseError("Missing or inconsistent threshold crossing.")
    candidate = candidates[0]
    search = {
        key: candidate.get(key)
        for key in (
            "epochTjd",
            "orbitalPeriodInDays",
            "trialTransitPulseDurationInHours",
            "maxMultipleEventSigma",
            "observedTransitCount",
            "expectedTransitCount",
            "suspectedEclipsingBinary",
        )
    }
    for k in ("epochTjd", "orbitalPeriodInDays"):
        value = number(float(candidate.attrib[k]), k)
        if k == "orbitalPeriodInDays" and value <= 0:
            raise CaseError("Invalid search period.")
    results: Document = dict(search=search, fit=None)
    fits = node.findall(DV + "allTransitsFit")
    if not fits:
        return results
    if len(fits) != 1 or int(fits[0].attrib["planetNumber"]) != ordinal:
        raise CaseError("Inconsistent all-transits fit.")
    fit = fits[0]
    parameters: Document = {}
    for p in fit.findall(DV + "modelParameters/" + DV + "modelParameter"):
        name = p.attrib["name"]
        if name not in PARAMETERS:
            continue
        if name in parameters:
            raise CaseError("Repeated validation parameter.")
        number(float(p.attrib["value"]), name)
        parameters[name] = dict(
            value=p.attrib["value"], uncertainty=p.get("uncertainty"), fitted=p.get("fitted")
        )
    results["fit"] = dict(
        parameters=parameters, converged=fit.get("fullConvergence"), snr=fit.get("modelFitSnr")
    )
    return results


def validation(path: Path, tic: int, tce: int, *, reveal: bool = False) -> Document:
    # Do not stat or inspect the product, including its filename, until explicitly revealed.
    if not reveal:
        return {"status": "withheld"}
    integer(tic, "TIC", 1)
    integer(tce, "TCE", 1, 99)
    match = RUN.fullmatch(path.name)
    if not match or int(match[4]) != tic or not 0 < int(match[2]) <= int(match[3]):
        raise CaseError("Expected the target's original SPOC DVR XML filename.")
    result: Document = dict(
        tic=tic,
        tce=tce,
        first_sector=int(match[2]),
        last_sector=int(match[3]),
        run=match[5],
        xml=path.name,
    )
    if not path.exists():
        return dict(result, status="missing_report")
    raw = read_input(path)
    try:
        xml = raw.decode("utf-8-sig")
        if "<!DOCTYPE" in xml or "<!ENTITY" in xml or "\x00" in xml:
            raise CaseError("Unsupported XML declaration.")
        root = ET.fromstring(xml)
        if root.tag != DV + "dvTargetResults" or int(root.attrib["ticId"]) != tic:
            raise CaseError("Validation target or XML namespace mismatch.")
        nodes = root.findall(DV + "planetResults")
        by_id = {int(n.attrib["planetNumber"]): n for n in nodes}
        if (
            len(by_id) != len(nodes)
            or len(nodes) != int(root.attrib["planetCandidateCount"])
            or any(k <= 0 for k in by_id)
        ):
            raise CaseError("Ambiguous or incomplete signal list.")
        result.update(sha256=digest(raw), simulated=root.get("simData"), signals=sorted(by_id))
        if tce not in by_id:
            return dict(result, status="missing_signal")
        result.update(_signal(by_id[tce], tce))
    except CaseError:
        raise
    except (ET.ParseError, ValueError, KeyError) as error:
        raise CaseError("Malformed SPOC validation XML.") from error
    result["summary"] = _pdf(path.with_name(f"{match[1]}-{tce:02d}-{match[5]}_dvs.pdf"))
    result["report"] = _pdf(path.with_suffix(".pdf"))
    result["status"] = "matched"
    return result
