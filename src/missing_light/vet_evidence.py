"""Conditional comparisons, with a test that could change each interpretation."""

import math
from pathlib import Path

import numpy as np

from .evidence import CaseError, Document
from .periodic_inputs import Data
from .physical_cli import analyze as physical
from .physical_orbit import R_EARTH, R_SUN

# Discovery intervals, not ranges for an entire population.
REFERENCES = [
    ("Giant planet", "TrES-1", 1.04, 1.26, 7.1492e7),
    ("Brown dwarf", "TOI-4776 b", 0.975, 1.066, 7.1492e7),
    ("Low-mass star", "OGLE-TR-122 b", 0.107, 0.144, R_SUN),
]


def sizes(
    data: Data, path: Path, clock: list[str], assumptions: Path | None, origin: str
) -> Document:
    refs = [
        dict(kind=kind, name=name, earth=[lo * r / R_EARTH, hi * r / R_EARTH])
        for kind, name, lo, hi, r in REFERENCES
    ]
    out: Document = dict(references=refs, hosts=[], mass=None, status="host assumptions missing")
    if assumptions is None:
        return out
    result = physical(path, clock, assumptions, origin)
    if result["specification"] != data.spec or result["sectors"] != data.sectors:
        raise CaseError("Prepared data changed during the physical fit.")
    config = result["assumptions"]
    out.update(status=result["status"], sha256=config["sha256"], band=config["band"])
    for case in config["hosts"]:
        for fit in case["fits"]:
            r = fit["orbit"].get("radius_earth")
            overlap = [
                ref["kind"]
                for ref in refs
                if r and ref["earth"][0] <= r[-1] and ref["earth"][1] >= r[0]
            ]
            out["hosts"].append(
                dict(
                    name=case["name"],
                    star=case["star"],
                    prior=fit["prior"],
                    sensitive=case["prior_sensitive"],
                    fraction=case["fraction"],
                    radius_earth=r,
                    k=fit["intervals"]["k"],
                    overlap=overlap if r else None,
                    warnings=fit["warnings"] + fit["orbit"]["warnings"],
                )
            )
        if not case["fits"]:
            out["hosts"].append(
                dict(
                    name=case["name"],
                    fraction=case["fraction"],
                    prior=None,
                    radius_earth=None,
                    overlap=None,
                    warnings=["No supported physical fit."],
                )
            )
    return out


def evolution(visits: list[Document]) -> Document | None:
    if len(visits) < 5 or visits[0]["rotation_phase"] is None:
        return None
    angle = math.tau * np.array([v["rotation_phase"] for v in visits])
    x = np.column_stack((np.ones(len(angle)), np.cos(angle), np.sin(angle)))
    w = 1 / np.array([v["sigma"] for v in visits])
    y = np.array([v["depth"] for v in visits])
    fit, _, rank, _ = np.linalg.lstsq(x * w[:, None], y * w, rcond=1e-5)
    if rank != 3:
        return None
    null = (y - np.average(y, weights=w * w)) * w
    residual = (y - x @ fit) * w
    return dict(
        amplitude=math.hypot(*fit[1:]),
        gain=float(null @ null - residual @ residual),
        phase=math.atan2(fit[2], fit[1]) / math.tau % 1,
    )


def explain(
    local: Document, scan: Document, variability: Document, rotation: float | None
) -> list[Document]:
    total = local["pooled"]
    z = local["parity"]["z"]
    dip = scan["secondary"]
    scores = variability["scores"]
    wave = next((v for v in variability["waves"] if v["period"] == rotation), None)
    bumps = [v for v in local["visits"] if v["bump"] is not None]
    strongest = max(bumps, key=lambda v: v["bump"], default=None)
    drops = [r for r in local["drop_visit"] if r["contrast_z"] is not None]
    dominant = max(drops, key=lambda r: r["contrast_z"], default=None)
    repeat = "Repeatability unknown."
    isolated = "Individual influence unknown."
    if dominant:
        kept = dominant["retained"]["score"]
        isolated = (
            f"Cycle {dominant['group']} has the largest signed excess "
            f"({dominant['contrast_z']:.1f} formal errors)."
        )
        repeat = f"Score without cycle {dominant['group']} is {kept:.1f}."
    alt = "Alternation unresolved."
    if z is not None:
        alt = f"Even minus odd is {z:.1f} inflated errors at twice the period."
    secondary = "No supported second dimming to compare."
    strong = False
    if dip:
        strong = dip["score"] > scan["threshold"]
        state = "above" if strong else "within"
        secondary = (
            f"Dip at phase {dip['phase']:.3f} is {state} the scan noise envelope. "
            "Hot planets can also disappear behind a star."
        )
    shape = "Contact shape unknown."
    if total and total["score"] >= 3:
        best = local["best"]
        shape = (
            f"Depth {total['depth']:.0f} ppm, flat fraction {best['flat']:.2f}. "
            "Grazing or diluted events can mimic this profile."
        )
    activity = "Independent rotation period untested."
    if wave and wave["gain"] is not None:
        activity = f"Outside visits the supplied rotation harmonics gain {wave['gain']:.1f} in χ²."
    elif rotation:
        activity = "Insufficient rotation coverage."
    detail = "Interior structure unknown."
    if strongest:
        detail = (
            f"Largest interior rise score {strongest['bump']:.1f} in cycle "
            f"{strongest['cycle']}. A flare or a poor shape fit can do this too."
        )
    smooth = narrow = combined = "Held-out prediction unavailable."
    if scores:
        delta = scores["wave"] - scores["dip"]
        smooth = f"Wave minus dip held-out χ² is {delta:+.1f}. Lower loss fits better."
        narrow = f"Dip minus wave held-out χ² is {-delta:+.1f}. Lower loss fits better."
        gain = min(scores["wave"], scores["dip"]) - scores["combined"]
        direction = "reduces" if gain > 0 else "increases" if gain < 0 else "changes"
        combined = (
            f"Adding a second component {direction} test χ² by {abs(gain):.1f} "
            "relative to the better single model."
        )
    if wave and wave["gain"] is not None and (evo := variability["evolution"]):
        activity += f" Depth also varies by a fitted {evo['amplitude']:.0f} ppm at this period."
    phase_structure = next(
        (v for v in variability["waves"] if v["period"] == local["parity"]["period_days"] / 2), None
    )
    orbital = "Orbital modulation unmeasured."
    if phase_structure and phase_structure["amplitudes"]:
        amplitude = phase_structure["amplitudes"][1]
        orbital = (
            f"Twice-orbital amplitude {amplitude:.0f} ppm outside primary visits. "
            "Rotation and other eclipses can contribute."
        )
    if strong and dip["sector_only_ppm"] <= 0:
        secondary += " Its sign reverses without harmonic removal."
    challenge = isolated + " " + repeat
    if z is not None and abs(z) > 3:
        challenge = alt
    elif strong:
        challenge = secondary
    elif scores and scores["wave"] < scores["dip"]:
        challenge = smooth
    counter = "Equal depths can hide twin stars. " + shape
    if dominant and dominant["retained"]["score"] < 3:
        counter = repeat + " Check repeatability before interpreting the shape."
    return [
        dict(
            name="Transiting planet",
            support=shape + " " + narrow,
            tension=challenge,
            next="Measure velocities at opposite quadratures to bound the companion mass.",
        ),
        dict(
            name="Stellar eclipse or blend",
            support=alt + " " + secondary + " " + orbital,
            tension=counter,
            next="Resolve the source during alternating eclipses with multicolour photometry.",
        ),
        dict(
            name="Rotational variability",
            support=activity + " " + smooth,
            tension=combined,
            next="Track the waveform across fresh rotations away from predicted events.",
        ),
        dict(
            name="Planet and active regions",
            support=activity + " " + combined,
            tension=detail + " " + alt,
            next="Repeat high-cadence transits at matching and opposite rotation phases.",
        ),
        dict(
            name="Isolated disturbance",
            support=isolated,
            tension=repeat,
            next="Inspect pixels and neighbouring stars at the most influential visit.",
        ),
    ]
