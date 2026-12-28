"""Inspect a local target pixel event and compare aperture light budgets."""

import argparse
import sys
from pathlib import Path

from .evidence import CaseError, Document, encode, integer
from .inspection import render_view
from .storage import write_private


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("study", type=Path, help="event, TESS files, masks and scene JSON")
    parser.add_argument("--html", type=Path)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--seed", type=int, default=2016, help="joint uncertainty draw seed")


def analyze(path: Path, seed: int = 2016, *, allow_detector: bool = False) -> Document:
    import numpy as np

    from .pixel_inputs import load
    from .pixel_scene import model
    from .pixel_series import measure

    integer(seed, "seed")
    s = load(path, allow_detector=allow_detector)
    s.info["coordinates"] = None
    if s.wcs is not None:
        yy, xx = np.indices(s.flux.shape[1:])
        sky = s.wcs.all_pix2world(np.column_stack([xx.ravel(), yy.ravel()]), 0)
        if not np.isfinite(sky).all():
            raise CaseError("Incomplete sky projection.")
        s.info["coordinates"] = sky.tolist()
    result, ref, cov, inside = measure(s)
    scene = model(s, result, ref, cov, inside, seed) if s.wcs is not None else None
    keep = np.isfinite(s.flux)
    top = float(np.max(abs(s.flux[keep]))) if keep.any() else 0.0
    diff = s.flux - ref
    valid = diff[np.isfinite(diff)]
    limit = float(np.max(abs(valid))) if len(valid) else 0.0
    return dict(
        version="pixels/1",
        info=s.info,
        frames=s.frames,
        photometry=result,
        scene=scene,
        masks=[np.flatnonzero(m).tolist() for m in s.masks],
        scale=[top, limit],
    )


def run(args: argparse.Namespace) -> int:
    try:
        if args.html and (args.html.exists() or args.html.suffix.lower() != ".html"):
            raise CaseError("Choose a new .html file.")
        d = analyze(args.study, args.seed)
        if args.html:
            page = render_view(d, "pixels")
            write_private(args.html, page)
        if args.json:
            print(encode(d))
        else:
            r = d["photometry"]
            print(d["scene"]["status"], "·", r["status"], "·", r["common"], "common frames")
            for a in r["apertures"]:
                print(a["name"], round(a["depth"] * 1e6, 1), "±", round(a["error"] * 1e6, 1), "ppm")
            print(len(r["tracks"]), "possible tracks. No host assigned. Keep this report private.")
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
        reason = f"Check pixel study and installation ({type(exc).__name__})."
    if args.json:
        print(encode(dict(version="pixels/1", status="failed", reason=reason)))
    else:
        print("Pixel study failed.", reason, file=sys.stderr)
    return 2
