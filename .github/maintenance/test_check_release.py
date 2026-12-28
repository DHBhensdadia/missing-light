"""Failure controls for the operator check. CI also exercises a real installation."""

import argparse
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import check_release as check

COMMIT = "a" * 40
RECEIPT = "b" * 64


def result(sparse: bool = False) -> check.Data:
    members = {
        "pre": [101, 102, 103],
        "center": [104, 106] if sparse else [104, 105, 106],
        "post": [109, 110, 111],
    }
    output: check.Data = dict(members=members, counts={k: len(v) for k, v in members.items()})
    if sparse:
        output["status"] = "insufficient_samples"
    else:
        output.update(status="measured", loss_ppm=2500)
    return dict(environment=dict(package=check.VERSION), output=output)


class Controls(unittest.TestCase):
    def setUp(self) -> None:
        self.bundle = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.atlas = self.bundle / "atlas.html"
        self.atlas.write_text("atlas")
        args = argparse.Namespace(
            bundle=self.bundle,
            root=self.bundle,
            commit=COMMIT,
            expect=RECEIPT,
            require_fallback=False,
        )
        self.probe = check.Probe(args, self.bundle)
        self.state = dict[str, object](
            selected=RECEIPT,
            generation=4,
            healthy=True,
            previous=None,
            version=check.VERSION,
            revision=COMMIT,
            builds=[dict(receipt="prior", version="0.1.0")],
            atlas=str(self.atlas),
        )

    def run_probe(
        self, stage: str | None = None, *, changed: bool = False, doctor: bool = True
    ) -> None:
        last = dict(self.state)
        if changed:
            last["generation"] = 6
        replies: list[check.Data] = [dict(history=[self.state]), self.state]
        if self.state["previous"] is not None:
            replies.append(dict(passed=doctor, version="0.1.0"))
        replies.extend([dict(history=[last]), last])
        with (
            patch.object(check, "call") as call,
            patch.object(self.probe, "deploy", side_effect=replies),
            patch.object(self.probe, "exercise") as exercise,
        ):
            if stage:
                with self.assertRaises(ValueError):
                    self.probe.run()
                self.assertEqual(self.probe.stage, stage)
                if stage != "selection":
                    exercise.assert_not_called()
            else:
                self.probe.run()
                exercise.assert_called_once()
            call.assert_called_once_with(
                self.bundle,
                "release.py",
                "verify",
                str(self.bundle),
                "--commit",
                COMMIT,
                "--expect",
                RECEIPT,
            )

    def test_checkout_preserves_release_inputs(self) -> None:
        self.assertEqual(check.digest(check.ROOT / "examples/window.json"), check.WINDOW)
        self.assertNotIn(b"\r", (check.ROOT / "uv.lock").read_bytes())

    def test_first_install(self) -> None:
        self.run_probe()
        self.assertEqual(self.probe.fallback, "unavailable")
        self.probe.options.require_fallback = True
        self.run_probe("fallback")

    def test_fallback_diagnostic(self) -> None:
        self.state["previous"] = "prior"
        self.run_probe("fallback", doctor=False)
        self.run_probe()
        self.assertEqual(self.probe.fallback, "healthy")

    def test_installation_drift(self) -> None:
        self.run_probe("selection", changed=True)
        self.state["healthy"] = False
        self.run_probe("installation")
        self.state.update(healthy=True, selected="different")
        self.run_probe("installation")

    def test_atlas_drift(self) -> None:
        other = self.bundle / "installed.html"
        other.write_text("other")
        self.state["atlas"] = str(other)
        self.run_probe("atlas")

    def test_scientific_regressions(self) -> None:
        for sparse in [True, False]:
            data = result(sparse)
            check.measurement(data, sparse=sparse)
            for key, value in [
                ("status", "failed"),
                ("members", {}),
                ("counts", {}),
                ("loss_ppm", None),
                ("loss_ppm", 2500.01),
                ("loss_ppm", float("nan")),
            ]:
                with self.subTest(sparse=sparse, key=key, value=value):
                    corrupted = result(sparse)
                    corrupted["output"][key] = value
                    with self.assertRaises((ValueError, TypeError)):
                        check.measurement(corrupted, sparse=sparse)

    def test_snapshot_and_replay(self) -> None:
        copy = self.bundle / "copy.sqlite"
        copy.write_bytes(b"snapshot")
        receipt = dict(store="investigation", sha256=check.digest(copy))
        for corrupt in ("receipt", "restored", "replay"):
            with self.subTest(corrupt=corrupt):
                (self.bundle / "restore.sqlite").write_bytes(
                    b"damaged" if corrupt == "restored" else copy.read_bytes()
                )
                state = dict(entries=7)
                saved = dict(receipt, sha256="wrong") if corrupt == "receipt" else receipt
                replay = dict(data=dict(result(), comparison=dict(passed=False)))
                with (
                    patch.object(
                        self.probe,
                        "write",
                        side_effect=[{}, {}, {}, result(), {}, {}, result(True)],
                    ),
                    patch.object(
                        self.probe,
                        "app",
                        side_effect=[state, saved, receipt, receipt, state, replay],
                    ),
                    self.assertRaises(ValueError),
                ):
                    self.probe.exercise()
                self.assertEqual(self.probe.stage, "replay" if corrupt == "replay" else "snapshot")

    def test_failed_child_and_redaction(self) -> None:
        def fail(work: Path, script: str, *args: str) -> bytes:
            self.work = work
            raise subprocess.TimeoutExpired("private-directory", 90, stderr=b"private-data")

        for machine in [False, True]:
            output, error = io.StringIO(), io.StringIO()
            args = [
                "check_release",
                "private-directory",
                "private-install",
                "--commit",
                COMMIT,
                "--expect",
                RECEIPT,
            ]
            if machine:
                args.append("--json")
            with (
                patch.object(check, "call", side_effect=fail),
                patch.object(sys, "argv", args),
                redirect_stdout(output),
                redirect_stderr(error),
            ):
                self.assertEqual(check.main(), 1)
            self.assertFalse(self.work.exists())
            text = output.getvalue() + error.getvalue()
            self.assertNotIn("private", text)
            self.assertIn(check.GUIDANCE["release"], text)
            if machine:
                self.assertEqual(json.loads(output.getvalue())["stage"], "release")

    def test_requires_separate_release_identifiers(self) -> None:
        with (
            patch.object(sys, "argv", ["check_release", "bundle", "root"]),
            redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as error,
        ):
            check.main()
        self.assertEqual(error.exception.code, 2)

    def test_partial_rebuild_pins(self) -> None:
        for flag in ("--expect", "--commit"):
            with (
                patch.object(sys, "argv", ["check_release", "bundle", "root", flag, "id"]),
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as error,
            ):
                check.main()
            self.assertEqual(error.exception.code, 2)
