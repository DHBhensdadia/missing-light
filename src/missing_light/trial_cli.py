"""Prepare interventions, freeze search outputs and inspect paired outcomes."""

import argparse
import sys
from pathlib import Path

from .evidence import CaseError, Document, encode
from .storage import staged_directory
from .trial_design import build
from .trial_methods import run_method
from .trial_models import NULLS
from .trial_score import compare


def configure(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)
    for name, description in (
        ("prepare", "make a development study with a separate answer key"),
        ("search", "freeze one search on the curves directory"),
        ("compare", "open the key after both methods have finished"),
    ):
        p = actions.add_parser(name, help=description, description=description, allow_abbrev=False)
        p.add_argument(
            "source",
            type=Path,
            metavar={"prepare": "SPEC", "search": "CURVES", "compare": "STUDY"}[name],
        )
        p.add_argument("--json", action="store_true", help="print structured results")
        if name != "compare":
            p.add_argument("--out", type=Path, required=True, help="new output path")
        if name == "search":
            p.add_argument("--method", choices=("box", "cap-bright"), required=True)
        if name == "compare":
            p.add_argument("a", type=Path, help="first frozen prediction file")
            p.add_argument("b", type=Path, help="second frozen prediction file")
            p.add_argument("--target", help="inspect a target within the full review queue")


def summary(data: Document) -> None:
    print("Study", data["study"])
    if "focus" in data:
        row = data["focus"]
        print(row["target"])
        print(
            f"Stage {row['stage']}   {len(row['support']['cycles'])} sampled events   "
            f"{row['support']['depth_ppm']:.2f} ppm injected"
        )
        print(f"A {data['a']}   {row['a']['outcome']}")
        print(f"B {data['b']}   {row['b']['outcome']}")
        print("Original above threshold at injected phase", row["control"]["veto"])
        print("Control          Lag 1     Lag 5   Bright runs   Dim runs")
        for name in NULLS:
            stat = row["nulls"]["diagnostics"][name]
            values = [stat[k]["correlation"] for k in ("lag1", "lag5")]
            x, y = ["--" if v is None else f"{v:.4f}" for v in values]
            print(f"{name:<12}{x:>10}{y:>10}{stat['bright']['runs']:>14}{stat['dim']['runs']:>11}")
        print(f"Block shuffle moved {row['nulls']['changed']} values")
        return
    if "curves" in data:
        if "supported" in data:
            print(f"{data['targets']} sources   {data['supported']} with sampled pairs")
            print("Give methods only the curves directory. Keep truth.json private.")
        else:
            print("Search saved", data["method"])
        print("Curves", data["curves"])
        return
    print(
        f"Eligible {data['eligible']}/{data['targets']}   "
        f"control veto {data['pre_existing']}   unsupported {data['unsupported']}"
    )
    print(f"Review cap {data['search']['capacity']} per method")
    a, b = data["a"], data["b"]
    print("A", a["method"])
    print("B", b["method"])
    print(f"{'':<23}{'A':>13}{'B':>13}{'B - A':>13}")

    def pair(label: str, x: float, y: float) -> None:
        print(f"{label:<23}{x:>13.5g}{y:>13.5g}{y - x:>+13.5g}")

    for label, key in (
        ("Reviewed", "reviews"),
        ("Held at tie", "boundary_ties"),
        ("Exact recovery", "recovered"),
        ("Missed exact", "missed"),
        ("Missed centers", "missed_centers"),
        ("Aliases", "aliases"),
        ("Twin differences", "twin_disagreements"),
        ("Twin abstentions", "twin_abstentions"),
        ("Impostor planet calls", "impostor_planet_calls"),
        ("Search seconds", "seconds"),
        ("Peak traced bytes", "peak_bytes"),
    ):
        pair(label, a[key], b[key])
    print("Control reviews")
    for k in NULLS:
        pair(k, a["control_reviews"][k], b["control_reviews"][k])
    p = data["paired"]
    print(
        f"Exact only in A {p['a_only']}   only in B {p['b_only']}   "
        f"both {p['both']}   neither {p['neither']}"
    )
    if p["interval95"] is None:
        print("Interval unavailable. Fewer than two eligible groups.")
    else:
        lo, hi = p["interval95"]
        print(
            f"Group recovery change {p['group_mean_delta']:+.3f}   "
            f"95% paired interval [{lo:+.3f}, {hi:+.3f}]"
        )
    if p["small_sample"]:
        print("Few eligible groups. Treat the comparison as exploratory.")
    if a["twin_disagreements"] or b["twin_disagreements"]:
        print("Identical curves received different predictions. Audit both methods.")


def run(args: argparse.Namespace) -> int:
    try:
        if args.action == "prepare":
            with staged_directory(args.out) as folder:
                data = build(args.source, folder)
        elif args.action == "search":
            data = run_method(args.source, args.method, args.out)
        else:
            data = compare(args.source, args.a, args.b)
            if args.target is not None:
                hits = [row for row in data["items"] if row["target"] == args.target]
                if not hits:
                    raise CaseError("Unknown trial target. Check the full comparison with --json.")
                data = dict(
                    study=data["study"], a=data["a"]["method"], b=data["b"]["method"], focus=hits[0]
                )
        if args.json:
            print(encode(data))
        else:
            summary(data)
        return 0
    except CaseError as error:
        print(f"Trial error: {error}", file=sys.stderr)
    except FileExistsError:
        print("Choose a new output path.", file=sys.stderr)
    except (ValueError, ArithmeticError, OSError, ImportError, RecursionError) as error:
        print(f"Trial unavailable ({type(error).__name__}). Check files and grid.", file=sys.stderr)
    return 2
