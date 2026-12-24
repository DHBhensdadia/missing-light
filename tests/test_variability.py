"""Independent reference fits, contamination controls and activity diagnostics."""

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from missing_light.activity import Stream, flares, rotation, scatter_curve
from missing_light.cli import main
from missing_light.evidence import CaseError, Observation, encode
from missing_light.trial_design import build
from missing_light.variability import audit
from missing_light.variation_models import exponential, shared
from missing_light.variation_search import Boxes, design, reductions, search, sensitivity

ROOT = Path(__file__).parents[1]
GRID = dict(periods=[1.0], hours=2.4, threshold=7)


@pytest.mark.parametrize("mask", [set(), {4, 5, 6}])
def test_gp_matches_dense_conditioning(mask: set[int]) -> None:
    time = np.cumsum(np.random.default_rng(5).uniform(0.006, 0.015, 30))
    y = np.random.default_rng(42).normal(1, 0.002, 30)
    data = Stream.make(time.tolist(), y.tolist(), 1, mask)
    tau = 0.1
    sigma = 0.002
    fit = exponential(data, tau, sigma)
    k = sigma**2 * np.exp(-abs(time[:, None] - time) / tau)
    u = data.keep
    a = k[u][:, u] + data.white**2 * np.eye(int(u.sum()))
    mean = k[:, u] @ np.linalg.solve(a, data.flux[u])
    cov = k - k[:, u] @ np.linalg.solve(a, k[u])
    np.testing.assert_allclose(mean, fit.baseline, atol=1e-14)
    assert fit.uncertainty is not None
    np.testing.assert_allclose(np.sqrt(np.diag(cov)), fit.uncertainty, atol=1e-14)
    expected = data.flux[u] @ np.linalg.solve(a, data.flux[u]) + np.linalg.slogdet(a)[1]
    assert fit.diagnostics["deviance"] == pytest.approx(expected)


def test_gp_resets_across_breaks() -> None:
    t = np.r_[np.arange(40), np.arange(500, 540)] / 100
    y = np.ones(len(t))
    y[39] += 0.1
    s = Stream.make(t.tolist(), y.tolist(), 1, set())
    assert not np.any(exponential(s, 5, 0.05).baseline[40:])


def test_noise_scaling_and_sparse_coverage() -> None:
    t = np.arange(12000) / 120
    y = np.random.default_rng(987).normal(1, 1e-3, len(t))
    data = Stream.make(t.tolist(), y.tolist(), 1, set())
    bins = scatter_curve(data, 2)
    assert len(bins) == 5
    for item in bins:
        assert item["supported"]
        assert item["ppm"] / item["white_ppm"] == pytest.approx(1, abs=0.18)
    sparse = scatter_curve(Stream.make(t[:100].tolist(), y[:100].tolist(), 1, set()), 2)
    assert sparse[-1]["ppm"] is None and not sparse[-1]["supported"]


def test_spot_alias_reverses_between_segments() -> None:
    t = np.arange(2000) / 100.0
    y = 1 + 0.01 * np.sin(2 * math.pi * t / np.where(t < 10, 2, 1))
    t[1000:] += 2.0
    data = Stream.make(t.tolist(), y.tolist(), 1, set())
    result = rotation(data, 0.45, 5.0)
    a, b, c = result["alternatives"]
    short, long = (a, b) if result["period"] > 1.5 else (b, c)
    assert long["period"] == pytest.approx(2, abs=0.04)
    assert short["segments"][1] > 0.95 and short["segments"][0] < 0.05
    assert long["segments"][0] > 0.95 and long["segments"][1] < 0.05
    assert long["correlation"] > 0.95


def test_flare_recovery_and_short_misses() -> None:
    y = np.random.default_rng(53).normal(1, 0.0004, 1500)
    for i in (125, 730):
        y[i : i + 4] += [0.02, 0.01, 0.005, 0.002]
    data = Stream.make((np.arange(len(y)) / 100).tolist(), y.tolist(), 1, set())
    result = flares(data, 840.0)
    assert [e["index"] for e in result["events"]] == [125, 730]
    assert result["intervals_days"] == pytest.approx([6.05])
    short, long = result["trials"][-2:]
    assert short["missed"] > long["missed"] and long["recovered"] > 30
    assert result == flares(data, 840.0)
    with pytest.raises(CaseError):
        flares(data, 1600)


@pytest.mark.parametrize("period", [0.93, 1.0, 1.121])
def test_circular_boxes_agree_with_direct_sums(period: float) -> None:
    rng = np.random.default_rng(54)
    t = np.r_[rng.uniform(0, 7, 100), 0.0, period - 0.025, period - 0.05]
    values = rng.normal(size=len(t))
    windows = Boxes(t, period, 0.1)
    totals = windows.sums(values)
    for k in range(windows.size):
        assert totals[k] == pytest.approx(values @ windows.at(k), abs=1e-12)
        direct = np.abs(
            np.remainder(t - k * period / windows.size + period / 2, period) - period / 2
        )
        away = abs(direct - 0.05) > 1e-10
        assert np.array_equal(windows.at(k)[away], direct[away] < 0.05)


def test_joint_fit_matches_dense_profile_and_beats_sequential_bias() -> None:
    t = np.arange(800) / 100 + 0.002
    event = np.abs(t % 1 - 0.25) < 0.05
    y = 1 + 0.012 * np.sin(2 * np.pi * t) - 0.003 * event
    s = Stream.make(t.tolist(), y.tolist(), 1, set())
    q = design(t, 1.0)
    peak = search(s, s.flux, GRID, q)
    direct = np.column_stack([q, -event.astype(float)])
    beta = np.linalg.lstsq(direct, s.flux, rcond=None)[0]
    assert peak["period"] == 1 and peak["epoch"] == pytest.approx(0.25)
    assert peak["depth_ppm"] == pytest.approx(beta[-1] * 1e6)
    assert peak["depth_ppm"] == pytest.approx(3000)
    seq = search(s, s.flux - q @ (q.T @ s.flux), GRID)
    assert seq["depth_ppm"] < 2500


def reference(name: str, y: list[float]) -> Observation:
    data = json.loads((ROOT / "examples/window.json").read_bytes())
    data.update(
        target=name,
        source_sha256=None,
        samples=[
            dict(cadence=i, row=i, time=str(i / 100), flux=v, quality=0) for i, v in enumerate(y)
        ],
    )
    return Observation.parse(encode(data).encode())


def test_shared_eclipse_cannot_define_mode() -> None:
    t = np.arange(800) / 100
    event = abs(t % 1 - 0.32) < 0.05
    common = 0.001 * np.sin(2 * np.pi * t / 1.9)
    guide = 1 + common
    bad = guide - event * 0.02
    y = guide - event * 0.006
    s = Stream.make(t.tolist(), y.tolist(), 1, set(np.flatnonzero(event).tolist()))
    target = reference("target", y.tolist())
    fit = shared(
        s,
        target,
        [reference("guide", guide.tolist()), reference("blend", bad.tolist())],
        [reference("held", bad.tolist())],
    )
    assert fit.diagnostics["reference_count"] == 1 and fit.diagnostics["improves_validation"]
    assert fit.diagnostics["references"][0]["held_out"]
    assert fit.diagnostics["references"][2]["reason"] == "Possible shared eclipse"
    corrected = s.flux - fit.baseline
    assert np.mean(corrected[~event]) - np.mean(corrected[event]) == pytest.approx(
        0.006, abs=0.00001
    )
    failed = shared(s, target, [target, reference("missing", guide[:-1].tolist())], [])
    assert failed.diagnostics["reason"]
    rows = reductions(s, GRID, dict(period=1.9), failed)
    assert rows["shared"]["status"] == "unavailable"
    assert sensitivity(rows)["completed"] == 5


def test_no_events_or_rotation_support() -> None:
    data = Stream.make([i / 100 for i in range(30)], [1.0] * 30, 1, set())
    assert rotation(data, 0.5, 5.0)["period"] is None
    assert search(data, data.flux, GRID)["period"] is None
    assert all(not r["attempted"] for r in flares(data, 600)["trials"])
    with pytest.raises(CaseError):
        Stream.make(data.time.tolist(), data.flux.tolist(), 0.01, set())


def test_audit_repeats_selection_and_counts_joint_family(tmp_path: Path) -> None:
    demo = tmp_path / "demo"
    subprocess.run([sys.executable, str(ROOT / "examples/transit_trial.py"), str(demo)], check=True)
    study = tmp_path / "study"
    build(demo / "trial.json", study)
    report = audit(study, 0.5, (0.3, 4.0))
    summary = report["summary"]
    assert summary["eligible"] == 2 and summary["controls"] == 8
    assert summary["methods"]["joint"]["recovered"] == 2
    assert summary["methods"]["shared"]["eligible"] == 0
    assert summary["methods"]["short_gp"]["median_retained_percent"] < 20
    assert any(t["family"]["injected"]["reversal"] for t in report["targets"])
    assert summary["family_alerts"] >= max(r["alerts"] for r in summary["methods"].values())
    assert summary["methods"]["sequential"]["median_seconds"] > 0
    sparse = audit(study, 0.01, (0.3, 4.0))
    assert sparse["summary"]["eligible"] == 0
    assert all(t["status"] == "unsupported" and t["reason"] for t in sparse["targets"])
    with pytest.raises(CaseError):
        audit(study, 0, (0.3, 4.0))
    (study / "truth.json").write_text("{}")
    with pytest.raises(CaseError, match="key"):
        audit(study, 0.5, (0.3, 4.0))


def test_cli_and_html(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    demo = tmp_path / "demo"
    subprocess.run([sys.executable, str(ROOT / "examples/active_star.py"), str(demo)], check=True)
    table = demo / "active.json"
    data = json.loads(table.read_bytes())
    data["target"] = "</script><script>unsafe()</script>"
    table.write_text(encode(data))
    html = tmp_path / "report.html"
    args = [
        "variability",
        "inspect",
        str(table),
        str(demo / "grid.json"),
        "--exposure-s",
        "600",
        "--gap-hours",
        "1",
        "--mask",
        "0.43",
        "1.2",
        "--comparison",
        str(demo / "guide.json"),
    ]
    assert main([*args, "--html", str(html), "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["summary"]["completed"] == 6
    assert len(result["flares"]["events"]) == 5
    joint = result["reductions"]["joint"]
    assert len(joint["in_box"]) == joint["samples"]
    assert result["source"] and result["metadata"]["flux_column"] == "SAP_FLUX"
    content = html.read_text(encoding="utf-8")
    assert "<script>unsafe" not in content and "@JS@" not in content
    assert main([*args, "--html", str(html)]) == 2
    assert main([*args, "--gap-hours", "nan"]) == 2
    assert html.read_text(encoding="utf-8") == content
