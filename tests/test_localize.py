"""Controlled host changes, image failures, leakage and resolved clocks."""

import json
import math
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, Document, encode
from missing_light.localize_blends import centres
from missing_light.localize_cli import analyze
from missing_light.localize_hosts import geometry, ground
from missing_light.localize_images import contrast, locate
from missing_light.pixel_inputs import load
from missing_light.pixel_series import measure


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("field") / "test field"
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path(__file__).parents[1] / "examples/localization.py"),
            str(out),
        ],
        check=True,
    )
    return out


@pytest.fixture(scope="module")
def sample(demo: Path) -> Document:
    return analyze(demo / "localize.json")


def variant(demo: Path, **changes: object) -> Path:
    spec = json.loads((demo / "localize.json").read_bytes())
    path = demo / "variant.json"
    path.write_text(encode({**spec, **changes}))
    return path


def test_free_location_and_centroid(sample: Document) -> None:
    layer = sample["layers"][0]
    assert layer["near"] == ["Companion"] and sample["unseen"] == "open"
    assert math.dist(layer["position"], [5.85, 4.18]) < layer["radius"] < 0.2
    assert layer["statistical_radius"] < layer["radius"]
    assert layer["sky_deg"][0] > 359 and layer["sky_deg"][1] > 18
    assert min(layer["image"]) < 0 and max(layer["image"]) > 90
    assert layer["photocentres"][0]["delta_chi2"] > 100
    centroid = sample["centroid"]
    assert centroid["observed"][0] < 0
    assert not centroid["tests"][0]["within"] and centroid["tests"][1]["within"]
    assert math.dist(centroid["observed"], centroid["tests"][1]["expected"]) < 0.0004


def test_separate_extraction_and_leakage(sample: Document) -> None:
    j = sample["joint"]
    assert j["status"] == "joint fit" and 1 < j["condition"] < 3
    target, companion, _ = j["sources"]
    assert abs(target["depth"]) < 0.004 and abs(companion["depth"] - 0.63) < 0.01
    assert 0 < companion["leakage"][0] < 0.03 and companion["leakage"][1] == 0
    assert len(j["hours"]) == len(companion["error"]) == 128
    assert 21 not in j["indices"] and 26 not in j["indices"]


def test_missing_source_and_degeneracy(demo: Path, sample: Document) -> None:
    q = analyze(demo / "missing.json")
    assert q["layers"][0]["position"] == sample["layers"][0]["position"]
    assert q["verdict"] == "no catalogue overlap" and q["unseen"] == "unmatched location"
    assert q["free_gain"] > 25
    j = analyze(demo / "unresolved.json")["joint"]
    assert j["status"] == "unresolved blend" and not j["sources"]


def test_variable_competes_with_different_eclipse(demo: Path) -> None:
    report = analyze(demo / "periodic.json")
    event, osc, harmonic = report["layers"]
    assert osc["strength"] > event["strength"]
    assert event["near"] == ["Companion"] and osc["near"] == harmonic["near"] == ["Target"]
    assert math.dist(osc["position"], [4, 4]) < 0.25
    assert math.dist(event["position"], [5.85, 4.18]) < event["radius"]
    assert len(osc["coefficients"]) == 2
    for period in (0.12, 20):
        d = analyze(variant(demo, variability_hours=period))
        assert d["verdict"] == "variability unresolved" and len(d["layers"]) == 1


def test_pointing_coverage_weak_signal_and_centroid_noise(demo: Path, sample: Document) -> None:
    s = load(demo / "field.json")
    inside = measure(s)[-1]
    c = contrast(s, inside, None)
    assert c is not None
    scene = sample["scene"]
    c.noise *= 500
    assert centres(s, c, scene)["status"] == "indistinguishable"
    assert locate(c, scene)["status"] == "weak"
    s.shifts[:] = 0
    s.shifts[inside, 0] = 0.12
    c = contrast(s, inside, None)
    assert c is not None and c.audit["extrapolation"]
    s.shifts[:, 1] = np.nan
    c = contrast(s, inside, None)
    assert c is not None and c.audit["motion"] == "unavailable"


def test_sky_plane_and_edge(demo: Path, sample: Document) -> None:
    from missing_light.localize_images import profile

    s = load(demo / "field.json")
    inside = measure(s)[-1]
    c = contrast(s, inside, None)
    assert c is not None
    yy, xx = np.nonzero(c.valid)
    c.loss += 15 + 0.3 * xx - yy
    assert math.dist(locate(c, sample["scene"])["position"], [5.85, 4.18]) < 0.03
    c.loss = 500 * profile(c.valid.shape, np.array([[0.1, 5.0]]), 0.7)[0][c.valid]
    edge = locate(c, sample["scene"])
    assert edge["status"] == "truncated" and not edge["near"]


def test_poor_profile_and_moving_object(demo: Path) -> None:
    field = json.loads((demo / "field.json").read_bytes())
    field["scene"]["sigma"] = 0.8
    (demo / "wrong.json").write_text(encode(field))
    report = analyze(variant(demo, study="wrong.json"))
    assert report["verdict"] == "profile mismatch"
    assert report["joint"]["status"] == "poor field fit"
    assert all(s["depth"] is None for s in report["joint"]["sources"])
    moving = analyze(demo / "moving.json")
    assert moving["verdict"] == "possible moving source" and not moving["layers"][0]["sky_deg"]


def test_geometry_alternatives(demo: Path, sample: Document) -> None:
    cfg = json.loads((demo / "localize.json").read_bytes())
    a, b, faint = sample["geometry"]
    assert a["required"][1] < 0.02 and 0.55 < b["required"][1] < 0.73
    assert faint["state"] == "exceeds full loss"
    assert b["radius_earth"][1] > a["radius_earth"][1]
    cfg["hosts"] = cfg["hosts"][:1]
    host = cfg["hosts"][0]
    for key in ["radius_solar", "radius_error", "density_kg_m3", "density_error"]:
        host[key] *= 2
    changed = geometry(sample["scene"]["stars"], cfg, 1.45, 2016)
    assert changed[0]["required"] == a["required"]
    assert changed[0]["radius_earth"][1] == pytest.approx(2 * a["radius_earth"][1])
    assert changed[0]["density_ratio"][1] == pytest.approx(a["density_ratio"][1] / 2)
    assert changed[1]["state"] == "missing stellar inputs"
    cfg["impact"] = 1.0
    assert geometry(sample["scene"]["stars"], cfg, 1.45, 2016)[0]["valid"] == 0


def test_resolved_coverage(sample: Document) -> None:
    a, b, c = sample["ground"]
    assert a["status"] == "no clear dip"
    assert b["status"] == "compatible dip" and b["covered_cycles"] == 2
    assert b["best"]["width_h"] == 1.45 and abs(b["best"]["depth"] - 0.63) < 0.02
    assert b["best"]["offset_h"] == pytest.approx(0, abs=0.001)
    assert c["status"] == "insufficient coverage" and c["in_event"] == 0
    assert sum(c["phase_bins"]) == c["samples"]


def test_resolved_alternatives(demo: Path, sample: Document) -> None:
    obs = json.loads((demo / "localize.json").read_bytes())["ground"][1]

    def trial(**changes: object) -> str:
        clock = {**sample["clock"], "period_error_s": changes.pop("drift", 0.04)}
        r = ground([{**obs, **changes}], sample["scene"]["stars"], clock, "2459000", 1.45)
        return str(r[0]["status"])

    assert trial(scale=0.5) == "depth differs"
    assert trial(scale=None, scale_error=None) == "depth not comparable"
    assert trial(resolution_arcsec=100) == "unresolved position"
    assert trial(drift=10.0) == "timing too broad"
    shifted = [[str(Decimal(r[0]) + Decimal(".024")), *r[1:]] for r in obs["samples"]]
    assert trial(samples=shifted) == "timing or width differs"
    narrow = [
        r if abs(i % 69 - 34) <= 4 else [r[0], 1.0, *r[2:]] for i, r in enumerate(obs["samples"])
    ]
    assert trial(samples=narrow) == "timing or width differs"
    gaps = [
        r for i, r in enumerate(obs["samples"]) if abs(i % 69 - 34) <= 2 or abs(i % 69 - 34) > 20
    ]
    assert trial(samples=gaps) == "ambiguous sampling"
    with pytest.raises(CaseError, match="BJD_TDB"):
        trial(clock="UTC")
    with pytest.raises(CaseError, match="increasing"):
        trial(samples=obs["samples"][::-1])


@pytest.mark.parametrize(
    "changes",
    [
        dict(period_days=0.03),
        dict(impact=True),
        dict(correlation=1.01),
        dict(hosts=[{}]),
        dict(duration_error_min=-1),
        dict(variability_hours=0),
    ],
)
def test_malformed(demo: Path, changes: Document) -> None:
    with pytest.raises(CaseError):
        analyze(variant(demo, **changes))


def test_report_keeps_user_text_inert(demo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    obs = json.loads((demo / "localize.json").read_bytes())["ground"][1]
    obs["source"] = "</script><script>error()</script>"
    page = demo / "report.html"
    args = ["localize", str(variant(demo, ground=[obs])), "--html", str(page), "--json"]
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["ground"][0]["source"] == obs["source"]
    original = page.read_bytes()
    assert obs["source"].encode() not in original and b"localize/1" in original
    assert b"@CSS@" not in original and b"@JS@" not in original
    assert main(args) == 2 and page.read_bytes() == original
    assert json.loads(capsys.readouterr().out)["status"] == "failed"
