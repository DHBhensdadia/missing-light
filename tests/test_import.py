import json
import math
from decimal import Decimal
from pathlib import Path

import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, Document, Observation, encode
from missing_light.ingestion import ingest
from missing_light.targets import resolve


def mapping(**opts: object) -> Document:
    return {
        "columns": {"time": "t", "flux": "f", "cadence": "c", "error": "e", "quality": "q"},
        "kind": "flux",
        "unit": "relative",
        "target": "TIC:100",
        "observation": "night",
        "product": "custom",
        "release": "1",
        "release_notes": "synthetic",
        "cadence_s": 864,
        "exposure_s": 120,
        "stamp": "middle",
        "clock": "BTJD_TDB",
        **opts,
    }


def readings(*lines: str) -> bytes:
    return ("c,t,f,e,q\n" + "\n".join(lines) + "\n").encode()


RAW = readings("10,1,10,0.01,0", "11,1.01,15,0.02,0")


def test_magnitudes_and_lineage(tmp_path: Path) -> None:
    result = ingest(RAW, mapping=mapping(kind="magnitude", unit="mag", reference_mag=10))
    assert result.prepared
    obs = Observation.parse(result.prepared)
    assert obs.sample(10).flux == 1
    assert obs.sample(11).flux == pytest.approx(0.01)
    row = result.report["rows"][1]
    assert row["native"]["flux"] == "15"
    assert row["error"] == pytest.approx(0.01 * math.log(10) * 0.4 * 0.02)
    dest = tmp_path / "new observation"
    result.save(dest, RAW)
    assert (dest / "source.csv").read_bytes() == RAW
    assert (dest / "table.json").read_bytes() == result.prepared
    assert json.loads((dest / "audit.json").read_text()) == result.report
    with pytest.raises(CaseError, match="new directory"):
        result.save(dest, RAW)
    with pytest.raises(CaseError, match="changed"):
        result.save(tmp_path / "other", RAW + b" ")


def test_unresolved_time_retains_originals_and_blocks_case(tmp_path: Path) -> None:
    for clock in ("unknown", "JD_UTC", "MJD_UTC"):
        result = ingest(RAW, mapping=mapping(clock=clock))
        assert result.prepared is None
        assert result.report["rows"][0]["time"] is None
        result.save(tmp_path / clock, RAW)
        assert (tmp_path / clock / "source.csv").read_bytes() == RAW
        assert not (tmp_path / clock / "table.json").exists()


@pytest.mark.parametrize(("stamp", "seconds"), [("start", 60), ("end", -60), ("middle", 0)])
def test_midpoint_and_roundtrip(stamp: str, seconds: int) -> None:
    original = "2458000.123456789012345678"
    data = ingest(readings(f"1,{original},42,1,0"), mapping=mapping(clock="BJD_TDB", stamp=stamp))
    assert data.prepared
    offset = Observation.parse(data.prepared).sample(1).time
    assert offset is not None
    full = Decimal(offset) + 2457000
    assert full == Decimal(data.report["rows"][0]["bjd_tdb"])
    assert abs((full - Decimal(original)) * 86400 - seconds) < Decimal("1e-12")
    second = ingest(readings(f"1,{offset},42,1,0"), mapping=mapping())
    assert second.report["rows"][0]["bjd_tdb"] == str(full)
    with pytest.raises(CaseError, match="topocentric"):
        ingest(RAW, mapping=mapping(site={}))


def test_submicrosecond_separation_is_preserved() -> None:
    raw = readings("1,2457001.000000000001,1,1,0", "2,2457001.000000000002,1,1,0")
    result = ingest(raw, mapping=mapping(clock="BJD_TDB"))
    assert result.prepared
    table = Observation.parse(result.prepared)
    assert table.sample(1).time == "1.000000000001"
    assert table.sample(2).time == "1.000000000002"


def test_observer_utc_both_origins_offline() -> None:
    site = dict(ra=344.6, dec=39.65, lat=20, lon=70, height_m=100)
    jd = ingest(
        readings("1,2458740.5,1,1,0"), mapping=mapping(clock="JD_UTC", site=site, stamp="start")
    )
    mjd = ingest(
        readings("1,58740,1,1,0"), mapping=mapping(clock="MJD_UTC", site=site, stamp="start")
    )
    assert jd.prepared and mjd.prepared
    assert jd.report["rows"][0]["time"] == mjd.report["rows"][0]["time"]
    # Regression value for the built-in ephemeris and bundled Earth orientation data.
    assert abs(Decimal(jd.report["rows"][0]["time"]) - Decimal("1740.50567918048")) < Decimal(
        "1e-9"
    )


def test_overlaps_and_unknown_cadences() -> None:
    raw = readings(
        "10,1,10,0.1,0", "11,1.01,10,0.1,0", "13,,,0.2,8", "14,1.04,8,1,0", "15,1.05,8,1,0"
    )
    events = [dict(first=12, last=13, reason="downlink", source="log")]
    result = ingest(raw, mapping=mapping(), events=events, exclude={2: "noise", 3: "cloud"})
    c = result.report["coverage"]
    assert c["slots"] == 6 and c["lost"] == 3 and c["duty"] == 0.5
    assert c["nominal_lost_s"] == 2592
    assert c["reasons"] == {
        "absent cadence": 1,
        "event: downlink": 2,
        "user exclusion": 2,
        "missing time": 1,
        "missing flux": 1,
        "quality": 1,
    }
    assert result.prepared and list(Observation.parse(result.prepared).samples) == [10, 11, 15]
    assert "Earth point" not in c["reasons"]


def test_huge_gap_is_one_interval() -> None:
    result = ingest(readings("1,1,2,1,0", "1000000000,2,3,1,0"), mapping=mapping())
    c = result.report["coverage"]
    assert c["lost"] == 999999998 and len(c["timeline"]) == 1
    assert c["selected"]["interval_changes"]


def test_reversible_repairs() -> None:
    raw = readings("12,1.02,3,1,0", "10,1,2,1,0", "11,1.01,8,1,0", "11,1.01,7,-2,0")
    original = ingest(raw, mapping=mapping())
    assert original.prepared is None and len(original.report["blockers"]) == 3
    repaired = ingest(raw, mapping=mapping(), exclude={3: "bad duplicate"}, reorder=True)
    c = repaired.report["coverage"]
    assert c["original"]["duplicates"] and c["original"]["reversals"]
    assert not c["selected"]["duplicates"] and not c["selected"]["reversals"]
    assert repaired.prepared
    assert [s.row for s in Observation.parse(repaired.prepared).samples.values()] == [1, 2, 0]
    assert ingest(raw, mapping=mapping()).report == original.report


@pytest.mark.parametrize("error", ["0", "-1", "", "NaN"])
def test_bad_uncertainty(error: str) -> None:
    result = ingest(readings(f"10,1,10,{error},0"), mapping=mapping())
    assert not result.prepared and "invalid uncertainty" in result.report["rows"][0]["issues"]


def test_mixed_normalization_and_per_row_exposure() -> None:
    raw = b"t,f,exp,filter\n1,3,5,V\n1.01,4,10,R\n"
    m = mapping(columns=dict(time="t", flux="f", exposure="exp", normalization="filter"))
    del m["exposure_s"]
    result = ingest(raw, mapping=m)
    assert result.report["blockers"] == ["mixed normalizations"]
    assert result.report["rows"][1]["exposure_s"] == 10
    assert ingest(raw, mapping=m, exclude={1: "other filter"}).prepared


@pytest.mark.parametrize(
    "bad",
    [
        {"columns": {"time": "t", "flux": "t"}},
        {"stamp": "noon"},
        {"cadence_s": -1},
        {"kind": "magnitude"},
        {"clock": "local"},
        {"unit": "mag"},
        {"unknown": 1},
        {"exposure_s": 0},
    ],
)
def test_invalid_mapping(bad: Document) -> None:
    with pytest.raises(CaseError):
        ingest(RAW, mapping=mapping(**bad))


def catalog() -> Document:
    return {
        "source": "synthetic",
        "captured": "2025-01-01",
        "stars": [
            {
                "id": "TIC 0012",
                "aliases": ["A", "shared"],
                "ra": 359.999,
                "dec": 0,
                "epoch": 2000,
                "pm_ra_cosdec": 720,
                "pm_dec": 0,
            },
            {
                "id": "other",
                "aliases": ["B", "shared"],
                "ra": 0.0012,
                "dec": 0,
                "epoch": 2000,
                "pm_ra_cosdec": None,
                "pm_dec": None,
            },
        ],
    }


def test_motion_aliases_and_competing_positions() -> None:
    for name in ("a", "TIC:12", "tic 0012"):
        result = resolve(catalog(), epoch=2010, name=name, radius=2)
        assert result["identity"] == "TIC:12" and result["review"]
        assert result["matches"][0]["shift_arcsec"] == pytest.approx(7.2)
        assert result["matches"][1]["separation_arcsec"] == pytest.approx(0.72)
        assert result["matches"][1]["motion_missing"]
    assert resolve(catalog(), epoch=2000, name="shared")["identity"] is None
    assert resolve(catalog(), epoch=2000, name="absent")["matches"] == []
    assert resolve(catalog(), epoch=2000, coords=(0.001, 0))["matches"][0]["id"] == "other"
    later = resolve(catalog(), epoch=2010, coords=(0.001, 0))
    assert later["matches"][0]["id"] == "TIC:12" and later["identity"] is None
    with pytest.raises(CaseError):
        resolve(catalog(), epoch=2010, coords=(360, 0))


def test_cli_inspection(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    csv = tmp_path / "night one.csv"
    csv.write_bytes(RAW)
    spec = tmp_path / "map.json"
    spec.write_text(encode(mapping()))
    args = ["ingest", "read", str(csv), "--map", str(spec)]
    assert main([*args, "--row", "0"]) == 0
    assert "BJD_TDB  2457001" in capsys.readouterr().out
    assert main([*args, "--exclude", "1=cloud", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["coverage"]["lost"] == 1
    spec.write_text(encode(mapping(clock="unknown")))
    assert main(args) == 1 and "BLOCKED" in capsys.readouterr().out
    assert main([*args, "--row", "2"]) == 2
    assert "Import error" in capsys.readouterr().err
    spec.write_text(encode(catalog()))
    assert main(["ingest", "resolve", str(spec), "--name", "A", "--epoch", "2010"]) == 1
    assert "Review required" in capsys.readouterr().out


def test_sort_without_cadence_and_restore(tmp_path: Path) -> None:
    raw = b"t,f\n1.02,3\n,1\n1,2\n1.01,4\n"
    spec = mapping(columns={"time": "t", "flux": "f"})
    original = ingest(raw, mapping=spec)
    assert original.prepared is None
    result = ingest(raw, mapping=spec, reorder=True)
    assert result.prepared
    assert [s.row for s in Observation.parse(result.prepared).samples.values()] == [2, 3, 0, 1]
    assert result.report["coverage"]["selected"]["interval_changes"] == []
    bundle = tmp_path / "repaired"
    result.save(bundle, raw)
    restored = ingest(
        (bundle / "source.csv").read_bytes(),
        mapping=json.loads((bundle / "mapping.json").read_bytes()),
    )
    assert original.report == restored.report
