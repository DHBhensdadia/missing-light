"""Field-level evidence, uncertainty and false associations."""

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
from missing_light.signal_detector import trace
from missing_light.signal_inputs import load
from missing_light.signal_links import _timing, uncertainty
from missing_light.signal_visits import _peers, _window
from missing_light.signals_cli import analyze


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("field") / "study"
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path(__file__).parents[1] / "examples/shared_signals.py"),
            str(root),
        ],
        check=True,
    )
    return root / "field.json"


@pytest.fixture(scope="module")
def report(demo: Path) -> Document:
    return analyze(demo, trials=49)


def variant(demo: Path, settings: Document) -> Path:
    file = demo.with_name("variant.json")
    file.write_text(encode(settings), encoding="utf-8")
    return file


def test_detector_votes_and_permutations(report: Document, demo: Path) -> None:
    first, second = report["detectors"]
    assert first["maximum"] == 6 and second["maximum"] == 0
    assert first["cells"]["Field 01"] == ["Field 01", "Field 02"]
    assert first["tail"]["rank"] == 0.02 and len(first["null_maxima"]) == 49
    assert first["causes"]["pointing"][first["peak"]] == 6
    assert first["causes"]["background"][first["peak"]] == 6
    assert first["observed"][160] == 0
    cluster = first["periods"][first["period_peak"]]
    assert cluster["days"] == 1.5 and cluster["count"] == 4 and cluster["others"] == 0
    assert cluster["excess"] == pytest.approx(4 / 6)
    assert len(first["period_maxima"]) == 49
    assert all(v <= n for v, n in zip(first["votes"], first["observed"], strict=True))
    settings = json.loads(demo.read_bytes())
    settings["series"].reverse()
    settings["signals"].reverse()
    replay = analyze(variant(demo, settings), trials=49)
    assert replay["detectors"] == report["detectors"]
    assert replay["links"] == report["links"]


def test_overlapping_disturbance_preserves_true_signal(report: Document) -> None:
    primary = [r for r in report["visits"] if r["id"] == "primary"]
    assert [r["cycle"] for r in primary] == list(range(6))
    assert primary[3]["state"] == "gap" and primary[3]["event"]["depth"] is None
    assert primary[0]["quiet"] == 2
    for v in [primary[1], primary[4]]:
        assert v["state"] == "shared warning" and v["quiet"] == 2
        assert v["event"]["score"] > 5
        assert {"quality", "jump", "pointing", "background"} <= set(v["event"]["triggers"])
        assert v["event"]["bits"][0]["value"] == 32
        assert v["event"]["bits"][0]["name"] is None
        assert any(p["shared_bits"] == [32] for p in v["peers"] if p["same_detector"])
        assert not any(p["triggers"] for p in v["peers"] if not p["same_detector"])


def test_quality_must_match_bit_and_time(demo: Path) -> None:
    _, series, _, _ = load(demo)
    left, right = series[0], series[2]
    left.quality.fill(0)
    right.quality.fill(0)
    left.quality[108] = 32
    right.quality[108] = 64
    right.quality[103] = 32
    a, b = [trace(x, 1 / 24) for x in (left, right)]
    v = _window(a, 0.75, 0.11)
    assert "quality" not in _peers(a, [b], v, 40)[0]["synchronous"]
    right.quality[108] = 96
    assert _peers(a, [b], v, 40)[0]["shared_bits"] == [32]


def test_aliases_known_neighbours_and_distant_row(report: Document) -> None:
    links = report["links"]
    assert links["groups"] == [["copy", "primary"]]
    pairs = {(p["fast"], p["slow"]): p for p in links["pairs"]}
    direct = pairs["primary", "copy"]
    assert direct["arcsec"] == pytest.approx(14.29, abs=0.02)
    assert direct["multiple"] == 2 and direct["common"] == [[0, 0], [2, 1]]
    assert direct["chance_possible"]
    near = pairs["primary", "near-eb"]
    assert near["state"] == "compatible" and near["reference"] and not near["edge"]
    assert abs(near["worst"]["offset_min"]) == pytest.approx(4.32)
    remote = pairs["primary", "remote"]
    assert remote["axes"][0]["shared_row"] and not remote["nearby"] and not remote["edge"]
    assert pairs["offset", "primary"]["state"] == "phase mismatch"
    assert links["shifts"]["edges"]["observed"] == 1
    assert len(links["shifts"]["groups"]["draws"]) == 49


def test_neighbour_chain_cannot_merge_endpoints(demo: Path) -> None:
    settings = json.loads(demo.read_bytes())
    settings["series"][2]["ra"] = 0.011
    d = analyze(variant(demo, settings), trials=39)
    assert len(d["links"]["bridges"]) == 2 and not d["links"]["groups"]


def test_timing_drift_and_covariance() -> None:
    a = dict(
        day=1.0,
        period_days=2.0,
        hours=2.0,
        target="a",
        id="first",
        epoch_error_min=0.1,
        period_error_s=0.0,
        correlation=0.0,
    )
    b = dict(a, id="second", target="b", period_days=4.0, day=1.002)
    supported: dict[str, set[int]] = {"first": set(), "second": set()}

    def check(span: float) -> str:
        return str(_timing(a, b, span, {}, supported)["state"])

    assert check(4) == "short baseline"
    assert check(40) == "compatible"
    b.update(period_days=4.0004, day=1.003)
    assert check(40) == "phase mismatch"
    b.update(epoch_error_min=10, period_error_s=60, correlation=-0.5)
    assert uncertainty(b, -3) == pytest.approx(math.sqrt(139))
    assert uncertainty(b, 3) == pytest.approx(math.sqrt(79))
    b["epoch_error_min"] = 120
    assert check(40) == "imprecise"
    b["period_days"] = 14
    assert check(40) == "different periods"


def test_missing_channels_and_unsearched_targets(demo: Path) -> None:
    x = json.loads(demo.read_bytes())
    for obs in x["series"]:
        obs["telemetry"] = None
    x["signals"] = x["signals"][:1]
    d = analyze(variant(demo, x), trials=39)
    assert d["visits"][0]["state"] == "limited comparison"
    assert not d["series"][0]["corrected"]
    assert not d["series"][0]["available"]["background"]
    assert not d["detectors"][1]["periods"]
    assert d["detectors"][0]["period_tail"] is None


def test_multiple_clocks_one_target_do_not_link(demo: Path) -> None:
    x = json.loads(demo.read_bytes())
    x["signals"] = x["signals"][:2]
    x["known"] = []
    x["signals"][1]["target"] = "Field 01"
    d = analyze(variant(demo, x), trials=39)
    assert d["links"]["pairs"][0]["same_target"]
    assert not d["links"]["groups"] and d["links"]["shifts"]["eligible"] == 0
    assert len(d["detectors"][0]["clock_cells"]) == 1


def test_reject_identity_and_time_conflicts(demo: Path) -> None:
    x = json.loads(demo.read_bytes())
    x["series"][0]["telemetry"] = "1-aux.json"
    with pytest.raises(CaseError, match="identify"):
        load(variant(demo, x))
    x["series"][0]["telemetry"] = None
    with pytest.raises(CaseError, match="mix"):
        load(variant(demo, x))
    x["series"][0] = x["series"][1]
    with pytest.raises(CaseError, match="one product"):
        load(variant(demo, x))
    x = json.loads(demo.read_bytes())
    x["signals"][0]["correlation"] = 1.01
    with pytest.raises(CaseError, match="timing"):
        load(variant(demo, x))


def test_native_acquisition_time_bit_counts_and_integrity(tmp_path: Path, demo: Path) -> None:
    path = tmp_path / "test.fits"
    h = fits.PrimaryHDU()
    h.header.update(
        TELESCOP="TESS",
        TICID=31,
        SECTOR=8,
        CAMERA=1,
        CCD=4,
        PROCVER="spoc-test",
        DATA_REL=2,
        RA_OBJ=25.0,
        DEC_OBJ=12.0,
    )
    n = 120
    t = np.arange(n) / 144 + 0.0001
    data = dict(
        TIME=t,
        TIMECORR=np.full(n, 0.0001),
        CADENCENO=np.arange(n),
        QUALITY=np.zeros(n, int),
        SAP_FLUX=np.ones(n),
        SAP_BKG=t,
        POS_CORR1=t,
        POS_CORR2=t,
        MOM_CENTR1=np.full(n, 12.0),
        MOM_CENTR2=np.full(n, 45.0),
    )
    data["QUALITY"][72] = 4096
    columns = [
        fits.Column(
            name=k,
            format="J" if k in ("CADENCENO", "QUALITY") else "D",
            unit="d" if k in ("TIME", "TIMECORR") else None,
            array=v,
        )
        for k, v in data.items()
    ]
    ext = fits.BinTableHDU.from_columns(columns, name="LIGHTCURVE")
    ext.header.update(
        TICID=31,
        TIMESYS="TDB",
        TIMEREF="SOLARSYSTEM",
        BJDREFI=2457000,
        BJDREFF=0.0,
        TIMEUNIT="d",
        TIMEPIXR=0.5,
        TIMEDEL=1 / 144,
    )
    fits.HDUList([h, ext]).writeto(path, checksum=True)
    x = json.loads(demo.read_bytes())
    x.update(
        known=[],
        signals=[dict(x["signals"][0], target="TIC 31", epoch="2457000.5")],
        series=[dict(fits=path.name, column="SAP_FLUX")],
    )
    study = tmp_path / "study.json"
    study.write_text(encode(x), encoding="utf-8")
    s = load(study)[1][0]
    assert s.acquisition[5] == pytest.approx(5 / 144)
    assert s.info["pixel"] == [12, 45]
    out = analyze(study, trials=39)
    assert out["visits"][0]["event"]["bits"][0]["name"] == "automatic stray light"
    raw = bytearray(path.read_bytes())
    raw[-1] ^= 1
    path.write_bytes(raw)
    with pytest.raises(CaseError, match="checksum"):
        load(study)


def test_cli_keeps_existing_files_and_escapes_labels(
    demo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    x = json.loads(demo.read_bytes())
    x["known"][0]["source"] = "</script><script>bad()</script>"
    page = tmp_path / "private.html"
    args = ["signals", str(variant(demo, x)), "--trials", "39", "--html", str(page), "--json"]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["version"] == "signals/1"
    raw = page.read_bytes()
    assert b"bad()</script>" not in raw and b"@JS@" not in raw
    assert main(args) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "failed" and page.read_bytes() == raw
