"""Self-contained VOTable TABLEDATA for independent astronomy readers."""

from collections.abc import Iterable
from pathlib import Path
from xml.sax.saxutils import escape

from .evidence import Document, Observation
from .survey_signals import release

type Field = tuple[str, str, str, str]
SCALE = "10**-6"
SIGNAL: Field = ("signal_id", "unicodeChar", "", "Stable investigator signal key")
TARGET: Field = ("target", "unicodeChar", "", "Target identifier including catalogue namespace")


def votable(title: str, columns: list[Field], records: Iterable[tuple[object, ...]]) -> bytes:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<VOTABLE xmlns="http://www.ivoa.net/xml/VOTable/v1.3" version="1.4">',
        '<RESOURCE type="results"><TABLE>',
        f"<DESCRIPTION>{escape(title)}</DESCRIPTION>",
    ]
    for name, kind, unit, meaning in columns:
        attrs = ' arraysize="*"' if kind == "unicodeChar" else ""
        if unit:
            attrs += f' unit="{unit}"'
        lines.append(
            f'<FIELD name="{name}" datatype="{kind}"{attrs}>'
            f"<DESCRIPTION>{escape(meaning)}</DESCRIPTION></FIELD>"
        )
    lines.append("<DATA><TABLEDATA>")
    for row in records:
        cells = []
        for value, field in zip(row, columns, strict=True):
            if value is None:
                cells.append("<TD/>")
            else:
                value_text = str(value)
                if field[1] == "boolean":
                    value_text = "1" if value else "0"
                cells.append("<TD>" + escape(value_text) + "</TD>")
        lines.append("<TR>" + "".join(cells) + "</TR>")
    lines.append("</TABLEDATA></DATA></TABLE></RESOURCE></VOTABLE>")
    return ("\n".join(lines) + "\n").encode()


def samples(signal: str, fit: Document, spec: Document, inputs: list[bytes]) -> bytes:
    columns = [
        SIGNAL,
        TARGET,
        ("visit", "int", "", "Zero-based spec source index"),
        ("observation", "unicodeChar", "", "Input observation identifier"),
        ("source_sha256", "unicodeChar", "", "Prepared table SHA-256"),
        ("source_row", "long", "", "Input row number"),
        ("cadence", "long", "", "Native cadence within observation"),
        ("ref_jd_tdb", "unicodeChar", "", "Exact reference JD TDB in days"),
        ("offset_text", "unicodeChar", "", "Exact decimal day offset from ref_jd_tdb"),
        ("offset", "double", "d", "Day offset from ref_jd_tdb in TDB"),
        ("exposure", "double", "s", "Integration length"),
        ("raw_flux", "double", "", "Native measurement in the companion flux_unit"),
        ("flux_unit", "unicodeChar", "", "As supplied by preparer"),
        ("sigma_ppm", "double", SCALE, "Supplied normalized flux uncertainty in ppm"),
        ("quality", "long", "", "Original quality bits"),
        ("masked", "boolean", "", "Explicitly masked by investigator"),
        ("retained", "boolean", "", "Eligible for modeling after preprocessing"),
        ("relative_ppm", "double", SCALE, "Flux relative to the usable visit median in ppm"),
    ]
    used = {(r["sector"], int(r["cadence"])): r["ppm"] for r in fit["rows"]}

    def records() -> Iterable[tuple[object, ...]]:
        for idx, raw in enumerate(inputs):
            obs = Observation.parse(raw)
            m = obs.metadata
            settings = spec["sources"][idx]
            mask = set(settings["mask"])
            errors = settings["uncertainty_ppm"]
            for j, r in enumerate(obs.samples.values()):
                key = idx, r.cadence
                yield (
                    signal,
                    fit["target"],
                    idx,
                    m["observation"],
                    obs.fingerprint,
                    r.row,
                    r.cadence,
                    m["reference_jd"],
                    r.time,
                    r.time,
                    settings["exposure_s"],
                    r.flux,
                    m["flux_unit"],
                    errors[j] if isinstance(errors, list) else errors,
                    r.quality,
                    r.cadence in mask,
                    key in used,
                    used.get(key),
                )

    return votable(
        "Input exposures in source order. Empty numeric cells are missing.", columns, records()
    )


def events(signal: str, fit: Document) -> bytes:
    columns = [
        SIGNAL,
        TARGET,
        ("cycle", "long", "", "Trial cycle number"),
        ("status", "unicodeChar", "", "Fit disposition"),
        ("trial_jd_tdb", "unicodeChar", "", "Predicted centre as exact JD TDB text"),
        ("mid_jd_tdb", "unicodeChar", "", "Measured centre as exact JD TDB text"),
        ("mid_error", "double", "d", "Conditional standard error"),
        ("depth_ppm", "double", SCALE, "Positive fitted input loss in ppm"),
        ("error_ppm", "double", SCALE, "Conditional input depth error in ppm"),
        ("duration", "double", "h", "First to last contact"),
        ("duration_error", "double", "h", "Propagated contact error"),
        ("snr", "double", "", "Conditional depth divided by error"),
    ]

    def records() -> Iterable[tuple[object, ...]]:
        for r in fit["events"]:
            t = r["timing"] or {}
            dep = (r["depth"] or {}).get("input", {})
            length = (r["contacts"] or {}).get("total", {})
            yield (
                signal,
                fit["target"],
                r["cycle"],
                r["status"],
                r["expected"],
                t.get("jd"),
                t.get("sigma_days"),
                dep.get("ppm"),
                dep.get("error_ppm"),
                length.get("hours"),
                length.get("error_h"),
                r.get("snr"),
            )

    return votable("Conditional measurements. Missing estimates are not zero.", columns, records())


def survey(path: Path) -> bytes:
    study = release(path)
    columns = [
        SIGNAL,
        TARGET,
        ("host", "unicodeChar", "", "Proposed host for catalogue joins"),
        ("sector", "unicodeChar", "", "Sector label"),
        ("product", "unicodeChar", "", "Photometry source"),
        ("period", "double", "d", "Supplied period"),
        ("duration", "double", "h", "Supplied duration"),
        ("noise_ppm", "double", SCALE, "Per-bin noise in ppm"),
        ("host_fraction", "double", "", "Fraction of light if available"),
        ("control", "boolean", "", "Reserved control"),
        ("release_sha256", "unicodeChar", "", "Fingerprint of supplied survey"),
    ]
    return votable(
        f"Private survey index. {study['name']} · {study['date']} · {study['kind']}",
        columns,
        (
            (
                r["id"],
                r["target"],
                r["catalogue"]["host"],
                r["sector"],
                r["product"],
                r["flux"]["period_days"],
                r["flux"]["hours"],
                r["flux"]["noise_ppm"],
                r["catalogue"]["fraction"],
                r["control"],
                study["sha256"],
            )
            for r in study["records"]
        ),
    )
