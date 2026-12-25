"""Photometric contact inference, covariance transport and identifiable support."""

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from missing_light.cli import main
from missing_light.contact_cli import analyze
from missing_light.contact_clock import clocks, rebase
from missing_light.contact_events import Flux, series
from missing_light.contact_fit import Samples, edges, fit, profile
from missing_light.evidence import CaseError, Document, encode
from missing_light.periodic_inputs import load

CLOCK = ["2457001", "2.004", "2.633"]


@pytest.fixture
def demo(tmp_path: Path) -> Path:
    directory = tmp_path / "visits"
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path(__file__).parents[1] / "examples/contact_trial.py"),
            str(directory),
        ],
        check=True,
    )
    return directory


@pytest.fixture
def train(demo: Path) -> Document:
    return analyze(demo / "train.json", CLOCK, "searched", "auto", [0.8, 0.01])


@pytest.mark.parametrize(
    ("name", "width", "side", "flat", "depth"),
    [("train", 2.633, 0.444, 1.745, 14618.6), ("long", 3.752, 1.433, 0.886, 14330.5)],
)
def test_symmetric_contacts(
    demo: Path, name: str, width: float, side: float, flat: float, depth: float
) -> None:
    result = analyze(demo / (name + ".json"), [*CLOCK[:2], str(width)])
    for event in result["events"]:
        c = event["contacts"]
        assert c["total"]["hours"] == pytest.approx(width, abs=0.025)
        assert c["ingress"]["hours"] == pytest.approx(side, abs=0.02)
        assert c["flat"]["hours"] == pytest.approx(flat, abs=0.035)
        assert c["total"]["hours"] == pytest.approx(c["flat"]["hours"] + 2 * c["egress"]["hours"])
        assert event["depth"]["input"]["ppm"] == pytest.approx(depth, abs=130)
        assert all(r["error_h"] > 0 for r in c["times"])
        delta = np.array([-1, 0, 0, 1])
        assert delta @ np.array(c["covariance_h2"]) @ delta == pytest.approx(
            c["total"]["error_h"] ** 2
        )


def test_numerical_derivatives() -> None:
    t = np.linspace(-3.3, 3.2, 91)
    e = np.linspace(0.02, 0.4, len(t))
    p = np.array([0.02, 3.1, 0.37, 0.12])
    _, jac = profile(t, e, p)
    for k, step in enumerate(np.eye(4) * 1e-6):
        diff = (profile(t, e, p + step)[0] - profile(t, e, p - step)[0]) / 2e-6
        np.testing.assert_allclose(jac[:, k], diff, atol=1e-6)


@pytest.mark.parametrize("minutes", [2, 20])
def test_refits_converge(minutes: int) -> None:
    t = np.arange(-5.0, 5.0, minutes / 60) + 0.011
    exp = np.full_like(t, minutes / 60)
    x = t[:, None] + exp[:, None] * ((np.arange(2048) + 0.5) / 2048 - 0.5)
    y = np.clip((1.876 - abs(x - 0.022)) / 1.433, 0, 1).mean(axis=1)
    data = Samples(t, exp, 3 + 15 * t - 14330.5 * y, np.ones_like(t) * 100, 3.7)
    start = np.array([0.0, 3.7, 0.33, 0.0])
    exact = fit(data, start)
    assert exact.converged and exact.coef[2] == pytest.approx(14330.5, abs=0.01)
    differences = []
    for n in [1, 16, 128]:
        other = fit(data, start, samples=n)
        assert other.converged
        times = 60 * abs(edges(exact.params)[0] - edges(other.params)[0])
        differences.append(float(max(times)))
        if n == 128:
            assert differences[-1] < 0.01
            assert abs(exact.coef[2] - other.coef[2]) < 1
    assert differences[-1] < differences[0]


def test_clock_invariance_and_cycle_alternatives(train: Document) -> None:
    clock = train["clock"]
    linear = clock["primary"]
    assert linear["cycles"] == [0, 1, 2, 3, 4] and linear["dof"] == 3
    assert linear["period_days"] == pytest.approx(2.004, abs=0.00012)
    assert any(a["cycles"] == [0, 2, 4, 6, 8] for a in clock["alternatives"])
    cov = np.array(linear["covariance_days2"])
    p = linear["period_days"]
    epoch, shifted = rebase(linear["day"], p, cov, 19)
    assert abs(shifted[0, 1]) > abs(cov[0, 1])
    for pred in linear["future"]:
        k = pred["cycle"] - linear["pivot"]
        t, c = rebase(epoch, p, shifted, k - 19)
        assert float(train["origin"]) + t == pytest.approx(float(pred["midpoint"]), abs=1e-8, rel=0)
        assert math.sqrt(c[0, 0]) == pytest.approx(pred["sigma_days"], rel=1e-9)
        for side, sign in (("earliest", -1), ("latest", 1)):
            assert float(train["origin"]) + t + sign * 2 * math.sqrt(c[0, 0]) == pytest.approx(
                float(pred[side]), rel=0, abs=1e-8
            )


def test_tension_and_two_times(train: Document, demo: Path) -> None:
    d = load(demo / "train.json")
    events = train["events"]
    pair = clocks(d, events[::4], 2.633)
    assert pair["status"] == "two times only" and len(pair["alternatives"]) >= 2
    events[2]["timing"]["day"] += 0.025
    r = clocks(d, events, 2.633)
    assert r["status"] == "timing tension" and r["primary"]["scale"] > 3
    assert not r["primary"]["future"]


def test_depth_pool_and_shared_fraction(train: Document) -> None:
    assert train["trial"]["origin"] == "searched"
    a = train["aggregate"]
    depths = [r["depth"]["input"] for r in train["events"]]
    weights = np.array([1 / r["error_ppm"] ** 2 for r in depths])
    values = np.array([r["ppm"] for r in depths])
    mean = float(weights @ values / weights.sum())
    error = math.sqrt(max(1, float(weights @ ((values - mean) ** 2)) / 4) / weights.sum())
    assert a["snr"] == pytest.approx(mean / error)
    host = a["depth"]["host"]
    assert host["percent"] == pytest.approx(mean / 0.8 / 1e4)
    assert host["ppm"] == pytest.approx(14618.6 / 0.8, abs=60)
    assert host["error_ppm"] == pytest.approx(math.hypot(error / 0.8, mean * 0.01 / 0.64))
    for k, e in enumerate(train["events"]):
        influence = e["influence"]
        assert influence["share"] == pytest.approx(weights[k] / weights.sum())
        assert influence["without_ppm"] == pytest.approx(
            np.average(np.delete(values, k), weights=np.delete(weights, k))
        )


@pytest.mark.parametrize(
    ("column", "state"),
    [
        ("PDCSAP_FLUX", "auto"),
        ("pdcsap", "aperture"),
        ("SAP_FLUX", "corrected"),
        ("flux", "unknown"),
    ],
)
def test_no_double_correction(column: str, state: str) -> None:
    with pytest.raises(CaseError):
        Flux.resolve(column, state, [0.8, 0.1])
    assert Flux.resolve("PDCSAP_FLUX", "auto", None).state == "corrected"


def test_shape_and_artificial_skew(demo: Path) -> None:
    r = analyze(demo / "train.json", ["2457001.006", *CLOCK[1:]])
    first = r["events"][0]
    fixed, free, instant = first["symmetry"]["comparisons"]
    assert abs(fixed["difference_h"]) > 0.25 and abs(free["difference_h"]) < 0.02
    assert free["chi2"] < fixed["chi2"] and free["chi2"] != instant["chi2"]
    assert free["mirror"]["pairs"] > 20 and "skewness" in free["mirror"]
    skew = analyze(demo / "skew.json", [*CLOCK[:2], "3"])["events"][0]
    assert skew["fit"]["asymmetric"] and skew["symmetry"]["delta_chi2"] > 100
    assert skew["symmetry"]["comparisons"][1]["difference_h"] == pytest.approx(0.7, abs=0.05)
    v = analyze(demo / "triangle.json", [*CLOCK[:2], "3"])["events"][0]
    assert v["usable"] and v["contacts"]["triangle"]
    assert v["contacts"]["flat"] is None and v["contacts"]["times"][1:3] == [None, None]


def test_largest_residual_keeps_native_cadence(train: Document) -> None:
    event = train["events"][3]
    i = event["largest"][0]
    j = i - event["start"]
    row = train["rows"][i]
    assert row["sector"] == 3 and event["residuals"][j] > 8
    assert j == np.argmax(abs(np.array(event["residuals"])))
    models = {a["kind"]: a for a in event["alternatives"]}
    assert {"jump", "V eclipse", "flare", "transit", "transit + flare"} <= models.keys()
    assert models["transit + flare"]["delta_chi2"] < -50
    assert abs(models["transit + flare"]["model"][j] - row["ppm"]) < 3 * row["sigma"]


def test_incomplete_and_empty(demo: Path) -> None:
    p = demo / "train.json"
    spec = json.loads(p.read_bytes())
    spec["sources"] = spec["sources"][:1]
    for first in [180, 0]:
        spec["sources"][0]["mask"] = list(range(first, 360))
        p.write_text(encode(spec), encoding="utf-8")
        d = analyze(p, CLOCK)
        assert d["aggregate"] is None and d["clock"]["primary"] is None
        if first:
            assert d["events"][0]["status"] == "incomplete baseline"
            assert d["events"][0]["largest"]
        assert d["events"][0]["timing"] is None


def test_integrations_longer_than_the_edge(demo: Path) -> None:
    d = load(demo / "train.json")
    h = ((d.time - 0.25 + 1.002) % 2.004 - 1.002) * 24
    x = h[:, None] + d.exposure[:, None] * 24 * ((np.arange(101) + 0.5) / 101 - 0.5)
    d.flux = -8000 * np.clip((1.315 - abs(x)) / 0.004, 0, 1).mean(axis=1)
    events = series(d, 0.25, 2.004, 2.633, Flux("aperture"))
    assert all(e["status"] == "unresolved contacts" and e["contacts"] is None for e in events)


def test_red_noise_and_uncertain_edges(demo: Path) -> None:
    d = load(demo / "train.json")
    ar = np.random.default_rng(9321).normal(0, 1200, len(d.rows))
    for j in range(1, len(ar)):
        ar[j] = 0.84 * ar[j - 1] + 0.54 * ar[j]
    d.flux += ar
    d.weight[:] = 1 / 1200**2
    events = series(d, 0.25, 2.004, 2.633, Flux("aperture"))
    assert any(e["status"] == "correlated baseline" for e in events)
    assert all(not e["usable"] for e in events)
    with pytest.raises(CaseError, match="128"):
        series(d, 0.25, 0.05, 0.1, Flux("unknown"))


def test_cli(demo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = demo / "result.html"
    args = [
        "measure",
        str(demo / "train.json"),
        "--clock",
        *CLOCK,
        "--origin",
        "fixed",
        "--json",
        "--html",
        str(path),
    ]
    assert main(args) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["status"] == "measured" and doc["trial"]["origin"] == "fixed"
    assert doc["version"] == "contacts/1" and "contacts/1" in path.read_text(encoding="utf-8")
    assert main(args) == 2 and json.loads(capsys.readouterr().out)["status"] == "failed"
    assert main(["measure", str(demo / "train.json"), "--clock", "0", "nan", "1", "--json"]) == 2
