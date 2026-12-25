"""Connect protected pixel measurements to conditional host comparisons."""

import argparse
import sys
from pathlib import Path

from .evidence import CaseError, Document, decode, digest, encode, fields, integer, read_input, text
from .inspection import render_view


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("study", type=Path, help="pixel study reference, clock and host inputs")
    parser.add_argument("--html", type=Path)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--seed", type=int, default=2016, help="uncertainty draw seed")


def analyze(path: Path, seed: int = 2016) -> Document:
    import numpy as np

    from .localize_blends import centres, extract
    from .localize_hosts import geometry, ground
    from .localize_images import contrast, locate, raster
    from .pixel_inputs import bounded, load
    from .pixel_scene import model
    from .pixel_series import measure

    integer(seed, "seed")
    raw = read_input(path)
    names = {
        "period_days",
        "epoch_error_min",
        "period_error_s",
        "correlation",
        "duration_error_min",
    }
    cfg = fields(decode(raw), names | {"study", "impact", "variability_hours", "hosts", "ground"})
    s = load(path.parent / text(cfg["study"], "pixel study path", 1024))
    if max(s.flux.shape[1:]) > 24:
        raise CaseError("Use a stamp no larger than 24 by 24 pixels.")
    hours = s.info["hours"]
    bounded(cfg["period_days"], "period", 5 * hours / 24, 36525)
    bounded(cfg["epoch_error_min"], "epoch uncertainty", 0, 1e6)
    bounded(cfg["period_error_s"], "period uncertainty", 0, 1e6)
    bounded(cfg["correlation"], "clock correlation", -1, 1)
    clock = {k: cfg[k] for k in names}
    wave = cfg["variability_hours"]
    if wave is not None:
        bounded(wave, "variability period", 0.001, 1e6)
    p, ref, cov, inside = measure(s)
    scene = model(s, p, ref, cov, inside, seed)
    stars = scene["stars"]
    d: Document = dict(
        version="localize/1",
        study=digest(raw),
        info=s.info,
        clock=clock,
        variability_hours=wave,
        impact=cfg["impact"],
        scene=scene,
        photometry=p,
        geometry=geometry(stars, cfg, hours, seed),
        ground=ground(cfg["ground"], stars, clock, s.info["mid_jd"], hours),
        layers=[],
        audit=None,
        centroid=None,
        joint=None,
        verdict="insufficient pixel support",
        unseen="open",
        footprint=np.flatnonzero(s.masks[0]).tolist(),
    )
    c = contrast(s, inside, wave) if p["apertures"] else None
    if c is None:
        return d
    joint = extract(s, c, scene, inside)
    d.update(
        audit=c.audit, centroid=centres(s, c, scene), joint=joint, reference=raster(c, c.reference)
    )
    for i in range(1 + len(c.waves)):
        layer = locate(c, scene, i)
        if p["tracks"]:
            layer["status"] = "possible moving source"
        if i == 0 and wave is not None and not c.waves:
            layer["status"] = "variability unresolved"
        layer["sky_deg"] = None
        if layer["status"] == "localized":
            sky = s.wcs.all_pix2world([layer["position"]], 0)[0]
            if np.isfinite(sky).all():
                layer["sky_deg"] = sky.tolist()
        else:
            layer["near"] = []
            for candidate in layer["photocentres"]:
                candidate["overlaps"] = False
        d["layers"].append(layer)
    event = d["layers"][0]
    d["verdict"] = event["status"]
    if event["status"] == "localized":
        d["free_gain"] = min(a["delta_chi2"] for a in event["photocentres"])
        if not event["near"]:
            d.update(verdict="no catalogue overlap", unseen="unmatched location")
        elif len(event["near"]) > 1 or joint["status"] == "unresolved blend":
            d["verdict"] = "ambiguous blend"
        else:
            d["verdict"] = "catalogue overlap"
    return d


def run(args: argparse.Namespace) -> int:
    try:
        if args.html and (args.html.exists() or args.html.suffix.lower() != ".html"):
            raise CaseError("Choose a new .html file.")
        d = analyze(args.study, args.seed)
        if args.html:
            page = render_view(d, "localize")
            with args.html.open("x", encoding="utf-8", newline="\n") as f:
                f.write(page)
        if args.json:
            print(encode(d))
        else:
            print(d["verdict"], "· unseen host", d["unseen"])
            for layer in d["layers"]:
                print(
                    ("Event", "Fundamental", "First harmonic")[layer["harmonic"]],
                    layer["status"],
                    "· overlaps",
                    ", ".join(layer["near"]) or "none supported",
                )
            print("No host assigned. Keep this report private.")
        return 0
    except CaseError as exc:
        reason = str(exc)
    except (
        OSError,
        ImportError,
        ValueError,
        ArithmeticError,
        TypeError,
        RuntimeError,
        Warning,
    ) as exc:
        reason = f"Check localization study and installation ({type(exc).__name__})."
    if args.json:
        print(encode(dict(version="localize/1", status="failed", reason=reason)))
    else:
        print("Localization failed.", reason, file=sys.stderr)
    return 2
