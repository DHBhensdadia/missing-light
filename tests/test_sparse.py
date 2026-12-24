"""Independent checks on sparse-event inference, timing paths and gap handling."""

import json
import math
import subprocess
import sys
from dataclasses import replace
from itertools import product
from pathlib import Path

import numpy as np
import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, encode
from missing_light.periodic_inputs import Data, load
from missing_light.sparse_aliases import connect
from missing_light.sparse_cli import analyze
from missing_light.sparse_events import Window, detect, segments
from missing_light.sparse_timing import paths, timing

CLOCK = ["2457000.75", "1.5", "2.4", "60"]


@pytest.fixture
def example(tmp_path: Path) -> Path:
    root = tmp_path / "sparse"
    subprocess.run(
        [sys.executable, str(Path(__file__).parents[1] / "examples/sparse_trial.py"), str(root)],
        check=True,
    )
    return root


@pytest.fixture
def data(example: Path) -> Data:
    return load(example / "pair.json")


def test_native_projection(data: Data) -> None:
    data.weight[::4] *= 0.2
    w = Window.around(data, segments(data)[0], 1.0, 0.2)
    assert w
    actual = w.fit(1.0, 0.1)
    assert actual
    x = np.column_stack([np.ones(len(w.time)), w.time, -w.column(1.0, 0.1)])
    design = x * np.sqrt(w.weight[:, None])
    beta = np.linalg.lstsq(design, w.flux * np.sqrt(w.weight), rcond=None)[0]
    cov = np.linalg.inv(design.T @ design)
    assert actual["depth_ppm"] == pytest.approx(beta[-1])
    assert actual["error_ppm"] == pytest.approx(math.sqrt(cov[-1, -1]))


def test_isolated_event_no_clock(example: Path) -> None:
    path = example / "pair.json"
    spec = json.loads(path.read_bytes())
    spec["sources"] = spec["sources"][:1]
    path.write_text(encode(spec), encoding="utf-8")
    d = analyze(path)
    assert len(d["events"]) == 1 and not d["aliases"]["modes"]
    event = d["events"][0]
    assert event["status"] == "isolated candidate"
    assert float(event["jd"]) == pytest.approx(2457001.0, abs=0.002, rel=0)
    assert event["left"] > 10 and event["right"] > 10
    assert event["alternative"]["delta_chi2"] > 6 and event["sigma_days"] > 0
    with pytest.raises(CaseError, match="ordered"):
        analyze(path, [1, 2])


def test_truncated_and_ramp(example: Path) -> None:
    partial = analyze(example / "partial.json")
    event = max(partial["events"], key=lambda e: e["score"])
    assert event["status"] == "missing later baseline"
    assert event["jd"] is None and event["sigma_days"] is None
    assert 1 < event["bounds"]["min_hours"] < 7.2
    assert 500 < event["bounds"]["min_depth_ppm"] < 3600
    assert not partial["aliases"]["modes"]
    data = load(example / "partial.json")
    data.flux = data.flux[::-1].copy()
    reverse = detect(data, segments(data))
    assert max(reverse["events"], key=lambda e: e["score"])["status"] == "missing earlier baseline"
    ramp = analyze(example / "ramp.json")
    rival = max(ramp["events"], key=lambda e: e["score"])
    assert rival["alternative"]["kind"] == "ramp"
    assert rival["status"] == "artifact alternative" and not rival["bounds"]


def test_long_event_and_boundary_artifacts(data: Data) -> None:
    data.limits = replace(data.limits, hours=[3.0, 7.2, 10.8])
    data.flux = np.random.default_rng(282).normal(0, 270, len(data.time))
    u = abs(data.time - 1.0) / 0.15
    data.flux -= 3100 * np.clip((1 - u) * 6, 0, 1) * (0.6 + 0.4 * np.sqrt(np.maximum(0, 1 - u * u)))
    events = detect(data, segments(data))["events"]
    best = max(events, key=lambda r: r["score"])
    assert best["status"] == "isolated candidate" and best["width"] == pytest.approx(0.3)
    data.flux[:] = 0
    data.flux[200] = -15000
    data.flux[data.time >= 7] -= 2500
    results = detect(data, segments(data))["events"]
    assert results and all(e["status"] != "isolated candidate" for e in results)


def test_distinct_modes_and_coverage(data: Data) -> None:
    runs = segments(data)
    d = detect(data, runs)
    family = connect(data, runs, d["events"])
    twelve, six, four = family["modes"]
    assert [v["period_days"] for v in family["modes"]] == pytest.approx([12, 6, 4])
    assert twelve["status"] == four["status"] == "retained"
    assert six["status"] == "challenged" and six["penalty"] > 0
    assert six["past"][0]["status"] == "sensitive absence"
    assert len(six["past"][0]["tests"]) == 17
    assert [r["status"] for r in four["past"]] == ["gap", "gap"]
    assert four["penalty"] == 0
    assert float(four["future"][0]["end"]) < float(twelve["future"][0]["start"])
    assert float(twelve["future"][0]["center"]) == pytest.approx(2457025.0, abs=0.003, rel=0)
    assert four["future"][-1]["half_days"] > four["future"][0]["half_days"]
    a, b = d["events"]
    assert six["sigma_days"] == pytest.approx(math.hypot(a["sigma_days"], b["sigma_days"]) / 2)
    data.limits = replace(data.limits, periods=(4.0, 12.0))
    assert len(connect(data, runs, d["events"])["modes"]) == 3


@pytest.mark.parametrize("change", ["weak", "mask", "present"])
def test_no_penalty_without_clear_absence(example: Path, change: str) -> None:
    p = example / "pair.json"
    plan = json.loads(p.read_bytes())
    middle = plan["sources"][1]
    if change == "weak":
        middle["uncertainty_ppm"] = 30000
    elif change == "mask":
        middle["mask"] = list(range(170, 231))
    else:
        table = example / middle["table"]
        visit = json.loads(table.read_bytes())
        for row in visit["samples"]:
            if abs(float(row["time"]) - 7) < 0.044:
                row["flux"] -= 0.003
        table.write_text(encode(visit), encoding="utf-8")
    p.write_text(encode(plan), encoding="utf-8")
    mode = analyze(p)["aliases"]["modes"][1]
    assert mode["status"] == "retained"
    expected = dict(weak="insufficient support", mask="gap", present="dip present")
    assert mode["past"][0]["status"] == expected[change]


def test_unsupported_anchors_and_bounds(data: Data) -> None:
    runs = segments(data)
    a, b = detect(data, runs)["events"]
    assert not connect(data, runs, [a, dict(b, depth_ppm=20)])["modes"]
    short = dict(a, status="missing later baseline")
    with pytest.raises(CaseError, match="anchors"):
        connect(data, runs, [short, b], [1, 2])
    data.limits = replace(data.limits, hours=[0.01], drift=0.01)
    with pytest.raises(CaseError, match="Narrow"):
        detect(data, runs)


@pytest.mark.parametrize("cycles", [[0, 1, 2, 3], [0, 1, 3, 4]])
def test_paths_against_exhaustive_search(cycles: list[int]) -> None:
    scores = np.random.default_rng(351).normal(size=(3, 4, 5))
    rigid, free, linear, path = paths(scores, cycles)
    allowed = [
        seq
        for seq in product(range(5), repeat=4)
        if all(abs(seq[i + 1] - seq[i]) <= 2 * (cycles[i + 1] - cycles[i]) for i in range(3))
    ]
    for c, m in enumerate(scores):
        assert free[c] == pytest.approx(
            max(sum(m[i, j] for i, j in enumerate(seq)) / 2 for seq in allowed)
        )
        assert free[c] >= rigid[c] - 1e-12
    assert tuple(path) in allowed and tuple(linear) in allowed
    assert free[0] == pytest.approx(sum(scores[0, i, j] for i, j in enumerate(path)) / 2)


def assert_replay(first: object, second: object, field: str = "") -> None:
    # Last bits of the matrix products can differ even with identical noise draws.
    if isinstance(first, dict):
        assert isinstance(second, dict) and first.keys() == second.keys()
        for key, value in first.items():
            assert_replay(value, second[key], key)
    elif isinstance(first, list):
        assert isinstance(second, list)
        for a, b in zip(first, second, strict=True):
            assert_replay(a, b, field)
    elif isinstance(first, float) and field in {
        "depth_ppm",
        "error_ppm",
        "score",
        "scores",
        "regular_depth_ppm",
        "regular_score",
        "flexible_score",
        "gain",
        "regular_q95",
        "flexible_q95",
        "lag_one",
    }:
        assert isinstance(second, float)
        np.testing.assert_allclose(second, first, rtol=1e-12, atol=1e-12, equal_nan=False)
    else:
        assert first == second


def test_timing_controls_and_gaps(example: Path) -> None:
    data = load(example / "timing.json")
    runs = segments(data)
    r = timing(data, runs, CLOCK, 128, 168)
    assert_replay(r, timing(data, runs, CLOCK, 128, 168))
    assert r["status"] == "timing candidate" and r["gain"] > 5
    np.testing.assert_allclose(
        [v["offset_min"] for v in r["cycles"]], [0, 30, 60, 30, 0, -30, -60, -30], atol=7.5
    )
    for test in r["controls"].values():
        assert test["flexible_alerts"] >= test["regular_alerts"]
        assert test["gain_p"] <= 0.05 and test["regular_train_p"] <= 0.05
    limited = timing(data, runs, ["2457000.75", "8", "2.4", "60"], 32, 58)
    assert limited["status"] == "insufficient timing support"
    with pytest.raises(CaseError, match="clock"):
        timing(data, runs, [*CLOCK[:3], "120"], 128, 168)


def test_red_noise_does_not_promote_a_path(example: Path) -> None:
    d = load(example / "timing.json")
    noise = np.random.default_rng(571).normal(0, 270, len(d.rows))
    for k in range(1, len(noise)):
        noise[k] = 0.85 * noise[k - 1] + 0.527 * noise[k]
    d.flux = noise
    d.limits = replace(d.limits, threshold=3.5)
    r = timing(d, segments(d), CLOCK, 128, 168)
    assert r["lag_one"] > 0.5 and r["status"] == "unresolved variability"


def test_wider_noise_check(data: Data) -> None:
    # A short flank alone underestimates the persistence of this noise series.
    noise = np.random.default_rng(4683).normal(0, 270, 60000)[-1200:]
    for i in range(1, len(noise)):
        noise[i] = 0.72 * noise[i - 1] + math.sqrt(1 - 0.72**2) * noise[i]
    data.flux = noise
    events = detect(data, segments(data))["events"]
    assert any(e["lag_one"] < 0.5 < e["visit_lag_one"] for e in events)
    assert all(e["status"] == "unresolved variability" for e in events)


def test_too_few_in_event_exposures(example: Path) -> None:
    p = example / "pair.json"
    spec = json.loads(p.read_bytes())
    spec["sources"] = spec["sources"][:1]
    spec["duration_hours"] = [0.24]
    p.write_text(encode(spec), encoding="utf-8")
    result = analyze(p)
    assert result["visits"] > 0 and not result["valid_trials"]
    assert result["status"] == "insufficient coverage"


def test_cli_report(example: Path, capsys: pytest.CaptureFixture[str]) -> None:
    report = example / "inspect.html"
    args = [
        "sparse",
        str(example / "timing.json"),
        "--timing",
        *CLOCK,
        "--json",
        "--html",
        str(report),
    ]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["timing"]["status"] == "timing candidate"
    assert "sparse/1" in report.read_text(encoding="utf-8")
    assert main(args) == 2 and json.loads(capsys.readouterr().out)["status"] == "failed"
