"""Run and inspect a bounded pixel recovery experiment."""

import argparse
import sys
from pathlib import Path

from .evidence import CaseError, encode
from .inspection import render_view


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("plan", type=Path, help="pixel study, injection grid and survey controls")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--html", type=Path, help="new offline recovery map")


def run(args: argparse.Namespace) -> int:
    from .recovery import analyze

    try:
        if args.html and (args.html.exists() or args.html.suffix.lower() != ".html"):
            raise CaseError("Choose a new .html file.")
        data = analyze(args.plan)
        if args.html:
            page = render_view(data, "recovery")
            with args.html.open("x", encoding="utf-8", newline="\n") as out:
                out.write(page)
        if args.json:
            print(encode(data))
        else:
            print(data["draws"], "phase trials ·", data["frames"], "usable frames")
            for step in data["flow"]:
                print(step["stage"], step["lost"], "lost ·", step["passed"], "passed")
            print("Conditional on these pixels and search settings. Keep the study private.")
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
        KeyError,
    ) as exc:
        reason = f"Check the recovery plan and observations ({type(exc).__name__})."
    if args.json:
        print(encode(dict(version="recovery/1", status="failed", reason=reason)))
    else:
        print("Recovery experiment failed.", reason, file=sys.stderr)
    return 2
