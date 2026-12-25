"""Physical transit geometry, event support, stellar propagation and dependencies."""

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, Document
from missing_light.physical_cli import analyze
from missing_light.physical_disk import Track, intensity, limb_nodes, moments, scaled_axis
from missing_light.physical_orbit import (
    AU,
    geometry,
    orientation_weight,
    propagate,
    semimajor,
)
from missing_light.trial_models import overlap

CLOCK = ["2457001", "3.2", "2.7"]


@pytest.fixture(scope="module")
def example(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("models") / "example"
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path(__file__).parents[1] / "examples/physical_trial.py"),
            str(directory),
        ],
        check=True,
    )
    return directory


@pytest.fixture(scope="module")
def fitted(example: Path) -> Document:
    return analyze(example / "train.json", CLOCK, example / "hosts.json", "fixed")


@pytest.mark.parametrize("k", [0.003, 0.09, 0.45])
def test_disk_including_center_and_contacts(k: float) -> None:
    z = np.r_[np.linspace(0, 1 + k, 500), k, 1 - k, 1 + k, 1.6]
    values = moments(z, np.array(k))
    np.testing.assert_allclose(values[:, 0], [overlap(t, k) for t in z], atol=2e-6, rtol=0)
    assert values[0, 1] == pytest.approx(2 * (1 - (1 - k * k) ** 1.5) / 3)
    assert np.all(values[-2:] == 0)


@pytest.mark.parametrize("seconds", [3.6, 120, 1800])
def test_integrated_contacts_at_high_curvature(seconds: int) -> None:
    k = np.array([0.003, 0.09, 0.45, 0.45, 0.09])
    b = np.array([0.0, 0.43, 0.0, 0.4, 1.02])
    duration = np.full_like(k, 3.0)
    t = np.linspace(0, 2, 1351)
    exp = np.full_like(t, seconds / 3600)
    law = intensity(np.array([[0.9, 0.9], [0.36, 1 / 3]]))
    fit = Track.build(k, b, duration, 76.8)
    fine = Track.build(k, b, duration, 76.8, 8192)
    np.testing.assert_allclose(
        fit.mean(t, exp) @ law.T, fine.mean(t, exp) @ law.T, atol=1e-5, rtol=0
    )
    np.testing.assert_allclose(fit.mean(t, exp), fit.mean(-t, exp), atol=1e-10)


def test_injected_geometry_and_cadence(fitted: Document) -> None:
    assert [e["status"] for e in fitted["events"]] == [
        "aligned",
        "aligned",
        "incomplete coverage",
        "aligned",
        "aligned",
    ]
    np.testing.assert_allclose(
        [e["offset_min"] for e in fitted["events"] if "rows" in e], [-3.6, 2.4, 1.2, 0], atol=1.2
    )
    host = fitted["assumptions"]["hosts"][0]
    broad, narrow = host["fits"]
    assert host["prior_sensitive"] and broad["prior"] == "broad"
    assert narrow["prior"] == "atmosphere"
    k, b, d = (narrow["intervals"][key][1] for key in ("k", "b", "hours"))
    assert k == pytest.approx(0.09, rel=0.05)
    assert b == pytest.approx(0.43, abs=0.15)
    truth = 3.2 * 24 / math.pi * math.asin(math.sqrt((1.09**2 - 0.43**2) / (9.14**2 - 0.43**2)))
    assert d == pytest.approx(truth, rel=0.05)
    assert narrow["paths"][-1]["label"] == "Grazing"
    assert narrow["paths"][-1]["delta_chi2"] > 9
    for v in narrow["paths"][0]["visits"]:
        assert v["scale"] == pytest.approx(1, abs=0.04)
        assert v["rms_ppm"] < 300


def test_host_uncertainty_and_energy(fitted: Document) -> None:
    first, second = (h["fits"][1]["orbit"] for h in fitted["assumptions"]["hosts"])
    assert first["radius_earth"][0] < 0.09 * 109.08 < first["radius_earth"][2]
    assert first["radius_earth"][2] < second["radius_earth"][0]
    assert not first["warnings"]
    assert "Circular and stellar densities disagree" in second["warnings"]
    assert first["flux_earth"][2] > first["flux_earth"][0] > 0
    assert first["flux_earth"][1] == pytest.approx(1 / first["axis_au"][1] ** 2, rel=0.03)
    cold = first["equilibrium"][-1]["kelvin"]
    hot = first["equilibrium"][0]["kelvin"]
    np.testing.assert_allclose(np.array(hot) * 0.3**0.25, cold)
    assert cold[0] < cold[2] < hot[0]
    assert first["orientation_weights"]["isotropic"] == 1
    assert first["orientation_weights"]["transiting"] == pytest.approx(1.09 / 9.14, abs=0.004)


def test_last_depth_cannot_train_its_predictor(
    example: Path, fitted: Document, tmp_path: Path
) -> None:
    spec = json.loads((example / "train.json").read_text())
    for row in spec["sources"]:
        row["table"] = str(example / row["table"])
    visit = json.loads(Path(row["table"]).read_text())
    for s in visit["samples"]:
        h = (float(s["time"]) - 13.8) * 24
        line = 1.08 + h * 0.0002
        s["flux"] = line + 1.18 * (s["flux"] - line)
    row["table"] = str(tmp_path / "deeper.json")
    Path(row["table"]).write_text(json.dumps(visit))
    path = tmp_path / "train.json"
    path.write_text(json.dumps(spec))
    changed = analyze(path, CLOCK, example / "hosts.json", "fixed")
    before, after = [
        d["assumptions"]["hosts"][0]["fits"][1]["prediction"] for d in (fitted, changed)
    ]
    assert before["model"] == after["model"]
    assert before["training"] == [0, 1, 3] and after["held_out"]["cycle"] == 4
    assert abs(before["constant"]["z"]) < 3 and after["constant"]["z"] > 6
    assert after["held_out"]["scale"] == pytest.approx(1.18, abs=0.04)


def test_masked_partial_and_flat_curve(example: Path, tmp_path: Path) -> None:
    spec = json.loads((example / "train.json").read_text())
    spec["sources"] = [spec["sources"][0]]
    src = spec["sources"][0]
    table = json.loads((example / src["table"]).read_text())
    for row in table["samples"]:
        row["flux"] = 1.0
    (tmp_path / src["table"]).write_text(json.dumps(table))
    path = tmp_path / "test.json"
    path.write_text(json.dumps(spec))
    assert analyze(path, CLOCK)["status"] == "weak or incompatible signal"
    src["mask"] = [s["cadence"] for s in table["samples"] if float(s["time"]) > 1.01]
    path.write_text(json.dumps(spec))
    assert analyze(path, CLOCK)["status"] == "no complete windows"


def test_eccentric_orientation_monte_carlo() -> None:
    omega = math.radians(65)
    e = 0.4
    p = float(geometry(np.array(12.0), np.array(0.1), e, np.array(omega)))
    cos_i = np.random.default_rng(6337).uniform(-1, 1, 200000)
    sep = 12 * (1 - e * e) / (1 + e * math.sin(omega))
    estimate = float(np.mean(np.abs(cos_i) * sep < 1.1))
    assert abs(estimate - p) < 5 * math.sqrt(p * (1 - p) / len(cos_i))
    assert orientation_weight(p, "isotropic") == 1
    assert orientation_weight(p, "transiting") == p
    with pytest.raises(CaseError, match="twice"):
        orientation_weight(p, "transiting", True)


def test_si_units_and_detachment() -> None:
    # Independent astronomical units, including the day-to-second conversion.
    for period in [1.5, 3.2, 365.2569]:
        a = float(semimajor(period, np.array(1.2)))
        assert a / AU == pytest.approx((1.2 * (period / 365.2569) ** 2) ** (1 / 3), rel=1e-5)
    with pytest.raises(CaseError, match="detached"):
        geometry(np.array(4.0), np.array(0.1), 0.8, np.array(0.0))
    with pytest.raises(CaseError, match="Impossible"):
        scaled_axis(np.array(0.1), np.array(1.2), np.array(2.0), 76.8)


def test_photoeccentric_region_and_missing_data() -> None:
    rng = np.random.default_rng(5)
    e = 0.3
    speed = (1 + e) / math.sqrt(1 - e * e)
    k = np.full(4096, 0.09)
    draws = dict(
        k=k,
        b=np.full_like(k, 0.45),
        hours=np.full_like(k, 2),
        axis=rng.normal(9.14 * speed, 0.08, len(k)),
    )
    star = dict(mass=dict(value=1, low=0.98, high=1.02), radius=dict(value=1, low=0.98, high=1.02))
    o = propagate(draws, 3.2, star, [0.0, 0.3])
    region = o["eccentric"]
    assert 90 in region["rows"][12]["omega_deg"] and 270 not in region["rows"][12]["omega_deg"]
    assert region["low_mean"] < region["flat_mean"]
    assert sum(r["flat"] for r in region["rows"]) == pytest.approx(1)
    assert "equilibrium" not in o
    direct = propagate(draws, 3.2, dict(density=star["mass"]), [0.0])
    assert direct["density_source"] == "reported density"
    assert direct["speed"][1] == pytest.approx(speed, rel=0.01)
    assert "axis_au" not in direct and "radius_earth" not in direct
    star["radius"] = dict(value=15, low=14, high=16)
    unsafe = propagate(draws, 3.2, star, [0.3])
    assert unsafe["detached_fraction"] == 0 and "geometric_probability" not in unsafe
    missing = propagate(draws, 3.2, dict(radius=dict(value=1, low=None, high=1.1)), [0.3])
    assert "radius_earth" not in missing and "eccentric" not in missing


def test_declared_physics_inputs(example: Path, tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    for key, value, reason in [
        ("target", "Other", "target"),
        ("band", "Blue", "passband"),
        ("state", "corrected", "uncorrected"),
        ("albedos", [1.1], "albedos"),
    ]:
        spec = json.loads((example / "hosts.json").read_text())
        spec[key] = value
        path.write_text(json.dumps(spec))
        with pytest.raises(CaseError, match=reason):
            analyze(example / "train.json", CLOCK, path)
    with pytest.raises(CaseError, match="prior"):
        limb_nodes(dict(band="test", q1=[1.1, 0.1], q2=[0.5, 0.05], reference="trial"), "test")


def test_unusable_clock_and_report_collision(
    example: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cmd = ["physical", str(example / "train.json"), "--clock", "2457001", "0.1", "3", "--json"]
    assert main(cmd) == 2
    assert "clock" in json.loads(capsys.readouterr().out)["reason"]
    assert main([*cmd, "--html", str(example / "hosts.json")]) == 2
    assert ".html" in json.loads(capsys.readouterr().out)["reason"]
