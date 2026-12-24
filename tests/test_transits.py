"""Independent profile, disk, overlap and out-of-time prediction checks."""

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, encode
from missing_light.periodic_inputs import Data, prepare
from missing_light.transit_cli import analyze
from missing_light.transit_fit import investigate
from missing_light.transit_forecast import freeze, reveal, timing_error
from missing_light.transit_kernel import IMPACT, RADIUS, SHAPES, Series, shape
from missing_light.transit_scan import scores


@pytest.fixture
def example(tmp_path: Path) -> Path:
    path = tmp_path / "pair"
    subprocess.run(
        [sys.executable, str(Path(__file__).parents[1] / "examples/transit_pair.py"), str(path)],
        check=True,
    )
    return path / "search.json"


@pytest.fixture
def data(example: Path) -> Data:
    plan = json.loads(example.read_bytes())
    plan["density_g_cm3"] = [0.1, 5.0]
    return prepare(example, plan, "demo")


@pytest.mark.parametrize("name", ["central", "limb"])
def test_disk_against_independent_surface_sum(name: str) -> None:
    # Sum visible pixels within the planetary disk directly in Cartesian coordinates.
    b = IMPACT[name]
    coord = np.linspace(-RADIUS, RADIUS, 401)
    x, y = np.meshgrid(coord, coord)
    inside = x * x + y * y <= RADIUS**2
    x, y = x[inside], y[inside]
    times = np.linspace(-0.5, 0.5, 31)
    flux = []
    for t in times:
        pos = 2 * t * np.sqrt((1 + RADIUS) ** 2 - b * b)
        r2 = (x + pos) ** 2 + (y + b) ** 2
        mu = np.sqrt(np.maximum(0, 1 - r2))
        flux.append(float(np.sum(np.where(r2 < 1, 1 - 0.4 * (1 - mu) - 0.2 * (1 - mu) ** 2, 0))))
    np.testing.assert_allclose(shape(name, times, 1.0, 0.0), np.array(flux) / max(flux), atol=0.001)
    averages = [np.mean(shape(name, t + np.linspace(-0.35, 0.35, 4001), 1.0, 0.0)) for t in times]
    np.testing.assert_allclose(shape(name, times, 1.0, 0.7), averages, atol=0.00025)


def test_phase_screen_matches_direct_weighted_fit(data: Data) -> None:
    data.weight[::4] *= 0.35
    s = Series.prepare(data)
    p, m = 0.5623, 512
    full, local = scores(s, p, [0.95], m, s.y, SHAPES)
    for i, name in enumerate(SHAPES):
        for k in (0, 21, 256, 511):
            delta = ((np.rint(data.time * m / p) - k + m / 2) % m - m / 2) * p / m
            x = shape(name, delta, 0.95 / 24, data.exposure)
            design = np.column_stack([*s.visits, x]) * np.sqrt(data.weight[:, None])
            beta = np.linalg.lstsq(design, -data.flux * np.sqrt(data.weight), rcond=None)[0]
            variance = np.linalg.inv(design.T @ design)[-1, -1]
            assert full[i, k] == pytest.approx(beta[-1] / np.sqrt(variance), abs=1e-8)
    assert len(local) == 2


def test_overlapping_pair_and_future_visit(example: Path, data: Data) -> None:
    s = Series.prepare(data)
    d = investigate(s)
    a, b = d["signals"]
    assert a["period"] == pytest.approx(0.5623, abs=0.0003)
    assert b["period"] == pytest.approx(0.9314, abs=0.0006)
    test = d["second"]["tests"][0]
    assert test["overlap"] > 0 and test["independent_cycles"] >= 2
    assert test["unmasked"]["score"] > 8
    design = np.column_stack([*s.visits, s.model(a), s.model(b)]) * np.sqrt(data.weight[:, None])
    beta = np.linalg.lstsq(design, -data.flux * np.sqrt(data.weight), rcond=None)[0]
    np.testing.assert_allclose(beta[-2:], [a["depth_ppm"], b["depth_ppm"]])
    assert len(a["season_depths"]) == 2 and len(d["search"]["individual"]) == 2
    frozen = freeze(s, d)
    assert frozen
    spec = json.loads(example.read_bytes())
    spec.update(json.loads(example.with_name("later.json").read_bytes()), density_g_cm3=[0.1, 5.0])
    follow = prepare(example, spec, "later")
    later = Series.prepare(follow)
    result = reveal(s, later, frozen)
    assert all(r["status"] == "supports prediction" for r in result["signals"])
    row = result["signals"][0]["events"][0]
    assert float(row["jd"]) == pytest.approx(
        float(data.origin) + a["epoch"] + row["cycle"] * a["period"], abs=1e-8, rel=0
    )
    assert row["sigma_days"] == pytest.approx(timing_error(frozen["clocks"][0], row["cycle"]))
    # Move the reported times by 24 minutes without touching the earlier fit.
    shifted = replace(follow, time=follow.time + 1 / 60)
    check = reveal(s, Series.prepare(shifted), frozen)["signals"][0]
    assert check["status"] == "timing mismatch"
    assert check["best_offset_hours"] == pytest.approx(0.4, abs=0.06)
    empty = replace(follow, flux=np.zeros_like(follow.flux))
    assert (
        reveal(s, Series.prepare(empty), frozen)["signals"][0]["status"] == "disfavours prediction"
    )
    assert freeze(s, d) == frozen


@pytest.mark.parametrize("shift", [0.0, 0.0025, 0.005, 0.0075])
def test_short_smeared_between_exposures(data: Data, shift: float) -> None:
    data.limits = replace(data.limits, periods=(0.2, 0.26), hours=[0.32], density=(30.0, 80.0))
    p = 0.2374
    offset = (
        data.time[:, None] + data.exposure[:, None] * np.linspace(-0.5, 0.5, 101) - 0.047 - shift
    )
    u = abs((offset + p / 2) % p - p / 2) * 48 / 0.32
    data.flux = np.random.default_rng(96).normal(0, 440, len(data.time))
    data.flux -= 2200 * np.mean(np.clip(5 * (1 - u), 0, 1), axis=1)
    d = investigate(Series.prepare(data))
    leading = d["signals"][0]
    assert d["threshold_crossed"]
    assert abs(leading["period"] / p - 1) * data.span < 0.32 / 48
    assert max(leading["integrated"]) < 0.97 * max(leading["instant"])


def test_stellar_harmonic_and_subtraction_residual(data: Data) -> None:
    data.limits = replace(data.limits, periods=(0.3, 0.86), hours=[0.95])
    t = data.time
    data.flux = 2100 * np.cos(2 * np.pi * t / 0.634) + 900 * np.sin(4 * np.pi * t / 0.634)
    d = investigate(Series.prepare(data))
    assert d["threshold_crossed"] and d["signals"][0]["harmonics"]["competitive"]
    assert d["second"] is None
    data.limits = replace(data.limits, periods=(0.38, 0.94))
    # Alternating depth leaves a real residual locked to the first signal.
    data.flux = np.where(
        abs((t + 0.2) % 0.45 - 0.225) < 0.018, np.where(t % 0.9 < 0.45, -5100.0, -2600.0), 0.0
    )
    d = investigate(Series.prepare(data))
    assert not d["second"]["accepted"]
    assert any(t["alias"] for t in d["second"]["tests"])


def test_training_immutable_and_later_missing(example: Path) -> None:
    d = analyze(example)
    assert d["density_fallback"] and d["prediction"]
    frozen = example.with_name("fixed.json")
    frozen.write_text(encode(d["prediction"]), encoding="utf-8")
    later = example.with_name("later.json")
    table = example.with_name("visit-3.json")
    rows = json.loads(table.read_bytes())
    for r in rows["samples"]:
        r["quality"] = 1
    table.write_text(encode(rows), encoding="utf-8")
    result = analyze(example, [frozen, later])
    assert result["prediction"] == d["prediction"]
    assert result["later"]["signals"][0]["status"] == "insufficient coverage"
    rows["reference_jd"] = "2456983"
    table.write_text(encode(rows), encoding="utf-8")
    with pytest.raises(CaseError, match="follow"):
        analyze(example, [frozen, later])
    example.write_bytes(example.read_bytes() + b" ")
    with pytest.raises(CaseError, match="replay"):
        analyze(example, [frozen, example.with_name("does-not-exist")])


def test_empty_grid_and_limits(data: Data) -> None:
    data.limits = replace(data.limits, hours=[8.0])
    assert investigate(Series.prepare(data))["status"] == "insufficient coverage"
    data.exposure[:] = 0.5
    with pytest.raises(CaseError, match="shorter integrations"):
        Series.prepare(data)


def test_cli(example: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    prediction = tmp_path / "clock.json"
    report = tmp_path / "analysis.html"
    command = ["templates", str(example), "--save", str(prediction)]
    assert main(command) == 0
    assert main(command) == 2
    capsys.readouterr()
    assert (
        main(
            [
                "templates",
                str(example),
                "--reveal",
                str(prediction),
                str(example.with_name("later.json")),
                "--json",
                "--html",
                str(report),
            ]
        )
        == 0
    )
    d = json.loads(capsys.readouterr().out)
    assert d["later"]["joint_delta_chi2"] > 100
    assert "templates/1" in report.read_text(encoding="utf-8")


def test_absence_does_not_become_a_timing_claim(example: Path, data: Data) -> None:
    data.limits = replace(data.limits, periods=(0.51, 0.62), hours=[0.95])
    s = Series.prepare(data)
    prediction = freeze(s, investigate(s))
    assert prediction
    plan = json.loads(example.read_bytes())
    plan.update(json.loads(example.with_name("later.json").read_bytes()), density_g_cm3=[0.1, 5.0])
    follow = prepare(example, plan, "later")
    follow.flux = np.random.default_rng(13).normal(0, 440, len(follow.time))
    late = Series.prepare(follow)
    test = reveal(s, late, prediction)["signals"][0]
    assert test["status"] == "disfavours prediction"
    assert max(row["delta_chi2"] for row in test["offset_scan"]) < 0
    prediction["clocks"][0]["timing_cov"] = None
    assert reveal(s, late, prediction)["signals"][0]["status"] == "timing uncertain"


def test_fallback_and_mistaken_stellar_density(example: Path) -> None:
    spec = json.loads(example.read_bytes())
    spec["period_days"] = [0.51, 0.62]
    spec["density_g_cm3"] = [75, 90]
    example.write_text(encode(spec), encoding="utf-8")
    d = analyze(example)
    assert not d["density_fallback"]
    assert d["signals"][0]["period"] == pytest.approx(0.5623, abs=0.0004)
    assert d["search"]["boxes"][0]["period"] == pytest.approx(0.5623, abs=0.0008)
