"""Measure SAP and PDCSAP on exactly the same native exposures."""

from decimal import Context, localcontext
from pathlib import Path

from .evidence import CaseError, Document, Observation, number
from .fits_source import opened
from .ingestion import ingest
from .linked import Clock, _measure, _place
from .survey_inventory import read_fits


def _series(raw: bytes, column: str) -> tuple[Observation, Document]:
    result = ingest(raw, flux=column)
    if result.prepared is None:
        raise CaseError(column + " unavailable: " + ", ".join(result.report["blockers"]))
    return Observation.parse(result.prepared), result.report


def _pair(sap: Observation, pdc: Observation) -> tuple[Document, Document]:
    if sap.samples.keys() != pdc.samples.keys():
        raise CaseError("Cadence sets do not match.")
    for key in (
        "target",
        "observation",
        "release",
        "product",
        "reference_jd",
        "time_scale",
        "source_sha256",
        "flux_unit",
    ):
        if sap.metadata[key] != pdc.metadata[key]:
            raise CaseError("Mismatched paired product metadata.")
    mask: Document = {}
    counts = dict(timed=0, flagged=0, missing_sap=0, missing_pdc=0, common=0)
    for cadence, a in sap.samples.items():
        b = pdc.samples[cadence]
        if (a.time, a.quality) != (b.time, b.quality):
            raise CaseError("Paired clock or quality disagreement.")
        counts["timed"] += int(a.time is not None)
        counts["flagged"] += int(a.quality != 0)
        counts["missing_sap"] += int(a.flux is None)
        counts["missing_pdc"] += int(b.flux is None)
        if a.flux is None or b.flux is None:
            mask[str(cadence)] = "Incomplete pair"
        elif a.time is not None and not a.quality:
            counts["common"] += 1
    return mask, counts


def _loss_state(a: float | None, b: float | None, threshold: float) -> str:
    if a is None or b is None:
        return "unsupported"
    if a >= threshold:
        return "both" if b >= threshold else "SAP only"
    return "PDCSAP only" if b >= threshold else "neither"


def compare_flux(path: Path, clock: Clock, threshold: float) -> Document:
    if number(threshold, "threshold") < 0:
        raise CaseError("Use a nonnegative ppm threshold.")
    raw = read_fits(path)
    sap, report = _series(raw, "SAP_FLUX")
    pdc, _ = _series(raw, "PDCSAP_FLUX")
    mask, counts = _pair(sap, pdc)
    with opened(raw) as (hdus, _audit):
        header = hdus["LIGHTCURVE"].header
        simulated = hdus[0].header.get("SIMDATA") is True
        history = {k: header.get(k) for k in ("PDCMETHD", "CROWDSAP", "FLFRCSAP", "PDCVAR")}
    results = []
    with localcontext(Context(prec=60)):
        left, events = _place(sap, mask, clock)
        right, other = _place(pdc, mask, clock)
        for a, b in zip(events, other, strict=True):
            _measure(sap, mask, clock, a, left)
            _measure(pdc, mask, clock, b, right)
            if a["counts"] != b["counts"]:
                raise CaseError("Paired event support mismatch.")
            rows = []
            for i in a.pop("indices"):
                x, y = left[i], right[i]
                rows.append(
                    dict(
                        cadence=x["cadence"],
                        time=x["time"],
                        hours=x["hours"],
                        row=x["row"],
                        quality=x["quality"],
                        offset=x["offset"],
                        band=x["band"],
                        sap=x["flux"],
                        pdc=y["flux"],
                        sap_ppm=x.get("relative"),
                        pdc_ppm=y.get("relative"),
                    )
                )
            b.pop("indices")
            first, second = a.get("loss"), b.get("loss")
            state = _loss_state(first, second, threshold)
            diff = None if first is None or second is None else second - first
            results.append(
                dict(
                    cycle=a["cycle"],
                    center=a["center"],
                    sap=a,
                    pdc=b,
                    state=state,
                    delta_ppm=diff,
                    rows=rows,
                )
            )
    return dict(
        source_sha256=report["source_sha256"],
        notices=report["notices"],
        identity=report["fits"]["identity"],
        corrections=history,
        unit=sap.metadata["flux_unit"],
        period=clock.period,
        epoch=clock.epoch,
        duration=clock.duration,
        minimum=clock.minimum,
        threshold=threshold,
        simulated=simulated,
        counts=counts,
        events=results,
    )
