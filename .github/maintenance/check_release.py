"""Check a trusted local installation without opening a study or changing versions."""

import argparse
import hashlib
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
COMMIT = "322be208d8ba3b71b36fc6ec2447393f56e1c0ac"
RECEIPT = "6049753b40634c56d2b1fed514b16f2376e21e4fad7b4413ffc95642041ed3f9"
WINDOW = "a7964187eade890df4e9724cb4c59bd59d23636ba5584e47cc7c2a5fe5b90c07"
VERSION = "0.1.0"
Data = dict[str, Any]

GUIDANCE = {
    "release": "Check the five files against the trusted tag and receipt.",
    "installation": "Check status, generation and selected version with the deployment tool.",
    "atlas": "Compare the installed atlas with the verified transfer.",
    "fallback": "Check the previous build before relying on rollback.",
    "measurement": "Stop analysis and inspect the synthetic window and measurement.",
    "mask": "Stop analysis and investigate why the sparse window changed.",
    "snapshot": "Review temporary storage and verify backups before working on a study.",
    "replay": "Check the restored history and numerical comparison before using results.",
    "selection": "Check selection history and retry when the installation is stable.",
}


def verify(condition: bool) -> None:
    if not condition:
        raise ValueError("Unexpected response")


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def call(cwd: Path, script: str, *args: str) -> bytes:
    return subprocess.run(
        [sys.executable, "-I", "-B", ROOT / "scripts" / script, *args],
        cwd=cwd,
        capture_output=True,
        check=True,
        timeout=90,
    ).stdout


def measurement(data: Data, *, sparse: bool = False) -> None:
    verify(data["environment"]["package"] == VERSION)
    out = data["output"]
    expected = {
        "pre": [101, 102, 103],
        "center": [104, 106] if sparse else [104, 105, 106],
        "post": [109, 110, 111],
    }
    verify(out["members"] == expected)
    verify(out["counts"] == {key: len(ids) for key, ids in expected.items()})
    if sparse:
        verify(out["status"] == "insufficient_samples" and "loss_ppm" not in out)
    else:
        verify(out["status"] == "measured")
        verify(math.isclose(out["loss_ppm"], 2500.0, abs_tol=1e-6, rel_tol=0))


class Probe:
    def __init__(self, options: argparse.Namespace, work: Path):
        self.options = options
        self.work = work
        self.stage = "release"
        self.fallback = "unchecked"

    def deploy(self, *args: str) -> Data:
        result: Data = json.loads(call(self.work, "deploy.py", str(self.options.root), *args))
        return result

    def app(self, *args: str) -> Data:
        return self.deploy("run", "--receipt", self.options.expect, "--", *args, "--json")

    def write(self, *args: str) -> Data:
        data: Data = self.app("case", "trial.sqlite", *args, "--by", "observer")["data"]
        return data

    def exercise(self) -> None:
        self.stage = "measurement"
        example = ROOT / "examples/window.json"
        verify(digest(example) == WINDOW)
        self.write("init", "--question", "Does the mask change support?")
        self.write("revise", "--input", str(example), "--reason", "Synthetic window")
        plan = ("--center", "1", "--duration-hours", "1.2", "--minimum", "3", "--seed", "17")
        self.write("plan", "--revision", "2", *plan)
        measurement(self.write("execute", "3"))

        self.stage = "mask"
        self.write("revise", "--base", "2", "--exclude", "105=Test mask", "--reason", "Control")
        self.write("plan", "--revision", "5", *plan)
        measurement(self.write("execute", "6"), sparse=True)

        self.stage = "snapshot"
        state = self.app("case", "trial.sqlite", "check")
        verify(state["entries"] == 7)
        saved = self.app("snapshot", "create", "trial.sqlite", "--out", "copy.sqlite")
        sha = digest(self.work / "copy.sqlite")
        verify(saved["sha256"] == sha and saved["store"] == "investigation")
        verify(self.app("snapshot", "verify", "copy.sqlite", "--expect", sha) == saved)
        restored = self.app(
            "snapshot", "restore", "copy.sqlite", "--expect", sha, "--out", "restore.sqlite"
        )
        verify(restored == saved and digest(self.work / "restore.sqlite") == sha)
        verify(self.app("case", "restore.sqlite", "check") == state)

        self.stage = "replay"
        replay = self.app("case", "restore.sqlite", "replay", "3", "--by", "observer")["data"]
        verify(replay["comparison"]["passed"] is True)
        measurement(replay)
        verify(self.app("case", "restore.sqlite", "check")["entries"] == 8)
        verify(self.app("case", "trial.sqlite", "check") == state)
        verify(digest(self.work / "copy.sqlite") == sha)

    def run(self) -> None:
        args = self.options
        call(
            self.work,
            "release.py",
            "verify",
            str(args.bundle),
            "--commit",
            args.commit,
            "--expect",
            args.expect,
        )
        self.stage = "installation"
        history = self.deploy("history")["history"]
        verify(bool(history) and history[-1]["selected"] == args.expect)
        state = self.deploy("status")
        verify(state["healthy"] is True and state["selected"] == args.expect)
        verify(state["revision"] == args.commit and state["version"] == VERSION)
        verify(state["generation"] == history[-1]["generation"])
        verify(state["previous"] == history[-1]["previous"])

        self.stage = "atlas"
        verify(digest(Path(state["atlas"])) == digest(args.bundle / "atlas.html"))
        self.stage = "fallback"
        prior = state["previous"]
        if prior is None:
            self.fallback = "unavailable"
            verify(not args.require_fallback)
        else:
            builds = {b["receipt"]: b["version"] for b in state["builds"]}
            verify(prior != args.expect and prior in builds)
            result = self.deploy("run", "--receipt", prior, "--", "doctor", "--json")
            verify(result["passed"] is True and result["version"] == builds[prior])
            self.fallback = "healthy"

        self.exercise()
        self.stage = "selection"
        verify(self.deploy("history")["history"] == history)
        final = self.deploy("status")
        verify(final["generation"] == state["generation"] and final["healthy"] is True)
        verify(final["selected"] == args.expect and final["previous"] == prior)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("bundle", type=Path, help="trusted five-file release directory")
    parser.add_argument("root", type=Path, help="existing private installation")
    parser.add_argument("--require-fallback", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--expect", help="receipt digest for a separately accepted rebuild")
    parser.add_argument("--commit", help="commit for the same rebuild")
    args = parser.parse_args()
    if (args.expect is None) != (args.commit is None):
        parser.error("Supply both rebuild identifiers or neither.")
    if args.expect is None:
        args.expect, args.commit = RECEIPT, COMMIT
    probe = None
    try:
        args.bundle = args.bundle.absolute()
        args.root = args.root.absolute()
        with tempfile.TemporaryDirectory(prefix="missing-light-check-") as folder:
            probe = Probe(args, Path(folder))
            probe.run()
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        OverflowError,
        subprocess.SubprocessError,
    ):
        # Child output and exceptions can contain local paths and machine details.
        stage = probe.stage if probe else "installation"
        if args.json:
            print(json.dumps(dict(passed=False, stage=stage, remedy=GUIDANCE[stage])))
        else:
            print(f"Failed at {stage}. {GUIDANCE[stage]}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(dict(passed=True, version=VERSION, fallback=probe.fallback)))
    else:
        print(f"Missing Light {VERSION} passed. Previous build {probe.fallback}.")
        print("Verified release, installation, atlas, 2,500 ppm, sparse mask, restore and replay.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
