"""Synthetic light curves, identifiability failures and independent numerical checks."""

import hashlib
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, Document
from missing_light.light_cli import perform
from missing_light.light_eclipses import combine
from missing_light.light_phase import analyze, fit, read, solve
from missing_light.light_profiles import analyze as challenge
from missing_light.light_profiles import compare
from missing_light.light_shapes import disk, ring, tail


@pytest.fixture(scope="module")
def root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("orbit") / "synthetic observations"
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path(__file__).parents[1] / "examples/light_trial.py"),
            str(folder),
        ],
        check=True,
    )
    return folder


def load(root: Path, name: str) -> Document:
    obj: Document = json.loads((root / (name + ".json")).read_bytes())
    return obj


@pytest.fixture(scope="module")
def curves(root: Path) -> Document:
    return analyze(load(root, "phase"), root / "phase.json")


@pytest.fixture(scope="module")
def shapes(root: Path) -> Document:
    return challenge(load(root, "profiles"), root / "profiles.json")


def test_phase_recovers_harmonics(curves: Document) -> None:
    assert len(curves["stable"]) == 4
    for f in curves["fits"]:
        assert f["count"] == len(f["cadences"]) == sum(v["count"] for v in f["bins"])
        assert len(f["design"]) == len(f["design_coefficients"])
        for v, truth in zip(f["components"], [330.0, 121.0, 180.0, 720.0], strict=True):
            assert abs(v["value"] - truth) < 3 * v["error"]
            assert v["omission"][0] > 0 and v["gain"] > 10
        assert np.linalg.eigvalsh(f["covariance"]).min() > 0


def test_phase_bins_are_for_display_only(curves: Document) -> None:
    f = curves["fits"][0]
    used = []
    for v in f["bins"]:
        used += v["indices"]
        assert np.mean([f["corrected_ppm"][j] for j in v["indices"]]) == pytest.approx(v["flux"])
    assert sorted(used) == list(range(len(f["cadences"])))


def test_exact_rotation_alias(root: Path) -> None:
    plan = load(root, "phase")
    plan["rotation_days"] = plan["period_days"]
    f = analyze(plan, root / "x")
    assert f["stable"] == ["Occultation"]
    assert all("stellar" in c["reason"] for c in f["fits"][0]["components"][:3])


def test_quiet_or_sparse(root: Path) -> None:
    c, _ = read(load(root, "phase"), root / "x")
    quiet = c._replace(y=np.zeros(len(c.t)))
    assert not any(v["supported"] for v in fit(quiet, 2)["components"])
    small = c._replace(t=c.t[:28], y=c.y[:28])
    assert fit(small, 1)["reason"]
    assert solve(np.ones((9, 2)), np.arange(9.0), 1.0) is None


def test_delete_orbit_matches_direct_regression(root: Path, curves: Document) -> None:
    f = curves["fits"][0]
    c, _ = read(load(root, "phase"), root / "x")
    cycles = np.floor(c.t / c.period + 0.15)
    vals = []
    for k in np.unique(cycles):
        keep = cycles != k
        reduced = c._replace(
            t=c.t[keep], y=c.y[keep], cadences=[v for j, v in enumerate(c.cadences) if keep[j]]
        )
        vals.append(fit(reduced, 1)["components"][0]["value"])
    assert f["components"][0]["omission"] == pytest.approx([min(vals), max(vals)])


def test_depth_order_and_uncertainty(root: Path) -> None:
    for label, deeper in [("binary", "A"), ("twins", None)]:
        result = analyze(load(root, label), root / "x")["eclipses"]
        assert result["paired"] == 7 and result["deeper"] == deeper
        assert abs(result["phase"][0] - 0.475) < 0.0003
        for k, width in [("A", 180.0), ("B", 144.0)]:
            assert abs(result["summary"][k]["duration"][0] - width) < 1.5
            assert result["summary"][k]["offset"][1] > 0
        assert all(v["A"]["bjd_tdb"] < v["B"]["bjd_tdb"] for v in result["pairs"] if v["contrast"])


def test_missing_partner(root: Path) -> None:
    p = load(root, "binary")
    p["mask"] = [
        s["cadence"]
        for s in load(root, "binary-flux")["samples"]
        if abs(float(s["time"]) / 3 % 1 - 0.475) < 0.06
    ]
    study = analyze(p, root / "x")
    assert "Occultation" not in study["stable"]
    result = study["eclipses"]
    assert not result["deeper"] and result["paired"] == 0 and result["contrast"] is None
    assert result["summary"]["A"]["count"] == 7
    assert result["pairs"][0]["B"]["reason"]


def test_cycle_scatter_floors() -> None:
    assert combine([]) is None
    estimate = combine([[2.0, 0.1], [4.0, 0.1], [6.0, 0.1]])
    assert estimate and estimate[0] == pytest.approx(4) and estimate[1] > 1


def test_repeating_shape_controls(shapes: Document) -> None:
    assert shapes["repeated"] == [dict(name="Trailing tail", visits=["Tail north", "Tail south"])]
    assert [v["preference"] for v in shapes["visits"]] == [
        "Trailing tail",
        "Trailing tail",
        None,
        "Ring",
        "Extra dip",
        "Spot",
        "Recovery",
        "Comparison light",
    ]
    assert shapes["visits"][2]["fits"][0]["warnings"]
    for v in shapes["visits"]:
        for f in v["fits"]:
            for row in f["rows"]:
                assert len(row["model"]) == len(v["table"]["ppm"])
                assert row["delta"] >= 0 and row["score"] >= row["cost"]


def test_shape_integrals() -> None:
    assert disk(np.array([0.0, 0.6, 1.3]), 0.2, 0).tolist() == [1.0, 1.0, 0.0]
    x = np.linspace(-2, 2, 401)
    np.testing.assert_allclose(
        ring(x, 0.1, 0.3, 2.0, 35.0), ring(-x, 0.1, 0.3, 2.0, -35.0), atol=0.003
    )
    assert ring(np.array([0.0]), 0.1, 0, 2.0, 0.0)[0] < 0.65 * 0.55 * (4.0 - 1.3**2)
    x = np.linspace(-3.0, 10.0, 5001)
    assert np.trapezoid(tail(x, 0.22), x) == pytest.approx(1.0, abs=1e-5)


def test_baseline_sensitivity_and_direction(shapes: Document) -> None:
    table = deepcopy(shapes["visits"][0]["table"])
    table["ppm"].reverse()
    q = compare(table, None, 105, 2, 95, 0.11, 0.38)
    assert q["preference"] == "Leading tail"
    table["ppm"] = np.asarray(table["ppm"]) + 550 * (np.asarray(table["times"]) / 105) ** 2
    q = compare(table, None, 105, 2, 95, 0.11, 0.38)
    assert q["preference"] is None and q["sensitive"]


def test_short_window_and_bad_control(shapes: Document) -> None:
    table = shapes["visits"][0]["table"]
    assert compare(table, None, 105, 40, 95, 0.11, 0.38)["reason"]
    with pytest.raises(CaseError, match="same timed"):
        compare(table, dict(table, times=[0.0] * len(table["times"])), 105, 2, 95, 0.11, 0.38)


@pytest.mark.parametrize("fault", ["label", "window", "target", "product", "mask"])
def test_independence(root: Path, fault: str) -> None:
    p = load(root, "profiles")
    p["visits"] = p["visits"][:2]
    a, b = p["visits"]
    if fault == "label":
        b["name"] = a["name"]
    if fault == "window":
        b["bjd_tdb"] = a["bjd_tdb"]
    if fault == "target":
        p["target"] = "Different"
    if fault == "product":
        b["selection"] = a["selection"]
    if fault == "mask":
        a["selection"]["mask"] = [333333]
    with pytest.raises(CaseError):
        challenge(p, root / "x")


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("mask", [999999]),
        ("period_days", 0.15),
        ("noise_ppm", 0.0),
        ("kind", "observation"),
        ("target", "Another"),
        ("rotation_days", -2.0),
        ("widths_min", [10.0, 10.0]),
        ("exposure_s", 1000.0),
        ("epoch", 2457900),
        ("phase_b", 0.0),
    ],
)
def test_invalid_series(root: Path, key: str, value: object) -> None:
    with pytest.raises(CaseError):
        analyze(dict(load(root, "phase"), **{key: value}), root / "phase.json")


@pytest.mark.parametrize(
    ("key", "value"), [("format", "orbit/2"), ("clock", "UTC"), ("kind", None)]
)
def test_cli_error(
    root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], key: str, value: object
) -> None:
    file = tmp_path / "input.json"
    file.write_text(json.dumps(dict(load(root, "phase"), **{key: value})), encoding="utf-8")
    assert main(["light", str(file), str(tmp_path / "out"), "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]
    assert not (tmp_path / "out").exists()


def test_export_and_embedding(root: Path, tmp_path: Path) -> None:
    p = load(root, "binary")
    p["table"] = str(root / p["table"])
    file = tmp_path / "plan.json"
    file.write_text(json.dumps(p), encoding="utf-8")
    output = tmp_path / "out"
    result = perform(file, output)
    record = (output / "result.json").read_bytes()
    assert hashlib.sha256(record).hexdigest() == result["result_sha256"]
    assert json.loads(record)["input_sha256"] == hashlib.sha256(file.read_bytes()).hexdigest()
    page = (output / "report.html").read_text(encoding="utf-8")
    assert "Linear ●" in page and "Quadratic ■" in page
    assert "function plot(" in page and "light-result/1" in page and "@SERIES@" not in page
    with pytest.raises((CaseError, FileExistsError)):
        perform(file, output)
    assert (output / "result.json").read_bytes() == record
