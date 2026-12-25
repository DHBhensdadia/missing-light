"""Noise controls, independent covariance checks and exact-first recovery."""

import copy
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, digest, encode
from missing_light.periodic_inputs import load
from missing_light.periodic_search import search
from missing_light.physical_disk import profile
from missing_light.physical_events import Event
from missing_light.physical_fit import _scores
from missing_light.reliability_fit import intervals
from missing_light.reliability_noise import depth, predictive, prepare
from missing_light.reliability_priors import _ranking, assumptions, budget
from missing_light.reliability_score import _assignment, score
from missing_light.reliability_search import calibrate, resample, tail


@pytest.fixture(scope="module")
def example(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("reliability") / "simulated"
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path(__file__).parents[1] / "examples/reliability_trial.py"),
            str(root),
        ],
        check=True,
    )
    return root


def test_null_replays_all_branches(example: Path) -> None:
    path = example / "search.json"
    report = calibrate(path, ["raw", "linear", "cap-bright"], 3, [4, 12], 151)
    observed = report["observed"]
    assert (
        observed["branches"][0]["peak"]["score"] == search(load(path))["alternatives"][0]["score"]
    )
    for group in report["nulls"]:
        assert len(group["results"]) == 3 and len(group["branch_tails"]) == 3
        assert group["tail"]["resolution"] == 0.25
        for trial in group["results"]:
            assert len(trial["branches"]) == 3
            assert all(x["phases"] == observed["branches"][0]["phases"] for x in trial["branches"])
            assert trial["maximum"] == max(b["peak"]["score"] for b in trial["branches"])
    fewer = calibrate(path, ["raw"], 1, [12, 4], 151)
    assert (
        fewer["nulls"][1]["results"][0]["maximum"]
        == report["nulls"][2]["results"][0]["branches"][0]["peak"]["score"]
    )


def test_rank_resolution_ties_and_no_spliced_blocks() -> None:
    assert tail([1.0, 2.0, 3.0], 4.0)["rank"] == 0.25
    assert tail([1.0, 2.0, 3.0], 2.0)["exceedances"] == 2
    assert tail([1.0] * 19, 2.0)["wilson95"][1] == pytest.approx(0.16818, abs=0.0001)
    samples = resample(np.random.default_rng(1), np.arange(40, dtype=float), 5, 12)
    assert np.all(np.diff(samples.reshape(-1, 5), axis=1) == 1)
    with pytest.raises(CaseError, match="two blocks"):
        resample(np.random.default_rng(1), np.zeros(5), 3, 1)


def test_refuse_invalid_plans_and_short_segments(example: Path) -> None:
    path = example / "search.json"
    with pytest.raises(CaseError, match="distinct"):
        calibrate(path, ["raw", "raw"], 1, [4, 5], 1)
    with pytest.raises(CaseError, match="distinct"):
        calibrate(path, ["raw"], 3, [4, 4], 1)
    result = calibrate(path, ["linear"], 1, [20, 24], 1)
    assert result["nulls"][0]["tail"] and result["nulls"][1]["tail"] is None


@pytest.mark.parametrize("tau", [0.0, 8.0])
def test_whitening_matches_dense_likelihood_and_depth(tau: float) -> None:
    rng = np.random.default_rng(343)
    t = np.linspace(-3.0, 3.0, 95) + rng.normal(0, 0.003, 95)
    exp = np.full_like(t, 0.02)
    err = rng.uniform(150, 320, len(t))
    model = dict(k=0.075, b=0.55, hours=2.3, period_h=81.0, q=[0.36, 0.33], fraction=0.8)
    shape = profile(model, t, exp)
    peak = profile(model, np.zeros(1), np.array([1e-6]))[0]
    y = -shape + 170 + 40 * t + rng.normal(0, 200, len(t))
    v = prepare(Event(dict(noise_scale=2.0), t, exp, y, 0.5 / err, np.empty((len(t), 0))), tau)
    cov = np.outer(err, err) * (
        np.exp(-abs(t[:, None] - t[None, :]) * 60 / tau) if tau else np.eye(len(t))
    )
    precision = np.linalg.inv(cov)
    x = np.column_stack([np.ones_like(t), t, -shape / peak])
    variance = np.linalg.inv(x.T @ precision @ x)
    coef = variance @ x.T @ precision @ y
    d = depth([v], model, [3, 7, 90], 42)
    assert d["ppm"] == pytest.approx(coef[-1], abs=1e-8)
    assert d["sigma"] == pytest.approx(math.sqrt(variance[-1, -1]), abs=1e-8)
    assert d["blocks"][-1]["interval"] is None
    # The score's quadratic and linear terms must both use whitened quantities.
    design = x[:, :2]
    projected = (
        precision
        - precision @ design @ np.linalg.inv(design.T @ precision @ design) @ design.T @ precision
    )
    expected = (y + shape) @ projected @ (y + shape) - y @ projected @ y
    points = np.array([[math.log(0.075), math.asin(0.55 / 1.075), 1.0]])
    value = _scores([v], np.array([model["q"]]), 81.0, 2.3, 0.8, points)[0, 0]
    assert value == pytest.approx(expected, rel=1e-8)


def test_joint_envelope_and_wrong_model_replication() -> None:
    rng = np.random.default_rng(220)
    t = np.linspace(-3, 3, 150)
    k = rng.normal(0.08, 0.0001, 256)
    draws = dict(
        k=k,
        b=np.full_like(k, 0.4),
        hours=np.full_like(k, 2.5),
        axis=10 - 4 * k,
        q=np.tile([0.35, 0.4], (256, 1)),
    )
    interval = intervals(draws)
    assert interval["mass"] >= 0.95 and interval["covariance"][0][3] < 0
    y = -8000 * np.exp(-0.5 * (t / 0.65) ** 2)
    event = Event(
        dict(noise_scale=1.0, cycle=1), t, t * 0 + 0.03, y, t * 0 + 0.01, np.empty((len(t), 0))
    )
    report = predictive([prepare(event, 0.0)], draws, 72.0, 1.0, 220, 64)
    assert report["flagged"] and report["visits"][0]["metrics"]["energy"]["exceedances"] == 0


def test_population_sensitivity_and_correlated_budget(example: Path) -> None:
    report = assumptions(example / "paired.json", "Simulated star", "SAP_FLUX")
    ranking = report["ranking"]
    assert ranking["baseline"]["leaders"] == ["planet"]
    shifts = ranking["changes"]
    assert [s["reversal"] for s in shifts] == [False, True, False, True]
    boundary = math.log(0.65 / 0.35) / math.log(2.5)
    assert shifts[1]["regions"][0]["stop"] == pytest.approx(boundary)
    bad = copy.deepcopy(ranking)
    bad["changes"][1]["multipliers"]["binary"] = 0
    with pytest.raises(CaseError):
        _ranking(
            dict(
                reference="sim",
                hypotheses=bad["hypotheses"],
                alternatives=[
                    dict(name="rates", factor="binary_rate", multipliers=dict(planet=1, binary=0))
                ],
            )
        )
    rows = report["components"]
    test = budget(
        rows, {0.8: dict(k=np.array([0.085, 0.095])), 0.55: dict(k=np.array([0.115, 0.13]))}
    )
    assert test and test["variance"] == pytest.approx(np.sum(test["covariance"]), abs=1e-9)
    assert abs(test["variance"] - test["diagonal"]) > 0.001
    assert test["between"] > 0 and test["within"] > 0
    assert budget(rows, {}) is None
    with pytest.raises(CaseError, match="uncorrected"):
        assumptions(example / "paired.json", "Simulated star", "PDCSAP_FLUX")


def test_global_assignment_breaks_greedy_collision_and_exposes_ties() -> None:
    edge = dict(kind="exact", first_error_s=0, last_error_s=0)
    alias = dict(edge, kind="double")
    assert _assignment([{0: edge, 1: edge}, {0: edge}]) == [{1}, {0}]
    assert _assignment([{0: edge, 1: alias}, {0: alias}]) == [{0}, {-1}]
    assert _assignment([{0: edge}, {0: edge}]) == [{-1, 0}, {-1, 0}]


def test_frozen_recovery_and_bias(example: Path, tmp_path: Path) -> None:
    pred, key = example / "predictions.json", example / "answers.json"
    result = score(pred, key)
    assert result["overall"]["counts"] == dict(exact=2, harmonic=1, missed=1, uncertain=1)
    assert result["alerts"] == dict(assigned=3, unmatched=1)
    assert result["cases"][0]["signals"][1]["kind"] == "half"
    metrics = result["overall"]["parameters"]["k"]
    assert metrics["bias"] == pytest.approx(-0.0105)
    assert metrics["mae"] == pytest.approx(0.0145)
    assert metrics["truth"] == 4 and metrics["measured"] == 2 and metrics["unmeasured"] == 2
    assert metrics["coverage"] == 0.5 and metrics["recovered_and_covered"] == 0.25
    assert len(result["strata"]) == 4
    edited = tmp_path / "edited.json"
    edited.write_bytes(pred.read_bytes() + b" ")
    with pytest.raises(CaseError, match="frozen"):
        score(edited, key)


def test_duplicate_and_unresolved_truth(example: Path, tmp_path: Path) -> None:
    key = json.loads((example / "answers.json").read_bytes())
    predictions = json.loads((example / "predictions.json").read_bytes())
    alerts = predictions["cases"][0]["alerts"]
    alerts.append(dict(alerts[0], id="duplicate"))
    key["cases"][2]["end_bjd"] = "2457001.5"
    raw = encode(predictions).encode()
    key["submission_sha256"] = digest(raw)
    a, b = tmp_path / "pred.json", tmp_path / "truth.json"
    a.write_bytes(raw)
    b.write_text(encode(key))
    result = score(a, b)
    assert result["alerts"]["ambiguous"] == 2
    assert result["overall"]["counts"]["short span"] == 1
    assert result["overall"]["parameters"]["k"]["coverage"] is None
    key["cases"].pop()
    b.write_text(encode(key))
    with pytest.raises(CaseError, match="matching target"):
        score(a, b)


def test_cli_and_private_output(
    example: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page = tmp_path / "run.html"
    cmd = [
        "reliability",
        "score",
        str(example / "predictions.json"),
        str(example / "answers.json"),
        "--json",
        "--html",
        str(page),
    ]
    assert main(cmd) == 0
    assert json.loads(capsys.readouterr().out)["mode"] == "score"
    contents = page.read_text()
    assert "reliability/1" in contents and "@JS@" not in contents and "@CSS@" not in contents
    assert main(cmd) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "failed"
    assert page.read_text() == contents


def test_joint_fit_on_resolved_example(example: Path, tmp_path: Path) -> None:
    from missing_light.reliability_fit import audit

    plan = json.loads((example / "train.json").read_bytes())
    plan["sources"] = plan["sources"][:1]
    first = plan["sources"][0]
    first["table"] = str(example / first["table"])
    path = tmp_path / "visits.json"
    path.write_text(encode(plan))
    scenario = json.loads((example / "paired.json").read_bytes())
    scenario["components"] = scenario["components"][:2]
    assumptions_path = tmp_path / "scenario.json"
    assumptions_path.write_text(encode(scenario))
    audit_result = audit(path, ["2457001", "3.2", "2.7"], 10, [3, 7], 2131, assumptions_path)
    iid, coloured = audit_result["fits"]
    for entry in (iid, coloured):
        assert entry["status"] == "conditional fit"
        assert sum(row["weight"] for row in entry["families"]) == pytest.approx(1)
        assert entry["intervals"]["marginal"]["k"][1] == pytest.approx(0.09, abs=0.004)
        assert entry["predictive"]["replicas"] == 128
    assert coloured["depth"]["sigma"] > iid["depth"]["sigma"]
    assert audit_result["budgets"][0]["budget"]["geometric_mean_earth"] > 8
