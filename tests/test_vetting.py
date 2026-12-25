"""Signed scan calibration, held-out visits and ambiguous astrophysical signals."""

import json
import math
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, Document
from missing_light.periodic_inputs import load
from missing_light.vet_cli import analyze
from missing_light.vet_evidence import sizes
from missing_light.vet_scan import scan
from missing_light.vet_variability import compare

CLOCK = ["2457005", "2", "3"]


@pytest.fixture(scope="module")
def examples(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("vet") / "controls"
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path(__file__).parents[1] / "examples/vetting_trial.py"),
            str(root),
        ],
        check=True,
    )
    return root


@pytest.fixture(scope="module")
def cases(examples: Path) -> dict[str, Document]:
    return {
        p.name: analyze(
            p / "spec.json", CLOCK, trials=39, rotation=3.37 if p.name == "active" else None
        )
        for p in examples.iterdir()
        if p.is_dir()
    }


def test_dilution_and_grazing_share_depth_and_contacts(cases: dict[str, Document]) -> None:
    for name in ["graze", "binary"]:
        d = cases[name]
        assert d["local"]["pooled"]["depth"] == pytest.approx(2600, rel=0.2)
        assert d["local"]["best"]["flat"] <= 0.4
        assert d["sizes"]["mass"] is None and not d["sizes"]["hosts"]
        assert len(d["explanations"]) == 5
        assert all(r["support"] and r["tension"] and r["next"] for r in d["explanations"])
    assert cases["binary"]["scan"]["secondary"]["score"] > cases["binary"]["scan"]["threshold"]
    g = cases["graze"]["scan"]
    assert g["secondary"]["score"] < g["threshold"]


def test_alternation_preserves_missing_cycles_and_uncertainty(
    cases: dict[str, Document], examples: Path
) -> None:
    d = cases["alternating"]
    assert [r["cycle"] for r in d["coverage"] if r["status"] == "gap"] == [0, 3]
    local = d["local"]
    assert [v["double_phase"] for v in local["visits"]] == [0, 0.5, 0.5, 0, 0, 0.5, 0, 0.5]
    a = local["parity"]
    assert a["z"] > 4 and a["period_days"] == 4
    assert a["difference"] == pytest.approx(1700, rel=0.15)
    assert a["sigma"] >= math.hypot(a["odd"]["sigma"], a["even"]["sigma"])
    b = analyze(examples / "alternating/spec.json", CLOCK, error=0.06, trials=39)["local"]["parity"]
    assert 7 in b["uncertain_cycles"] and b["z"] is None and b["difference"] is None


def test_displaced_secondary_and_signed_family(cases: dict[str, Document]) -> None:
    g = cases["binary"]["scan"]
    assert g["secondary"]["phase"] == pytest.approx(0.67, abs=0.02)
    assert g["bright"]["phase"] == pytest.approx(0.29, abs=0.02)
    assert g["same_width"]["bright"]["score"] < 0 < g["same_width"]["dip"]["score"]
    assert g["other"]["sector_only_ppm"] < 0 < g["other"]["depth"]
    assert g["primary"]["score"] > g["same_width"]["dip"]["score"]
    assert {p["scale"] for p in g["points"]} == {0.5, 1, 1.5}
    for point in g["points"]:
        assert point["cycles"] >= 2
        assert point["limit"] == pytest.approx(g["threshold"] * point["sigma"])
    maximum = max(abs(p["score"]) for p in g["points"])
    assert len(g["nulls"]) == 4
    for a in g["nulls"]:
        assert len(a["maxima"]) == 39
        assert a["tail"]["rank"] == (1 + sum(x >= maximum for x in a["maxima"])) / 40


def test_projected_scan_matches_direct_joint_fit(
    examples: Path, cases: dict[str, Document]
) -> None:
    d = load(examples / "binary/spec.json")
    epoch = float(Decimal("2457005") - Decimal(d.origin))
    phase = ((d.time - epoch) / 2) % 1
    point = cases["binary"]["scan"]["secondary"]
    use = np.minimum(phase, 1 - phase) > 0.75 / 16 + d.exposure / 4
    box = np.abs(phase - point["phase"]) <= point["scale"] / 32
    theta = phase * math.tau
    design = np.column_stack(
        (
            np.ones(len(phase)),
            [v["sector"] for v in d.rows],
            np.sin(theta),
            np.cos(theta),
            np.sin(2 * theta),
            np.cos(2 * theta),
            -box.astype(float),
        )
    )
    x = design[use] * np.sqrt(d.weight[use, None])
    y = d.flux[use] * np.sqrt(d.weight[use])
    assert point["depth"] == pytest.approx(np.linalg.lstsq(x, y, rcond=None)[0][-1])
    assert point["sigma"] == pytest.approx(math.sqrt(np.linalg.inv(x.T @ x)[-1, -1]))
    assert scan(d, epoch, 2, 3, 39, [4, 12, 36], 1771) == cases["binary"]["scan"]


def test_drop_scores_respect_expected_information(cases: dict[str, Document]) -> None:
    weak = cases["weak"]["local"]
    for item in weak["drop_visit"] + weak["drop_sector"]:
        assert item["expected_score"] == pytest.approx(
            weak["pooled"]["score"] * math.sqrt(1 - item["weight"])
        )
        assert abs(item["contrast_z"]) < 3
    artifact = cases["artifact"]["local"]
    for name, value in [("drop_visit", 4), ("drop_sector", 1)]:
        drop = max(artifact[name], key=lambda r: r["contrast_z"])
        assert drop["group"] == value and drop["contrast_z"] > 10
        assert drop["retained"]["score"] < 3 < drop["expected_score"]


def test_held_out_prediction_and_activity(cases: dict[str, Document]) -> None:
    for name, winner, loser in [
        ("wave", "wave", "dip"),
        ("graze", "dip", "wave"),
        ("active", "combined", "dip"),
        ("active", "combined", "wave"),
    ]:
        v = cases[name]["variability"]
        assert v["scores"][winner] < v["scores"][loser]
        assert len(v["folds"]) == 8
    active = cases["active"]
    assert active["variability"]["evolution"]["gain"] > 10
    assert active["variability"]["waves"][-1]["amplitudes"][0] == pytest.approx(1150, rel=0.15)
    assert max(v["bump"] for v in active["local"]["visits"]) > 5
    assert active["explanations"][3]["name"] == "Planet and active regions"


def test_held_cycle_cannot_change_training(cases: dict[str, Document], examples: Path) -> None:
    d = load(examples / "graze/spec.json")
    epoch = float(Decimal("2457005") - Decimal(d.origin))
    before = cases["graze"]["variability"]["folds"][0]
    for row in d.rows:
        if abs((row["day"] - epoch) / 2 - before["cycle"]) < 0.5:
            row["raw"] *= 1.1
    d.flux[:] = np.array([r["raw"] for r in d.rows]) * 1e6
    after = compare(d, epoch, 2, 3, None, cases["graze"]["local"]["visits"])["folds"][0]
    for label, fit in before["models"].items():
        new = after["models"][label]
        assert new["test"] > fit["test"]
        for key in ("training", "period", "flat"):
            assert new[key] == fit[key]


def test_reference_overlap_retains_multiple_classes(
    examples: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = examples / "graze/spec.json"
    data = load(path)
    fit = dict(
        orbit=dict(radius_earth=[11.4, 11.8, 12.1], warnings=[]),
        prior="test",
        warnings=[],
        intervals=dict(k=[0.08, 0.09, 0.10]),
    )
    host = dict(name="A", star={}, prior_sensitive=False, fraction=1, fits=[fit])
    result = dict(
        specification=data.spec,
        sectors=data.sectors,
        status="fixture",
        assumptions=dict(hosts=[host], band="test", sha256="test"),
    )
    monkeypatch.setattr("missing_light.vet_evidence.physical", lambda *args: result)
    report = sizes(data, path, CLOCK, path, "unknown")
    assert len(report["hosts"][0]["overlap"]) == 3 and report["mass"] is None
    result["specification"] = "changed"
    with pytest.raises(CaseError, match="changed"):
        sizes(data, path, CLOCK, path, "unknown")


def test_single_cycle_and_empty_scan(examples: Path, tmp_path: Path) -> None:
    root = examples / "binary"
    spec = json.loads((root / "spec.json").read_text())
    table = json.loads((root / "sector-0.json").read_text())
    table["samples"] = table["samples"][:288]
    (tmp_path / "sector-0.json").write_text(json.dumps(table))
    spec["sources"] = spec["sources"][:1]
    path = tmp_path / "spec.json"
    path.write_text(json.dumps(spec))
    d = analyze(path, CLOCK, trials=39)
    assert len(d["local"]["visits"]) == 1
    assert d["local"]["drop_sector"][0]["retained"] is None
    assert not d["scan"]["points"] and d["scan"]["threshold"] is None
    assert not d["variability"]["scores"]
    assert d["local"]["parity"]["z"] is None


def test_invalid_inputs_and_private_html(
    examples: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = examples / "quiet/spec.json"
    out = tmp_path / "comparison.html"
    args = ["vet", str(path), "--clock", *CLOCK, "--html", str(out), "--json", "--trials", "39"]
    for flags in [["--blocks", "4", "4"], ["--period-error", "nan"], ["--rotation-days", "-1"]]:
        assert main(args + flags) == 2
        assert json.loads(capsys.readouterr().out)["status"] == "failed"
        assert not out.exists()
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["version"] == "vet/1"
    before = out.read_bytes()
    assert b"@JS@" not in before and b"@CSS@" not in before
    assert main(args) == 2 and out.read_bytes() == before
