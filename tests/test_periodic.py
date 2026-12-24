"""Check weighted profiles, sampling limits, aliases and fold provenance."""

import json
import math
import subprocess
import sys
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest
from astropy.timeseries import BoxLeastSquares  # type: ignore[import-untyped]

from missing_light.cli import main
from missing_light.evidence import CaseError, encode
from missing_light.periodic_cli import analyze
from missing_light.periodic_events import detail
from missing_light.periodic_inputs import Data, load
from missing_light.periodic_search import event_counts, membership, profile, proposed, search
from missing_light.trial_models import Orbit
from missing_light.variation_search import Boxes

ROOT = Path(__file__).parents[1]


@pytest.fixture
def spec(tmp_path: Path) -> Path:
    demo = tmp_path / "visits"
    subprocess.run(
        [sys.executable, str(ROOT / "examples/periodic_trial.py"), str(demo)], check=True
    )
    return demo / "search.json"


@pytest.fixture
def data(spec: Path) -> Data:
    d = load(spec)
    d.limits = replace(d.limits, hours=[1.92])
    return d


@pytest.mark.parametrize("p", [0.814, 1.71, 2.03])
def test_weighted_profile_and_sweep(data: Data, p: float) -> None:
    h = 1.92
    b = Boxes(data.time, p, h / 24)
    actual = profile(data, p, h)
    counts = event_counts(b, data.time, p)
    scores = []
    responses = 0
    for k in range(b.size):
        dt = data.time - k * p / b.size
        phase = dt / p
        mask = b.at(k) > 0
        # Independent centred inequalities, except for floating-point boundary ties.
        offset = abs(dt - p * np.rint(phase))
        away = abs(offset - h / 48) > 1e-10
        np.testing.assert_array_equal(mask[away], offset[away] < h / 48)
        assert counts[k] == len(set(np.rint(phase[mask])))
        x = np.column_stack([np.ones(len(mask)), -mask.astype(float)])
        w = data.weight
        cov = np.linalg.inv(x.T @ (w[:, None] * x))
        sigma = math.sqrt(cov[1, 1])
        beta = cov @ x.T @ (w * data.flux)
        scores.append(beta[1] / sigma)
        planted = data.flux - data.limits.depth[0] * mask
        test = cov @ x.T @ (w * planted)
        responses += int(
            test[1] / sigma >= data.limits.threshold
            and data.limits.depth[0] / sigma >= data.limits.threshold
        )
    assert actual["peak"]["score"] == pytest.approx(max(scores), abs=1e-9)
    assert actual["responsive"] == responses


def test_drift_bound_and_density_guidance(data: Data) -> None:
    cfg = data.limits
    grid = cfg.grid(data.span, len(data.time))
    assert (grid[0]["period"], grid[-1]["period"]) == cfg.periods
    for a, b in pairwise(grid):
        p = (a["period"] + b["period"]) / 2
        drift = (b["period"] - p) * (math.ceil(data.span / p) + 1) * 24
        assert drift <= a["drift_hours"] + 1e-10
        assert drift <= min(cfg.hours) * cfg.drift + 1e-10
    narrow = replace(cfg, density=(0.6, 20.0))
    assert len(narrow.grid(data.span, len(data.time))) > len(grid)
    lo, hi = cfg.guide(1.7)
    assert lo and hi and lo < hi
    grazing = Orbit(1.7, 0, 0.05, 1.04, 1.4, 1)
    assert grazing.duration * 24 < lo
    assert hi * math.sqrt((1 - 0.7) / (1 + 0.7)) < lo
    wide = replace(cfg, hours=[1.0, 6.0])
    assert wide.grid(10.0, 50)[0]["excluded_hours"] == [6.0]
    with pytest.raises(CaseError, match="limits"):
        replace(cfg, hours=[0.01]).grid(500.0, 40000)


def test_off_grid_recovery_and_library(data: Data) -> None:
    result = search(data)
    assert result["status"] == "unresolved candidate"
    leader = result["alternatives"][0]
    assert 1.713 not in {g["period"] for g in result["grid"]}
    assert abs(leader["period"] - 1.713) * data.span / 1.713 < 0.01
    assert abs(math.remainder(leader["epoch"] - 0.41, 1.713)) < 0.015
    assert {r["kind"] for r in result["alternatives"]} >= {"half", "double", "peak"}
    ref = BoxLeastSquares(data.time, data.flux, dy=data.weight**-0.5).power(
        [leader["period"]], 0.08, objective="snr", method="slow", oversample=50
    )
    assert leader["score"] == pytest.approx(float(ref.power[0]), rel=0.05)
    assert leader["loss_ppm"] == pytest.approx(3200, rel=0.12)


def test_contacts_include_gaps_and_missed_cycles(data: Data) -> None:
    clock = proposed(data, 1.713, 0.41, 1.92)
    info = detail(data, clock, None)
    events = {r["cycle"]: r for r in info["events"]}
    assert events[0]["status"] == "full" and events[0]["sensitive"]
    assert events[1]["status"] == "partial" and len(events[1]["sampled_hours"]) == 2
    assert events[2]["status"] == "missed" and not events[2]["sensitive"]
    assert events[6]["status"] == "missed" and not events[6]["sectors"]
    assert info["sectors"][0]["missed"] == 1
    assert events[0]["limit_ppm"] < events[1]["limit_ppm"]
    assert all(0 <= r["fraction"] <= 1 for r in events.values())
    assert sum(len(v["in_box"]) for v in events.values()) == membership(data, clock).sum()


def test_weighted_fold_has_exact_dates(data: Data) -> None:
    fit = proposed(data, 1.713, 0.41, 1.92)
    fold = detail(data, fit, None)["fold"]
    assert sorted(i for b in fold["orbit"] for i in b["indices"]) == list(range(len(data.time)))
    point = max(fold["transit"], key=lambda b: b["cycles"])
    ids = point["indices"]
    assert point["cycles"] > 2 and point["dominant_fraction"] < 1
    assert point["mean_ppm"] == pytest.approx(np.average(data.flux[ids], weights=data.weight[ids]))
    for i in ids:
        phase = fold["phase"][i]
        assert point["left"] <= phase < point["right"]
        assert fit["epoch"] + (fold["cycle"][i] + phase) * fit["period"] == pytest.approx(
            data.time[i]
        )
        assert float(data.rows[i]["jd"]) - 2457000 == pytest.approx(data.time[i], abs=1e-8)


@pytest.mark.parametrize("kind", ["alternating depths", "near-ratio pair"])
def test_two_to_one_alternatives(data: Data, kind: str) -> None:
    t = data.time
    data.flux = np.random.default_rng(555).normal(0, 500, len(t))
    if kind == "alternating depths":
        data.flux -= np.where(t % 2 < 1, 5000, 2900) * (abs(t % 1 - 0.36) < 0.04)
    else:
        data.flux -= 4900 * (abs(t % 1 - 0.36) < 0.04) + 3800 * (abs(t % 2.04 - 0.84) < 0.04)
    result = search(data)
    assert result["family"]["status"] == kind
    if kind == "near-ratio pair":
        primary = result["alternatives"][0]
        residual = next(r for r in result["alternatives"] if r["kind"] == "residual")
        assert residual["period"] == pytest.approx(2.04, abs=0.003)
        info = detail(data, residual, primary)
        assert info["masked"] == np.flatnonzero(membership(data, primary)).tolist()
        assert not set(info["masked"]).intersection(
            i for b in info["fold"]["orbit"] for i in b["indices"]
        )


def test_no_answer_is_distinct_from_sensitive_null(data: Data) -> None:
    data.flux = np.random.default_rng(33).normal(0, 1 / np.sqrt(data.weight))
    assert search(data)["status"] == "sensitive null"
    data.limits = replace(data.limits, depth=(1, 10000))
    assert search(data)["status"] == "insufficient coverage"
    data.limits = replace(data.limits, threshold=100)
    data.flux *= 4
    assert search(data)["status"] == "unresolved variability"


def test_empty_and_failed_run(spec: Path, capsys: pytest.CaptureFixture[str]) -> None:
    d = json.loads(spec.read_bytes())
    d["sources"][0]["mask"] = list(range(900))
    d["sources"] = d["sources"][:1]
    d["duration_hours"] = [2]
    spec.write_text(encode(d))
    report = analyze(spec, None)
    assert report["status"] == "insufficient coverage"
    assert not report["alternatives"] and report["limits"]["depth"] == (1800.0, 10000.0)
    d["sources"][0]["uncertainty_ppm"] = -2
    spec.write_text(encode(d))
    assert main(["periodic", str(spec), "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "failed"


def test_reject_duplicate_visit_and_mismatched_errors(spec: Path) -> None:
    d = json.loads(spec.read_bytes())
    d["sources"][1] = d["sources"][0]
    spec.write_text(encode(d))
    with pytest.raises(CaseError, match="sector"):
        load(spec)
    d["sources"][0]["uncertainty_ppm"] = [120]
    spec.write_text(encode(d))
    with pytest.raises(CaseError, match="every"):
        load(spec)


def test_private_report(spec: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    d = json.loads(spec.read_bytes())
    for source in d["sources"]:
        path = spec.parent / source["table"]
        table = json.loads(path.read_bytes())
        table["target"] = "</script><script>bad()</script>"
        path.write_text(encode(table))
    d["duration_hours"] = [1.92]
    spec.write_text(encode(d))
    out = tmp_path / "inspect.html"
    args = ["periodic", str(spec), "--clock", "2457000.41", "1.713", "1.92", "--html", str(out)]
    assert main([*args, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["alternatives"][-1]["kind"] == "proposed"
    report = out.read_text(encoding="utf-8")
    assert "<script>bad" not in report and "@JS@" not in report
    assert main(args) == 2
    assert out.read_text(encoding="utf-8") == report


def test_correlation_screen_keeps_crossings(data: Data) -> None:
    noise = np.random.default_rng(2303).normal(0, 1 / np.sqrt(data.weight))
    for j in range(1, len(noise)):
        if data.time[j] - data.time[j - 1] < 0.03:
            noise[j] = 0.8 * noise[j - 1] + 0.6 * noise[j]
    data.flux = noise
    data.limits = replace(data.limits, periods=(1.1, 2.9))
    result = search(data)
    assert result["threshold_crossed"] and result["alternatives"]
    assert result["noise"]["lag_one"] > 0.6
    assert result["status"] == "unresolved variability"
    data.limits = replace(data.limits, threshold=20, depth=(9000, 10000))
    result = search(data)
    assert not result["threshold_crossed"]
    assert result["status"] == "unresolved variability"


def test_constant_series_cannot_validate_noise(data: Data) -> None:
    data.flux[:] = 0
    result = search(data)
    assert result["noise"]["lag_one"] is None
    assert result["status"] == "insufficient coverage"
