"""Known occurrence, censored calibration and paired observing schedules."""

import hashlib
import json
import math
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, Document
from missing_light.population_cli import perform
from missing_light.population_forecast import coverage, detect, forecast
from missing_light.population_gap import _migration, control
from missing_light.population_inputs import validate
from missing_light.population_rates import estimate


@pytest.fixture(scope="module")
def example(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("population") / "two groups"
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path(__file__).parents[1] / "examples/population_trial.py"),
            str(folder),
        ],
        check=True,
    )
    perform(folder / "study.json", folder / "result")
    return folder


@pytest.fixture(scope="module")
def result(example: Path) -> Document:
    study: Document = json.loads((example / "result" / "result.json").read_bytes())
    return study


@pytest.fixture
def simple(result: Document) -> Document:
    p: Document = deepcopy(result["plan"])
    p.update(candidates=[], draws=1024, forecast=None)
    for g in p["groups"]:
        g.update(mass_log_sd=0, radius_log_sd=0)
    return p


def rates(plan: Document) -> Document:
    return estimate(validate(plan), np.random.SeedSequence(512))


def test_truth_recovery(result: Document, example: Path) -> None:
    truth = np.array(json.loads((example / "truth.json").read_bytes()))
    values = np.array([[c["rate"] for c in g["cells"]] for g in result["strata"]])
    assert np.mean((truth >= values[..., 0]) & (truth <= values[..., 2])) >= 0.8
    assert np.mean(abs(values[..., 1] / truth - 1)) < 0.2
    assert result["strata"][0]["weight"] == pytest.approx(230 / 340)
    assert result["allocation"]["mean_outside"] > 0


def test_false_and_intrinsic_gap(result: Document) -> None:
    cool, solar = result["strata"]
    for i in range(2):
        selection = cool["controls"][i]
        assert selection["observed"] > 0.4
        assert selection["stages"][0]["fraction"] > 0.02
        lo, _, hi = cool["profiles"][i]["contrast"]
        assert lo < 0 < hi
        assert solar["profiles"][i]["contrast"][0] > 0.2
        assert solar["controls"][i]["stages"][0]["fraction"] < 0.01


def test_isotropic_and_transit_equivalence(simple: Document) -> None:
    g = simple["groups"][0]
    g["recovery"][0] = [5000000, 10000000]
    cell = rates(simple)["strata"][0]["cells"][0]
    # Independent numerical integral in solar units over the log cell.
    p = np.geomspace(3, 7, 10001)
    r = np.geomspace(0.86, 1.118, 10001)
    transit = (
        (0.59 + 0.009168 * r.mean())
        * np.mean((365.2569 / p) ** (2 / 3))
        / 215.032
        / 0.61 ** (1 / 3)
    )
    assert cell["geometry"][1] == pytest.approx(transit, rel=1e-4)
    expected = 60000 * 0.5 * transit
    assert cell["effective_stars"][1] == pytest.approx(expected, rel=0.001)
    g.update(conditioning="isotropic")
    g["recovery"][0] = [round(transit * 5000000), 10000000]
    other = rates(simple)["strata"][0]["cells"][0]
    assert other["effective_stars"][1] == pytest.approx(expected, rel=0.001)
    assert other["rate"][1] == pytest.approx(cell["rate"][1], rel=0.01)


def test_parent_counts_weight_rates_only(simple: Document) -> None:
    before = rates(simple)
    simple["groups"][0]["eligible"] = 10**10
    after = rates(simple)
    assert before["strata"][0]["cells"] == after["strata"][0]["cells"]
    assert before["population"] != after["population"]
    assert after["population"]["cells"][0]["rate"][1] == pytest.approx(
        after["strata"][0]["cells"][0]["rate"][1], rel=0.001
    )


def test_zero_count_and_unsupported(simple: Document) -> None:
    simple["groups"][0]["recovery"][:3] = [None, [0, 200], [9, 10]]
    r = rates(simple)
    cells = r["population"]["cells"]
    assert all(c["rate"] is None for c in cells[:3])
    assert cells[3]["rate"][2] > 0
    assert r["strata"][0]["marginal"]["density"][0] is None
    assert r["strata"][1]["marginal"]["contrast"] is None
    assert "reason" in r["strata"][0]["controls"][0]
    assert "reason" in r["strata"][1]["controls"][0]


def test_unique_host_and_reliability(simple: Document) -> None:
    primary = dict(group="Cool dwarfs", radius_earth=1, probability=0.25, error_log_sd=0)
    alt = dict(primary, group="Solar analogues", probability=0.75)
    simple["candidates"] = [
        dict(id=str(i), period_days=3, reliability=0.8, hosts=[primary, alt]) for i in range(100)
    ]
    r = rates(simple)
    a, b = [s["cells"][0] for s in r["strata"]]
    assert a["primary"] == pytest.approx(80)
    assert a["hosts"] == pytest.approx(20)
    assert b["hosts"] == pytest.approx(60)
    assert a["mean_count"] == pytest.approx(20, abs=0.6)
    assert b["mean_count"] == pytest.approx(60, abs=0.6)
    assert r["allocation"]["mean_assigned"] == a["mean_count"] + b["mean_count"]
    assert r["allocation"]["assigned"] == r["allocation"]["genuine"]


def test_shared_stellar_scale_and_open_edges(simple: Document) -> None:
    h = dict(group="Cool dwarfs", radius_earth=1.118, probability=1, error_log_sd=0)
    simple["candidates"] = [
        dict(id=str(i), period_days=p, reliability=1, hosts=[h])
        for i, p in enumerate([3, 3, 15, 2, 7])
    ]
    r = rates(simple)
    assert r["allocation"]["outside"] == [2, 2, 2]
    assert r["strata"][0]["cells"][1]["assigned"] == [2, 2, 2]
    assert r["strata"][0]["cells"][6]["assigned"] == [1, 1, 1]
    simple["groups"][0]["radius_log_sd"] = 0.03
    altered = rates(simple)["strata"][0]["cells"][1]
    assert altered["assigned"][0] == 0 and altered["assigned"][2] == 2
    assert altered["geometry"][2] > altered["geometry"][0]


def test_size_migration_and_forward_control() -> None:
    edges = np.arange(5, dtype=float)
    np.testing.assert_allclose(_migration(edges, 0, 0.5)[0], [0.5, 0.5, 0, 0])
    np.testing.assert_allclose(
        _migration(edges, 0.1, 0)[1], [0.039894, 0.920212, 0.039894, 0], atol=2e-6
    )
    g = dict(error_log_sd=0, wrong_host=1, radius_factor=math.e)
    outcome = control(
        g,
        edges,
        2,
        np.array([50.0, 50, 5, 50]),
        np.tile([1.0, 1, 0.1, 1], (512, 1)),
        np.random.default_rng(14),
    )
    baseline, scatter, mixed = outcome["stages"]
    assert baseline["contrast"] == scatter["contrast"]
    assert baseline["contrast"][1] > 0.65
    assert mixed["contrast"][1] < 0


def test_paired_yield(result: Document) -> None:
    f = result["forecast"]
    transiting, current, added, split, lost = np.array(f["paired_counts"]).T
    assert np.all(lost == 0)
    assert 0 < np.median(current) < np.median(added)
    for i, gain in enumerate([added, split, lost]):
        assert np.all(current + gain <= transiting)
        assert f["extensions"][i]["total"] == pytest.approx(
            np.quantile(current + gain, [0.025, 0.5, 0.975])
        )
        assert f["extensions"][i]["gain"] == pytest.approx(np.quantile(gain, [0.025, 0.5, 0.975]))


def test_exposure_sum_matches_dense_calendar() -> None:
    rng = np.random.default_rng(20)
    block = dict(start=1, end=1.5, cadence_min=30, exposure_min=20, duty=1)
    left = rng.uniform(0.92, 1.6, 600)
    right = left + rng.uniform(0.0001, 0.1, len(left))
    starts = 1 + (5 + np.arange(24) * 30) / 1440
    lengths = np.minimum(right[:, None], starts + 20 / 1440) - np.maximum(left[:, None], starts)
    expected = np.square(np.maximum(0, lengths) * 1440 / 20).sum(axis=1)
    np.testing.assert_allclose(coverage(block, left, right, rng), expected, atol=1e-10)


def test_shared_epoch_activity_and_event_count() -> None:
    event = (np.array([0]), np.array([1.0]))
    second = (np.array([1]), np.array([1.0]))
    depth = np.array([10.0])
    f: Document = dict(snr=1, min_events=2)
    assert not detect(f, depth, 0, event, event)[0]
    assert detect(f, depth, 0, event, second)[0]
    f.update(min_events=1, snr=1.2)
    assert not detect(f, depth, 10, event, event)[0]
    assert detect(f, depth, 10, event, second)[0]


def simulate(p: Document) -> list[list[int]]:
    r = forecast(validate(p), np.random.SeedSequence(123))
    assert r is not None
    values: list[list[int]] = r["paired_counts"]
    return values


def test_matching_alternatives_and_activity(simple: Document, result: Document) -> None:
    f = deepcopy(result["plan"]["forecast"])
    simple.update(forecast=f, draws=256)
    f["cohort"] = f["cohort"][1:2]
    f["extensions"] = f["extensions"][:1]
    before = simulate(simple)
    f["extensions"].append(dict(f["extensions"][0], name="Same visit"))
    after = simulate(simple)
    assert [r[:3] for r in after] == before
    assert all(r[2] == r[3] for r in after)
    assert sum(r[2] for r in after) > 0
    f["cohort"][0]["activity_ppm"] = 1e6
    assert all(r[1:] == [0, 0, 0] for r in simulate(simple))


def test_calendar_revisit_and_cadence(simple: Document) -> None:
    block = dict(start=0, end=0.5, white_ppm=20, duty=1, cadence_min=10, exposure_min=10)
    simple["forecast"] = dict(
        min_events=2,
        snr=5,
        cohort=[
            dict(count=200, period_days=3, radius_earth=3, group="Solar analogues", activity_ppm=0)
        ],
        current=[block],
        extensions=[
            dict(name="Aligned", blocks=[dict(block, start=3, end=3.5)]),
            dict(name="Gap", blocks=[dict(block, start=4, end=4.5)]),
            dict(name="Sparse", blocks=[dict(block, start=3, end=3.5, cadence_min=720)]),
        ],
    )
    _, initial, aligned, gap, sparse = np.array(simulate(simple)).T
    assert np.all(initial == 0) and np.all(gap == 0)
    assert aligned.mean() > sparse.mean() > 0


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("seed", True),
        ("draws", 10),
        ("period_days", [5, 4]),
        ("radius_earth", [1, 2, 3]),
        ("gap_index", 0),
        ("calibration", ""),
        ("format", "unverified"),
        ("unexpected", 1),
    ],
)
def test_invalid_study(simple: Document, key: str, value: object) -> None:
    simple[key] = value
    with pytest.raises(CaseError):
        validate(simple)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("searched", 0),
        ("eligible", 120),
        ("conditioning", "unknown"),
        ("recovery", [[2, 1]] * 10),
        ("name", "Solar analogues"),
        ("radius_log_sd", -1),
    ],
)
def test_invalid_group(simple: Document, key: str, value: object) -> None:
    simple["groups"][0][key] = value
    with pytest.raises(CaseError):
        validate(simple)


def test_candidate_guards(simple: Document, result: Document) -> None:
    c = deepcopy(result["plan"]["candidates"][0])
    simple["candidates"] = [c, c]
    with pytest.raises(CaseError, match="distinct"):
        validate(simple)
    simple["candidates"] = [c]
    c["hosts"][0]["probability"] = 0.45
    with pytest.raises(CaseError, match="sum"):
        validate(simple)
    c["hosts"][0]["group"] = "Missing"
    with pytest.raises(CaseError, match="Unknown"):
        validate(simple)


@pytest.mark.parametrize(
    ("key", "value"),
    [("start", 14), ("end", 60.0001), ("exposure_min", 15), ("duty", 1.01), ("end", 100000)],
)
def test_calendar_limits(result: Document, simple: Document, key: str, value: float) -> None:
    simple["forecast"] = deepcopy(result["plan"]["forecast"])
    simple["forecast"]["extensions"][0]["blocks"][0][key] = value
    with pytest.raises(CaseError):
        validate(simple)


def test_cli_receipt_and_replay(
    simple: Document, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    simple["title"] = "</script><img src=bad>"
    study = tmp_path / "private.json"
    study.write_text(json.dumps(simple), encoding="utf-8")
    first = tmp_path / "one"
    args = ["population", str(study), str(first), "--json"]
    assert main(args) == 0
    receipt = json.loads(capsys.readouterr().out)
    assert not receipt["forecast"]
    page = (first / "report.html").read_text(encoding="utf-8")
    assert "<img src=bad>" not in page and "@SERIES@" not in page
    original = (first / "result.json").read_bytes()
    assert hashlib.sha256(original).hexdigest() == receipt["result_sha256"]
    assert main(args) == 2
    assert (first / "result.json").read_bytes() == original
    assert perform(study, tmp_path / "two") == receipt
    study.write_text("{}", encoding="utf-8")
    args[2] = str(tmp_path / "bad")
    assert main(args) == 2 and not (tmp_path / "bad").exists()
