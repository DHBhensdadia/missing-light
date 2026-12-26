"""Independent association oracles and a replay of the blinded developer experiment."""

import hashlib
import itertools
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from missing_light.evidence import Document
from missing_light.reliability_score import _assignment


def test_assignment_matches_exhaustive_enumeration() -> None:
    # Search all partial one-to-one pairings, including tied harmonic paths.
    rng = np.random.default_rng(9203)
    for _ in range(250):
        rows, cols = rng.integers(1, 5, size=2)
        edges: list[dict[int, Document]] = [
            {
                j: dict(
                    kind=rng.choice(["exact", "half", "double"]),
                    first_error_s=int(rng.integers(-2, 3)),
                    last_error_s=0,
                )
                for j in range(cols)
                if rng.random() < 0.75
            }
            for _ in range(rows)
        ]
        feasible = {}
        for path in itertools.product(*[[-1, *row] for row in edges]):
            used = [j for j in path if j >= 0]
            if len(used) != len(set(used)):
                continue
            matches = [row[j] for j, row in zip(path, edges, strict=True) if j >= 0]
            feasible[path] = (
                sum(m["kind"] == "exact" for m in matches),
                len(matches),
                -sum(abs(m["first_error_s"]) for m in matches),
            )
        target = max(feasible.values())
        winners = [k for k, v in feasible.items() if v == target]
        assert _assignment(edges) == [set(row) for row in zip(*winners, strict=True)]


def execute(*args: object, success: bool = True) -> str:
    command = [sys.executable, "-m", "scripts.science", *map(str, args)]
    result = subprocess.run(
        command, cwd=Path(__file__).parents[1], capture_output=True, text=True, encoding="utf-8"
    )
    if success:
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()
    assert result.returncode != 0
    return result.stderr


@pytest.fixture(scope="module")
def archive(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("measurement audit")
    execute("generate", folder, "--repeats", 1, "--seed", 40901)
    # Only the projected bundle is available at the working path during prediction.
    (folder / "answers.json").rename(folder / "sealed")
    frozen = folder / "predictions.json"
    digest = execute("predict", folder / "projected", frozen)
    assert digest == hashlib.sha256(frozen.read_bytes()).hexdigest()
    (folder / "sealed").rename(folder / "answers.json")
    execute("score", folder, frozen, digest, folder / "result.json")
    return folder


def test_projection_and_accounting(archive: Path) -> None:
    frozen = json.loads((archive / "predictions.json").read_bytes())
    result = json.loads((archive / "result.json").read_bytes())
    manifest = json.loads((archive / "projected" / "manifest.json").read_bytes())
    assert set(manifest) == {"curves", "commitment"}
    assert len(manifest["curves"]) == len(frozen["predictions"]) == 10
    for key in manifest["curves"]:
        data = np.load(archive / "projected" / (key + ".npy"), allow_pickle=False)
        assert data.shape[1] == 4 and np.all(np.diff(data[:, 0]) > 0)
    for regime, methods in result["regimes"].items():
        for method, report in methods.items():
            row = report["summary"]
            assert sum(row["outcomes"].values()) == row["signals"]
            assert row["original_alerts"]["total"] == 1
            if method.endswith("_budget"):
                assert row["reviews"] == 0
            elif regime == "clear":
                assert row["exact_groups"]["hits"] == 1 and row["original_alerts"]["hits"] == 0
            elif regime == "multiple":
                assert row["signals"] == 2 and row["outcomes"]["missed"] >= 1
            elif regime == "interrupted":
                assert row["no_samples"] == 1 and row["outcomes"] == {"missed": 1}


@pytest.mark.parametrize("record", ["predictions.json", "answers.json", "manifest.json", "curve"])
def test_refuse_modified_study(archive: Path, tmp_path: Path, record: str) -> None:
    import shutil

    bundle = tmp_path / "copy"
    shutil.copytree(archive, bundle)
    path = bundle / "predictions.json"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    edited = bundle / record
    if record == "curve":
        edited = next((bundle / "projected").glob("*.npy"))
    if record == "manifest.json":
        edited = bundle / "projected" / record
    with edited.open("ab") as stream:
        stream.write(b" ")
    output = tmp_path / "tampered.json"
    assert "commitment" in execute("score", bundle, path, digest, output, success=False)
    assert not output.exists()


def test_matching_without_cycle_wrapping(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib

    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    mod = importlib.import_module("science.assess")
    truth: Document = dict(period=2.0, epoch=0.0, hours=2.0)
    for p, name in [(1.0, "half"), (2.0, "exact"), (4.0, "double")]:
        assert mod.alignment(truth, dict(period=p, epoch=2.0), 0.0, 20.0)["kind"] == name
    assert mod.alignment(truth, dict(period=2.2, epoch=0.0), 0.0, 20.0) is None
    assert mod.alignment(truth, truth, 0.0, 1.0) is None
    group: Document = dict(signals=[truth, truth], curves=["control", "trial"])
    pred = {k: dict(start=0.0, end=20.0, box=dict(truth, score=9)) for k in group["curves"]}
    assert mod.select(pred, list(pred), "box", True) == set()
    rows = mod._group(group, pred, "box", {"trial"})["entries"]
    assert [r["status"] for r in rows] == ["ambiguous", "ambiguous"]
    group["signals"] = [truth]
    entry = mod._group(group, pred, "box", set(pred))["entries"][0]
    assert entry["status"] == "preexisting"
    assert mod.fraction(0, 20)["wilson95"][0] == 0 and mod.fraction(20, 20)["wilson95"][1] == 1
