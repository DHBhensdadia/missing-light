"""Controlled light budgets, aperture shifts, exposure holes and moving excesses."""

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits  # type: ignore[import-untyped]

from missing_light.cli import main
from missing_light.evidence import CaseError, Document, encode
from missing_light.pixel_inputs import load
from missing_light.pixel_series import measure
from missing_light.pixels_cli import analyze


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("pixels") / "stamp"
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path(__file__).parents[1] / "examples/pixel_study.py"),
            str(root),
        ],
        check=True,
    )
    return root / "blend.json"


@pytest.fixture(scope="module")
def report(demo: Path) -> Document:
    return analyze(demo)


def variant(demo: Path, spec: Document) -> Path:
    path = demo.with_name("variant.json")
    path.write_text(encode(spec), encoding="utf-8")
    return path


def test_cadence_intersection_and_sap(report: Document) -> None:
    frames = report["frames"]
    p = report["photometry"]
    assert report["info"]["simulated"]
    assert len(frames) == 145 and p["common"] == 142
    assert p["sap_samples"] == 142 and p["sap_max_ppm"] < 0.2
    assert frames[21]["state"] == "flagged"
    assert frames[26]["state"] == "incomplete aperture"
    assert frames[26]["present"] == [True, True, False, True]
    assert frames[26]["sums"][0] and frames[26]["sums"][2] is None
    assert frames[115]["state"] == "missing frame" and frames[115]["sap"]
    assert frames[116]["row"] == 115 and frames[116]["light_row"] == 116
    for a in p["apertures"]:
        assert [i for i, x in enumerate(a["curve"]) if x is None] == [21, 26, 115]


@pytest.mark.parametrize("paired", [False, True])
def test_no_substitution_for_missing_event(demo: Path, paired: bool) -> None:
    spec = json.loads(demo.read_bytes())
    spec["mid_jd"] = str(2459000 + 43 / 480)
    if not paired:
        spec["light"] = None
    d = analyze(variant(demo, spec))
    frame = d["frames"][d["info"]["center"]]
    assert frame["state"] == ("missing frame" if paired else "no exposure")
    assert frame["row"] is None and set(frame["flux"]) == {None}
    spec["mid_jd"] = "2459100"
    with pytest.raises(CaseError, match="outside timed"):
        analyze(variant(demo, spec))


def test_pointing_fit_protects_events_and_centroids(demo: Path, report: Document) -> None:
    p = report["photometry"]
    pipeline = p["apertures"][0]
    c = pipeline["correction"]
    assert c["applied"] and c["motion_mae"] < 0.1 * c["linear_mae"]
    assert c["omitted"] == "sky outside control range"
    assert p["centroid_shift"][0] < -0.005
    s = load(demo)
    s.flux[abs(s.time) < 0.73] *= 0.97
    changed = measure(s)[0]["apertures"][0]
    assert changed["coefficients"] == pipeline["coefficients"]
    assert changed["depth"] == pytest.approx(1 - 0.97 * (1 - pipeline["depth"]))
    s.shifts[s.info["center"]] = [3, 3]
    refused = measure(s)[0]["apertures"][0]
    assert not refused["correction"]["applied"]
    assert refused["depth"] == pytest.approx(refused["raw_depth"])


def test_exposure_projection_and_motion(report: Document, demo: Path) -> None:
    a, b, c = report["scene"]["stars"]
    assert a["x"] == pytest.approx(4, abs=0.001) and a["y"] == pytest.approx(4, abs=0.001)
    assert a["moved_arcsec"] == pytest.approx(21.6, abs=0.0001)
    assert b["position"][0] > 359 and b["separation"] == pytest.approx(39.03, abs=0.03)
    assert c["motion_missing"] and c["budgets"][0]["status"] == "uncertain model"
    spec = json.loads(demo.read_bytes())
    spec["scene"]["stars"][0]["ra"] = 0.2
    d = analyze(variant(demo, spec))
    assert d["scene"]["status"] == "target outside stamp"
    assert d["scene"]["stars"][0]["budgets"][0]["required"] is None


def test_known_light_budget_and_depth_transfer(report: Document) -> None:
    # Independently integrate the 3 by 3 square at zero drift.
    def part(offset: float) -> float:
        return sum(0.5 * math.erf((1.5 + sign * offset) / (0.7 * math.sqrt(2))) for sign in [-1, 1])

    rates = [11000 * part(0) ** 2, 590 * part(1.85) * part(0.18), 85 * part(0.8) * part(1.45)]
    share = rates[1] / sum(rates)
    s = report["scene"]
    companion = s["stars"][1]["budgets"]
    assert companion[0]["fraction"][1] == pytest.approx(share, abs=0.001)
    assert companion[0]["status"] == "possible"
    p = report["photometry"]["apertures"]
    assert p[0]["depth"] == pytest.approx(0.63 * share, abs=0.001)
    assert p[2]["depth"] > 2 * p[0]["depth"] > 10 * p[3]["depth"]
    for j, item in enumerate(companion):
        assert item["required"][0] < 0.63 < item["required"][2]
        assert abs(item["mismatch"][1]) < max(0.001, 3 * p[j]["delta_error"])
    assert s["stars"][0]["budgets"][2]["mismatch"][0] > 0.01
    assert s["budgets"][0]["status"] == "consistent"


def test_paired_errors_and_removing_core_pixel(demo: Path, report: Document) -> None:
    spec = json.loads(demo.read_bytes())
    footprint = [[x, y] for x in range(3, 6) for y in range(3, 6)]
    spec["masks"].extend(
        [
            dict(name="Same", pixels=footprint),
            dict(name="Missing core", pixels=[p for p in footprint if p != [4, 4]]),
        ]
    )
    d = analyze(variant(demo, spec))
    cov = np.array(d["photometry"]["covariance"])
    assert np.linalg.eigvalsh(cov).min() > -1e-14
    copy, cut = d["photometry"]["apertures"][-2:]
    assert abs(copy["delta_error"]) < 1e-10 and copy["delta"] == 0
    assert cut["delta_error"] > 0
    assert cut["baseline"] < report["photometry"]["apertures"][0]["baseline"] - 2500
    assert d["scene"]["stars"][1]["budgets"][-1]["fraction"][1] > 0.02
    assert d["scene"]["budgets"][-1]["background_sigma"] == pytest.approx(2.4)


def test_loss_boundary_and_missing_light(demo: Path) -> None:
    spec = json.loads(demo.read_bytes())
    stars = spec["scene"]["stars"]
    stars[1]["mag"] += 0.5
    b = analyze(variant(demo, spec))["scene"]["stars"][1]["budgets"][0]
    assert b["required"][0] < 1 < b["required"][2] and b["status"] == "boundary possible"
    stars[1]["mag"] += 1
    b = analyze(variant(demo, spec))["scene"]["stars"][1]["budgets"][0]
    assert b["status"] == "exceeds full loss"
    spec["scene"]["zero_point"] -= 2
    dim = analyze(variant(demo, spec))["scene"]
    assert dim["budgets"][0]["status"] == "unassigned light"
    assert sum(a["budgets"][0]["fraction"][1] for a in dim["stars"]) < 0.25


def test_crossing_in_sky_and_source(demo: Path, report: Document) -> None:
    assert not report["photometry"]["tracks"]
    d = analyze(demo.with_name("crossing.json"))
    (t,) = d["photometry"]["tracks"]
    assert t["in_sky"] and all(t["in_masks"]) and len(t["points"]) == 15
    assert t["rms"] < 0.2 and t["speed"][0] == pytest.approx(10.4, abs=0.5)
    start, mid = t["points"][0], t["points"][7]
    assert start["sky"] > 0 and not start["source"][0]
    assert mid["source"][0] > 0 and not mid["sky"]
    assert d["frames"][mid["index"]]["track"] == mid["xy"]


def test_stationary_excess_and_missing_telemetry(demo: Path) -> None:
    s = load(demo)
    s.shifts[:] = np.nan
    s.flux[68:77, 0, :2] += 2500
    d = measure(s)[0]
    assert not d["tracks"]
    assert d["apertures"][0]["correction"]["reason"] == "missing pointing"


def test_sparse_and_bad_masks(demo: Path) -> None:
    spec = json.loads(demo.read_bytes())
    spec["hours"] = 0.04
    d = analyze(variant(demo, spec))
    assert not d["photometry"]["apertures"] and d["scene"]["stars"][0]["budgets"] == []
    for pixels in ([[1, 1], [1, 1]], [[0, -1]], [[1, 9]], [], [[1.0, 2]]):
        spec["masks"][0]["pixels"] = pixels
        with pytest.raises(CaseError):
            analyze(variant(demo, spec))


@pytest.mark.parametrize("change", ["identity", "time", "cadence", "wcs", "checksum"])
def test_inconsistent_pixel_file(demo: Path, change: str) -> None:
    spec = json.loads(demo.read_bytes())
    path = demo.with_name("changed.fits")
    with fits.open(demo.parent / spec["pixels"]) as f:
        if change == "identity":
            f[0].header["SECTOR"] = 9
        elif change == "time":
            f[1].data["TIME"][0] += 0.0001
        elif change == "cadence":
            f[1].data["CADENCENO"][0] = f[1].data["CADENCENO"][1]
        elif change == "wcs":
            del f[2].header["CRVAL1"]
        f.writeto(path, overwrite=True, checksum=True)
    if change == "checksum":
        raw = bytearray(path.read_bytes())
        raw[-2880] ^= 1
        path.write_bytes(raw)
    spec["pixels"] = path.name
    with pytest.raises(CaseError):
        analyze(variant(demo, spec))


def test_installed_interface_and_private_report(
    demo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = json.loads(demo.read_bytes())
    spec["scene"]["source"] = "</script><script>unsafe</script>"
    html = demo.with_name("output.html")
    args = ["pixels", str(variant(demo, spec)), "--html", str(html), "--json"]
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["version"] == "pixels/1"
    page = html.read_text(encoding="utf-8")
    assert str(demo.parent) not in page and "<script>unsafe" not in page and "@HASH@" not in page
    assert main(args) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "failed"
    assert html.read_text(encoding="utf-8") == page
