"""Exercise a local upgrade and rollback on a new synthetic investigation."""

import argparse
import hashlib
import json
import math
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
Data = dict[str, Any]


def check(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rehearse(args: argparse.Namespace) -> Data:
    folder: Path = args.output.resolve()
    check(
        not folder.is_relative_to(ROOT) and not args.output.is_symlink(),
        "Choose a new private directory outside the project.",
    )
    check(args.previous_sha != args.candidate_sha, "Use two distinct accepted builds.")
    folder.mkdir(mode=0o700)
    timings: dict[str, float] = {}

    def deploy(*tokens: str) -> Data:
        raw = subprocess.check_output(
            [sys.executable, "-I", str(ROOT / "scripts/deploy.py"), "install", *tokens], cwd=folder
        )
        result: Data = json.loads(raw)
        return result

    def stage(name: str, path: Path, receipt: str) -> Data:
        started = time.monotonic()
        result = deploy(
            "stage",
            str(path.resolve()),
            "--expect",
            receipt,
            *(["--online"] if args.online else []),
        )
        timings[name] = round(time.monotonic() - started, 3)
        return result

    def verify_switch(key: str, generation: int, selected: str, *action: str) -> None:
        started = time.monotonic()
        response = deploy(*action, "--generation", str(generation))
        status = deploy("status")
        check(
            response["selected"] == status["selected"] == selected
            and status["healthy"]
            and status["generation"] == generation + 1,
            "Unexpected active build or health.",
        )
        timings[key] = round(time.monotonic() - started, 3)

    def app(*tokens: str, pin: str | None = None) -> Data:
        prefix = ["--receipt", pin] if pin else []
        return deploy("run", *prefix, "--", *tokens, "--json")

    def write(db: str, *action: str) -> Data:
        entry: Data = app("case", db, *action, "--by", "operator")["data"]
        return entry

    def replay(db: str, build: Data) -> None:
        result = write(db, "replay", "3")
        check(
            result["comparison"]["passed"]
            and result["environment"]["package"] == build["version"]
            and math.isclose(result["output"]["loss_ppm"], 2500, abs_tol=1e-6, rel_tol=0),
            "Replayed measurement, environment or committed inputs changed.",
        )

    def backup(db: str, file: str) -> Data:
        copy = app("snapshot", "create", db, "--out", file)
        check(digest(folder / file) == copy["sha256"], "Independent backup checksum mismatch.")
        return copy

    def restore(file: str, receipt: Data, db: str, expected: Data, pin: str | None = None) -> None:
        identity = ("--expect", receipt["sha256"])
        check(
            app("snapshot", "verify", file, *identity, pin=pin) == receipt,
            "Failed to verify backup.",
        )
        check(
            app("snapshot", "restore", file, *identity, "--out", db, pin=pin) == receipt
            and digest(folder / db) == receipt["sha256"],
            "Restored database differs from snapshot.",
        )
        check(
            app("case", db, "check", pin=pin) == expected,
            "Restored case identity or history changed.",
        )

    previous = stage("stage_previous", args.previous, args.previous_sha)
    verify_switch("initial", 0, args.previous_sha, "activate", args.previous_sha)
    original = "original.sqlite"
    write(original, "init", "--question", "Can the same window be replayed after a change?")
    write(
        original,
        "revise",
        "--input",
        str(ROOT / "examples/window.json"),
        "--reason",
        "Known levels",
    )
    write(
        original,
        "plan",
        "--revision",
        "2",
        "--center",
        "1",
        "--duration-hours",
        "1.2",
        "--minimum",
        "3",
        "--seed",
        "17",
    )
    result = write(original, "execute", "3")
    check(
        math.isclose(result["output"]["loss_ppm"], 2500, rel_tol=0, abs_tol=1e-6),
        "Unexpected original measurement.",
    )
    initial = app("case", original, "check")
    before = backup(original, "before.sqlite")
    original_sha = digest(folder / original)

    candidate = stage("stage_candidate", args.candidate, args.candidate_sha)
    check(
        deploy("status")["selected"] == args.previous_sha, "Staging changed the active selection."
    )
    trial = "trial.sqlite"
    restore("before.sqlite", before, trial, initial, args.candidate_sha)
    verify_switch("activate", 1, args.candidate_sha, "activate", args.candidate_sha)
    replay(trial, candidate)
    write(
        trial,
        "note",
        "--revision",
        "2",
        "--run",
        "3",
        "--cadence",
        "105",
        "--text",
        "Preserve this observation through rollback",
    )
    updated = app("case", trial, "check")
    check(
        updated["case_id"] == initial["case_id"] and updated["entries"] == initial["entries"] + 2,
        "Expected one replay and one new note.",
    )
    after = backup(trial, "after.sqlite")
    updated_sha = digest(folder / trial)

    verify_switch("rollback", 2, args.previous_sha, "rollback")
    check(app("case", original, "check") == initial, "Previous case changed.")
    recovered = "recovered.sqlite"
    restore("after.sqlite", after, recovered, updated)
    replay(recovered, previous)
    final = app("case", recovered, "check")
    check(
        final["entries"] == updated["entries"] + 1, "Expected a new replay on the recovered copy."
    )
    for file, expected in [
        (original, original_sha),
        (trial, updated_sha),
        ("before.sqlite", before["sha256"]),
        ("after.sqlite", after["sha256"]),
    ]:
        check(digest(folder / file) == expected, "A preserved file changed.")
    return dict(
        previous=previous,
        candidate=candidate,
        initial=initial,
        updated=updated,
        recovered=final,
        before=before,
        after=after,
        history=deploy("history")["history"],
        seconds=timings,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new rehearsal directory outside the checkout")
    parser.add_argument("previous", type=Path, help="accepted fallback bundle")
    parser.add_argument("candidate", type=Path, help="accepted new bundle")
    parser.add_argument("--previous-sha", required=True, help="trusted fallback receipt SHA-256")
    parser.add_argument("--candidate-sha", required=True, help="trusted new receipt SHA-256")
    parser.add_argument("--online", action="store_true", help="allow locked dependency downloads")
    args = parser.parse_args()
    try:
        result = rehearse(args)
        with (args.output / "rehearsal.json").open("x", encoding="utf-8") as report:
            json.dump(result, report, indent=2, allow_nan=False)
            report.write("\n")
    except KeyboardInterrupt:
        print(
            "Interrupted. Check the rehearsal installation status before retrying.", file=sys.stderr
        )
        return 130
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
        print(
            f"Rehearsal failed. {exc} Keep the evidence and retry in a new directory.",
            file=sys.stderr,
        )
        return 2
    print("Rollback verified. The previous build is selected. Both case histories were preserved.")
    print(json.dumps(result["seconds"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
