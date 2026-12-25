"""Enforce observation availability and disjoint ancestry before any scoring."""

import re
from pathlib import Path

from .evidence import CaseError, Document, decode, digest, fields, integer, read_input, text
from .job_plan import fingerprint
from .pixel_inputs import bounded
from .reference import day, identifier, rows, star

SOURCES = ("pixels", "repeat", "resolved")
LABELS = ("positive", "negative", "ambiguous")
ATTRS = ("sector", "detector", "product", "stellar")
EXTRA = {
    "pixels": {"x", "y", "sx", "sy", "rho"},
    "repeat": {"depth_ppm", "error_ppm"},
    "resolved": {"contrast_sigma"},
}


def key(value: str) -> str:
    return value.strip().casefold()


def roots(value: object) -> list[str]:
    ids = [identifier(x).casefold() for x in rows(value, "acquisition identifiers")]
    if not 1 <= len(ids) <= 8 or len(set(ids)) != len(ids):
        raise CaseError("List one to eight distinct raw acquisition identifiers.")
    return sorted(ids)


def measurement(kind: str, value: object, cutoff: str) -> Document:
    core = {"observed", "available", "roots"}
    r = fields(
        value,
        core
        | (
            {
                "loss_ppm",
                "noise_ppm",
                "cadence",
                "hours",
                "period_days",
                "magnitude",
                "contamination",
            }
            if kind == "flux"
            else EXTRA[kind]
        ),
    )
    if not day(r["observed"]) <= day(r["available"]) <= cutoff:
        raise CaseError("An observation or its release falls outside the cutoff.")
    r["roots"] = roots(r["roots"])

    def check(name: str, low: float, high: float) -> float:
        x = bounded(r[name], name, low, high)
        r[name] = x
        return x

    if kind == "flux":
        loss = rows(r["loss_ppm"], "binned flux losses")
        if len(loss) != 31:
            raise CaseError("Provide exactly 31 time bins.")
        r["loss_ppm"] = [None if v is None else bounded(v, "loss in ppm", -1e6, 1e6) for v in loss]
        check("magnitude", -10, 35)
        check("contamination", 0, 1)
        check("noise_ppm", 0.001, 1e6)
        check("cadence", 1, 86400)
        if check("hours", 0.005, 240) * 3 >= check("period_days", 0.005, 1e5) * 24:
            raise CaseError("Use a period longer than the profile span.")
    elif kind == "pixels":
        for name in ("x", "y"):
            check(name, -1000, 1000)
        for name in ("sx", "sy"):
            check(name, 1e-5, 1000)
        check("rho", -0.999, 0.999)
    elif kind == "repeat":
        check("depth_ppm", -1e6, 1e6)
        check("error_ppm", 0.001, 1e6)
    else:
        check("contrast_sigma", -1e5, 1e5)
    return r


def snapshot(path: Path) -> Document:
    blob = read_input(path)
    study = fields(decode(blob), {"cutoff", "task", "catalogue", "seed", "records"})
    cutoff = day(study["cutoff"])
    integer(study["seed"], "seed", 0, 2**32 - 1)
    text(study["task"], "binary question", 150)
    catalog = fields(study["catalogue"], {"kind", "release", "available", "file", "sha256", "gaps"})
    if catalog["kind"] not in ("simulation", "snapshot", "partial"):
        raise CaseError("Choose simulation, snapshot or partial reconstruction.")
    gaps = rows(catalog["gaps"], "reconstruction gaps")
    if len(gaps) > 12 or bool(gaps) != (catalog["kind"] == "partial"):
        raise CaseError("List reconstruction gaps only for a partial replay.")
    for gap in gaps:
        text(gap, "missing evidence", 180)
    text(catalog["release"], "catalogue release", 120)
    ref = catalog["sha256"]
    if not isinstance(ref, str) or not re.fullmatch("[0-9a-f]{64}", ref):
        raise CaseError("Supply the catalogue SHA-256.")
    filename = identifier(catalog["file"])
    asset = path.parent / filename
    if ":" in filename or asset.is_symlink() or digest(read_input(asset)) != ref:
        raise CaseError("Catalogue snapshot is missing or changed.")
    if day(catalog["available"]) > cutoff:
        raise CaseError("The catalogue release follows the cutoff.")
    records = rows(study["records"], "systems")
    if not 1 <= len(records) <= 1200:
        raise CaseError("Use one to 1200 distinct systems.")
    seen: set[str] = set()
    dimensions: dict[str, set[str]] = {k: set() for k in ATTRS}
    queries = 0
    for item in records:
        row = fields(item, {"id", "group", "target", "links", "label", "flux", *SOURCES, *ATTRS})
        rid = identifier(row["id"])
        row["target"] = star(row["target"])
        linked = [star(x) for x in rows(row["links"], "aliases and neighbours")]
        if len(linked) > 48:
            raise CaseError("Too many aliases. Merge related observations upstream.")
        row["links"] = linked
        for k in ATTRS:
            dimensions[k].add(text(row[k], k, 48))
            if len(dimensions[k]) > 64:
                raise CaseError("Limit each observing dimension to 64 levels.")
        tokens = {"system/" + key(star(x)) for x in [rid, row["group"], row["target"], *linked]}
        flux = measurement("flux", row["flux"], cutoff)
        assets = set(flux["roots"])
        for name in SOURCES:
            if row[name] is not None:
                a = measurement(name, row[name], cutoff)
                if name != "pixels" and assets.intersection(a["roots"]):
                    raise CaseError("An added observation must have independent acquisition roots.")
                assets.update(a["roots"])
        tokens.update("root/" + x for x in assets)
        profile = [None if v is None else round(v, 6) + 0.0 for v in flux["loss_ppm"]]
        if any(v is not None for v in profile):
            tokens.add("profile/" + fingerprint(profile))
        valid = [v for v in flux["loss_ppm"] if v is not None]
        if len(valid) >= 12 and max(valid) > min(valid):
            lo, span = min(valid), max(valid) - min(valid)
            shape = [None if v is None else round((v - lo) / span, 8) for v in flux["loss_ppm"]]
            tokens.add("shape/" + fingerprint(shape))
        if seen.intersection(tokens):
            raise CaseError("Repeated system, alias, signal, acquisition or copied profile.")
        seen.update(tokens)
        if row["label"] is None:
            queries += 1
        else:
            label = fields(row["label"], {"value", "available"})
            if label["value"] not in LABELS or day(label["available"]) > cutoff:
                raise CaseError("Use only reference dispositions known by the cutoff.")
    if not 1 <= queries <= 400:
        raise CaseError("Use one to 400 unlabelled query systems.")
    study["snapshot"] = digest(blob)
    return study


def outcomes(path: Path, record: Document) -> Document:
    raw = read_input(path)
    doc = fields(decode(raw), {"snapshot", "as_of", "outcomes"})
    date = day(doc["as_of"])
    if doc["snapshot"] != record["snapshot"] or date <= record["cutoff"]:
        raise CaseError("Use the matching snapshot and a later reveal date.")
    valid = {r["id"] for r in record["cases"]}
    occupied = set(record["roots"])
    seen: set[str] = set()
    proxies: set[str] = set()
    entries: Document = {}
    for item in rows(doc["outcomes"], "subsequent outcomes"):
        r = fields(item, {"id", "label", "available", "roots", "basis", "source"})
        rid = identifier(r["id"])
        if rid not in valid or rid in entries:
            raise CaseError("Unknown or repeated outcome ID.")
        if not record["cutoff"] < day(r["available"]) <= date:
            raise CaseError("Outcome must follow the cutoff and precede or equal the reveal date.")
        if r["label"] not in LABELS or r["basis"] not in ("independent", "proxy"):
            raise CaseError("Check outcome label and adjudication basis.")
        text(r["source"], "adjudication source", 120)
        ids = roots(r["roots"])
        r["roots"] = ids
        if r["basis"] == "independent":
            if any(fingerprint(x) in occupied or x in proxies or x in seen for x in ids):
                raise CaseError("Independent adjudication shares raw evidence.")
            seen.update(ids)
        else:
            if seen.intersection(ids):
                raise CaseError("Independent adjudication shares raw evidence.")
            proxies.update(ids)
        entries[rid] = r
    return dict(as_of=date, by_id=entries, digest=digest(raw))
