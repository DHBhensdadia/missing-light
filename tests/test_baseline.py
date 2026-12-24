"""Checks for reversible inspection, signal loss and paired controls."""

import json
import math
import subprocess
import sys
from pathlib import Path

import pytest
from astropy.stats import biweight_location  # type: ignore[import-untyped]

from missing_light.baseline import METHODS, Series, Settings, _cubic, location
from missing_light.baseline_audit import _compare, audit, changes, metrics, reduce_curve
from missing_light.baseline_inspect import inspect
from missing_light.cli import main
from missing_light.evidence import CaseError, Observation, encode
from missing_light.linked import Clock
from missing_light.trial_design import build
from missing_light.trial_models import NULLS

ROOT = Path(__file__).parents[1]


def test_reference_values() -> None:
    ys = [1.02, 1.003, 1.001, 1, 0.996, 1.003, 9.0]
    assert location(ys, True) == pytest.approx(float(biweight_location(ys, c=5)), abs=1e-14)
    assert location([1.0, 1.0, 1.0, 1.0, 1.2], True) == 1
    assert location([-1.0] * 7, False) is None
    assert _cubic([0.0, 1.0, 3.0], [2.0, 4.0, 8.0], 2.5) == pytest.approx(7.0)
    assert _cubic([0.0, 1.0, 2.0], [1.0, 2.0, 1.0], 0.5) == pytest.approx(1.625)
    assert _cubic([0.0, 1.0, 2.0], [1.0, None, 1.0], 0.5) is None


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("manual", [True, False])
def test_independence_at_both_edges(method: str, manual: bool) -> None:
    t = [i * 0.01 + (0.3 if i >= 50 and not manual else 0) for i in range(100)]
    config = Settings(method, 16, 1)
    y = [1 + math.sin(i) * 0.0005 for i in range(100)]
    cuts = (50,) if manual else ()
    clean = Series.prepare(t, y, config, cuts)
    assert clean.segments == [(0, 50), (50, 100)]
    trend = clean.initial()[3]
    for index, side in ((49, slice(50, None)), (50, slice(0, 50))):
        dirty = y.copy()
        dirty[index] -= 0.1
        changed = Series.prepare(t, dirty, config, cuts).initial()[3]
        assert trend[side] == changed[side]


@pytest.mark.parametrize("method", METHODS)
def test_spike_tail_and_adjacent_dip(method: str) -> None:
    y = [1.0] * 120
    y[21] = 1.04
    y[52:56] = [1.09, 1.04, 1.02, 0.984]
    series = Series.prepare([i / 100 for i in range(len(y))], y, Settings(method, 10, 0.6))
    _, flags, mask, trend = series.initial()
    assert flags == {
        21: "positive spike",
        52: "positive peak",
        53: "positive tail",
        54: "positive tail",
        55: "isolated negative",
    }
    assert mask == {21, 52, 53, 54}
    assert series.corrected(trend)[55] == pytest.approx(0.984)
    noisy = Series.prepare(series.time, [v + i * 0.0002 for i, v in enumerate(y)], series.config)
    indices = {0, 21, 53, 55, 119}
    omissions = noisy.fit(set(), omit_self=indices)
    for i in indices:
        assert omissions[i] == pytest.approx(noisy.fit({i})[i])


def table() -> bytes:
    data = json.loads((ROOT / "examples/window.json").read_bytes())
    data["target"] = "</script><script>oops()</script>"
    data["samples"] = [
        dict(
            row=i,
            cadence=i + 10,
            time=None if i == 99 else str(i / 100),
            flux=None if i == 2 else 0.99 if 48 <= i <= 52 else 1.0,
            quality=int(i == 30),
        )
        for i in reversed(range(100))
    ]
    return encode(data).encode()


def test_conditional_clock_preserves_rows() -> None:
    obs = Observation.parse(table())
    report = inspect(obs, Settings("median", 7, 0.6), [40], Clock("0.5", "1", "1.2"))
    rows = report["rows"]
    assert report["segments"] == 2 and len(rows) == 100
    assert rows[99]["day"] is None and rows[2]["flux"] is None
    assert rows[30]["manual_break"] and rows[30]["quality"] == "1"
    assert rows[31]["edge"] and rows[31]["segment"] == 2
    assert rows[50]["event"] and report["common"] == 5
    assert report["loss_ppm"]["protected"] == pytest.approx(10000.0)
    for row in rows:
        for fit in row["values"].values():
            if fit:
                assert fit["baseline"] + fit["residual"] == pytest.approx(row["flux"])
                assert fit["baseline"] * (1 + fit["ppm"] / 1e6) == pytest.approx(row["flux"])
    with pytest.raises(CaseError):
        inspect(obs, Settings("median", 6, 0.6), [109], None)


def test_sparse_segments_and_invalid_data() -> None:
    for val in [0, -1.0, math.inf, math.nan]:
        with pytest.raises(CaseError):
            Settings("median", val, 1)
    with pytest.raises(CaseError):
        Series.prepare([1.0, 1.0], [1.0, 1.0], Settings("biweight", 1, 1))
    d = inspect(Observation.parse(table()), Settings("spline", 5, 0.01), [], None)
    assert d["unsupported"]["positive"] == d["usable"]


def test_known_changes() -> None:
    times = [0.99, 1.0, 1.01, 1.99, 2.0, 2.01]
    reference = [0.01] * 6
    target = dict(orbit=dict(epoch=1, period=1), support=dict(cycles=[0, 1]), exposure_s=120)
    base = metrics(times, reference, reference, target)
    shifted = metrics(times, [0, 0.01, 0.01] * 2, reference, target)
    assert shifted["centroid_minutes"] == pytest.approx(7.2)
    assert shifted["equivalent_minutes"] == pytest.approx(4)
    assert shifted["retained_percent"] == pytest.approx(200 / 3)
    first = changes(
        dict(input=dict(base, rank=1), intact=dict(base, rank=2), positive=dict(shifted, rank=2)),
        0.04,
        5,
    )
    assert first == dict(rank="intact", depth="positive", width="positive", timing="positive")


def test_threshold_ties_and_no_support() -> None:
    def result(score: float, kind: str) -> dict[str, object]:
        return dict(
            prediction=dict(score=score, alert=True),
            match=kind,
            controls={k: dict(score=7, alert=True) for k in NULLS},
        )

    good = result(8, "exact")
    tie = result(7, "exact")
    bad = result(6, "none")
    a, b = _compare([[good, tie, tie], [good, tie, bad]])
    assert a["matched"] == b["matched"] == dict(recovered=1, inclusive_cut=8, alerts=0)
    assert a["above_max_null"]["recovered"] == 1
    assert _compare([[]])[0]["matched"]["alerts"] is None


def test_threshold_controls_refit_on_every_input() -> None:
    time = [i / 100 for i in range(600)]
    flux = [1 + 0.0001 * (i % 5) - 0.01 * (22 <= i % 100 <= 28) for i in range(len(time))]
    d = Series.prepare(time, flux, Settings("median", 10, 0.5))
    grid = dict(periods=[0.8, 1.0, 1.2], hours=1.8, threshold=7)
    run = reduce_curve(d, grid)
    assert run.events and run.results["positive"]["period"] == 1
    grid["threshold"] = 1e6
    quiet = reduce_curve(d, grid)
    assert not quiet.events and quiet.flux["protected"] == run.flux["positive"]


def test_audit_on_development_study(tmp_path: Path) -> None:
    example = tmp_path / "example"
    subprocess.run(
        [sys.executable, str(ROOT / "examples/transit_trial.py"), str(example)], check=True
    )
    study = tmp_path / "study"
    build(example / "trial.json", study)
    config = Settings("median", 6, 0.5)
    report = audit(study, [config, Settings("spline", 12, 0.5)], 5)
    assert report["comparison"]["protected"][0]["recovered"] == 2
    assert report["comparison"]["protected"][0]["controls"] == 8
    row = report["targets"][1]["results"][0]
    assert row["first_change"]["depth"] == "intact"
    assert 93 < row["steps"]["intact"]["retained_percent"] < 95
    assert 99 < row["steps"]["protected"]["retained_percent"] < 101
    assert row["delayed"]["after_correction"]["retained_percent"] == pytest.approx(100)
    assert row["steps"]["intact"]["rank"] == 1
    assert all(set(v["controls"]) == set(NULLS) for v in row["steps"].values())
    assert any(row["masks"][k]["predicted"] for k in NULLS)
    sparse = audit(study, [Settings("median", 1, 0.01), config], 5)
    assert sparse["targets"][0]["status"] == "incomplete support"
    assert sparse["comparison"]["input"][1]["eligible"] == 0
    key = study / "truth.json"
    key.write_text("{}", encoding="utf8")
    with pytest.raises(CaseError, match="key"):
        audit(study, [config], 5)


def test_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "table.json"
    path.write_bytes(table())
    output = tmp_path / "inspection.html"
    cmd = ["baseline", "inspect", str(path), "--window-hours", "6", "--gap-hours", ".6"]
    assert main([*cmd, "--epoch", ".5"]) == 2
    assert main([*cmd, "--break-before", "500"]) == 2
    assert main([*cmd, "--html", str(output), "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert len(result["rows"]) == 100
    html = output.read_text(encoding="utf8")
    assert "sha256-" in html and "@DATA@" not in html and "<script>oops" not in html
    assert main([*cmd, "--html", str(output)]) == 2
    assert output.read_text(encoding="utf8") == html and path.read_bytes() == table()
