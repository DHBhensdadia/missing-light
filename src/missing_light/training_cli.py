"""Prepare, resume and verify a disconnected classifier experiment."""

import argparse
import sqlite3
import sys
from pathlib import Path

from .evidence import CaseError, Document, encode


def configure(parser: argparse.ArgumentParser) -> None:
    modes = parser.add_subparsers(dest="action", required=True)
    for action, help_text in (
        ("prepare", "freeze the split and withhold test labels"),
        ("run", "fit or resume, using --steps 3 for a pilot"),
        ("status", "inspect committed trees and the next round"),
        ("export", "reconstruct the fitted model and score the blind rows"),
        ("accept", "verify the return and evaluate against private labels"),
    ):
        command = modes.add_parser(
            action, help=help_text, description=help_text, allow_abbrev=False
        )
        if action == "prepare":
            command.add_argument("development", type=Path, help="classify fit input")
        else:
            command.add_argument("request", type=Path, help="frozen request folder")
        if action == "accept":
            command.add_argument("bundle", type=Path, help="worker return folder")
        if action in ("prepare", "accept"):
            command.add_argument("test", type=Path, help="original scoring file kept at home")
        else:
            command.add_argument(
                "--store", required=True, type=Path, help="local SQLite checkpoint file"
            )
        if action == "run":
            command.add_argument("--steps", type=int, help="maximum new trees this invocation")
            command.add_argument("--seconds", type=float, help="check time before each new tree")
            command.add_argument(
                "--reserve-mib", type=int, default=0, help="pause below this free space"
            )
        if action in ("prepare", "export", "accept"):
            command.add_argument("--out", type=Path, required=True, help="new output folder")
        command.add_argument("--json", action="store_true", help="print a machine-readable summary")


def execute(args: argparse.Namespace) -> Document:
    from .training_plan import load, prepare
    from .training_return import accept, export
    from .training_store import run as train

    if args.action == "prepare":
        return prepare(args.development, args.test, args.out)
    request = load(args.request)
    if args.action == "accept":
        return accept(request, args.bundle, args.test, args.out)
    if args.action == "export":
        return export(request, args.store, args.out)
    if args.action == "status":
        return train(request, args.store, status=True)
    return train(
        request, args.store, limit=args.steps, seconds=args.seconds, reserve_mib=args.reserve_mib
    )


def describe(action: str, data: Document) -> None:
    split = data["split"]
    print(f"Experiment {data['request'][:16]}   {data['total']} trees")
    print(f"Train {split['train']}   Calibrate {split['calibrate']}   Test {split['test']}")
    if action == "prepare":
        print("Keep the original test file here. Copy only the request.")
        print("Start with training run and --steps 3.")
    elif action == "export":
        print("Model and blind predictions ready. Use training accept at home.")
    elif action == "accept":
        print("Verified." if data["added"] else "Already verified. No files changed.")
        print(f"{data['compared']} decisions   Max error {data['max_absolute_difference']:.3g}")
        print("Open audit.html to review predictions against the labels.")
    else:
        print(f"{data['completed']}/{data['total']} committed   {data['remaining']} remaining")
        if data["next"]:
            task, arm, i = data["next"]
            print(f"Next   {task} / {arm} / round {i}")
        resources = data["resources"]
        for key, label in (
            ("peak_rss_bytes", "Process peak"),
            ("host_available_bytes", "Host available"),
            ("group_limit_bytes", "Group limit"),
            ("group_usage_bytes", "Group used"),
            ("free_bytes", "Free disk"),
        ):
            if resources[key] is not None:
                print(f"{label:<16} {resources[key] / 2**20:,.1f} MiB")
        print(f"Local store      {data['store_bytes'] / 1024:,.1f} KiB")
        if data["completed"]:
            print(f"Tree growth      {data['tree_seconds']:.3g} s total")
            if data["remaining"]:
                print(f"More tree data   ~{data['remaining_payload_bytes'] / 1024:,.1f} KiB")
                print("Excludes SQLite overhead, return files and local reports.")
        bounds = data["remaining_tree_seconds"]
        if bounds and data["remaining"]:
            print(f"Remaining growth {bounds[0]:.3g} to {bounds[1]:.3g} s")
            print("Based on observed tree times. Excludes writes and scoring.")
        if data["stopped"]:
            print(f"Paused at {data['stopped']}.")
        if data["remaining"]:
            print("Resume with training run using the same request and store.")
        else:
            print("Training complete. Use training export for a return copy.")


def run(args: argparse.Namespace) -> int:
    code = 2
    try:
        data = execute(args)
        if args.json:
            print(encode(dict(action=args.action, **data)))
        else:
            describe(args.action, data)
        return 1 if data.get("stopped") else 0
    except KeyboardInterrupt:
        reason = "Interrupted. Check training status before resuming."
        code = 130
    except CaseError as exc:
        reason = str(exc)
    except (
        OSError,
        sqlite3.Error,
        ValueError,
        TypeError,
        ImportError,
        LookupError,
        Warning,
        ArithmeticError,
        AttributeError,
        RuntimeError,
    ) as exc:
        reason = f"Check inputs, runtime and local storage ({type(exc).__name__})."
    if args.json:
        print(
            encode(
                dict(
                    action=args.action,
                    status="interrupted" if code == 130 else "failed",
                    reason=reason,
                )
            )
        )
    else:
        print(reason, file=sys.stderr)
    return code
