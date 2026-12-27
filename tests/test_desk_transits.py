"""Cross-check saved visits, search dependencies and physical interpretation."""

import math
from pathlib import Path

import pytest

from missing_light import desk_science
from missing_light.desk_archive import binary, pack
from missing_light.desk_cli import VERSION, dispatch
from missing_light.evidence import CaseError, Document, encode

GRID = dict(
    period_days=[1.4, 3.9],
    duration_hours=[2, 2.7, 3],
    drift_fraction=0.2,
    density_g_cm3=[0.2, 4],
    depth_ppm=[700, 15000],
    threshold=7,
)
CLOCK = ["2457001", "3.2", "2.7"]


def act(root: Path, action: str, **data: object) -> Document:
    return dispatch(root, dict(format=VERSION, action=action, input=data))


def run(root: Path, key: str, method: str, **params: object) -> Document:
    return act(
        root, "analyse", parent=key, kind=method, params={"grid": GRID, "state": "auto", **params}
    )


def test_clocks_and_contributors(tmp_path: Path) -> None:
    key = act(tmp_path, "transit_example", partial=False)["id"]
    search = run(tmp_path, key, "periodic")
    result = search["result"]
    exported = act(tmp_path, "run_file", id=search["id"])
    assert binary(exported["file"]) == encode(search).encode()
    lead, _, double = result["alternatives"][:3]
    assert lead["period"] == pytest.approx(3.2, abs=0.01)
    assert lead["score"] == pytest.approx(double["score"])
    assert [bool(e["indices"]) for e in lead["events"]] == [True, False, True]
    assert result["sectors"][0]["revision"] == key
    index = lead["events"][0]["indices"][0]
    for peak in [lead, double]:
        assert sum(index in b["indices"] for b in peak["fold"]["orbit"]) == 1
    row = result["rows"][index]
    audit = act(tmp_path, "source", parent=key)["report"]
    assert row["native"] == audit["rows"][int(row["row"])]["native"]["time"]
    assert row["sigma"] == pytest.approx(230, abs=0.1)
    link = dict(run=search["id"], index=0)
    contacts = run(tmp_path, key, "contacts", link=link)
    assert contacts["result"]["trial"]["origin"] == "searched"
    assert contacts["result"]["trial"]["epoch"] == lead["clock"][0]
    assert [e["status"] for e in contacts["result"]["events"]] == ["measured", "gap", "measured"]
    bands = act(tmp_path, "bands", run=contacts["id"], visit=0, index=0, hours=2.5)
    assert bands["before"]["members"] != bands["after"]["members"]
    replay = act(tmp_path, "replay", id=contacts["id"])
    saved = contacts["result"]
    repeated = replay["recomputed"]
    assert saved == replay["result"]
    assert repeated["rows"] == saved["rows"]
    assert repeated["trial"] == saved["trial"]
    assert repeated["sectors"] == saved["sectors"]
    # A reproducible scientific fit and an identical serialized run are separate checks.
    for k in ("ppm", "error_ppm"):
        assert repeated["aggregate"]["depth"]["input"][k] == pytest.approx(
            saved["aggregate"]["depth"]["input"][k], abs=0.001
        )
    for ref, actual in zip(saved["events"], repeated["events"], strict=True):
        for k in ("cycle", "status", "expected", "support"):
            assert ref.get(k) == actual.get(k)
        if ref["status"] == "gap":
            assert not actual.get("contacts")
            continue
        for a, b in zip(ref["contacts"]["times"], actual["contacts"]["times"], strict=True):
            assert a["offset_h"] == pytest.approx(b["offset_h"], abs=1e-6)
    if encode(saved) == encode(repeated):
        assert replay["comparison"] == "Exact scientific match"
    else:
        assert replay["comparison"].startswith("Numerical drift")
        assert replay["difference"]["field"].startswith("result.")
    child = run(tmp_path, key, "periodic", link=link)
    expected = {result["rows"][j]["cadence"] for e in lead["events"] for j in e["in_box"]}
    assert set(map(str, child["result"]["sectors"][0]["masked"])) == expected
    assert act(tmp_path, "record", id=search["id"])["result"] == result
    other = act(tmp_path, "transit_example", partial=True)["id"]
    with pytest.raises(CaseError, match="exact revisions"):
        run(tmp_path, other, "contacts", link=link)
    with pytest.raises(CaseError, match="distinct visits"):
        run(tmp_path, key, "periodic", visits=[key])


def test_sparse_and_truncated_support(tmp_path: Path) -> None:
    key = act(tmp_path, "transit_example", partial=False)["id"]
    sparse = run(tmp_path, key, "sparse")["result"]
    assert len(sparse["events"]) == 2
    assert {m["status"] for m in sparse["aliases"]["modes"]} == {"retained", "challenged"}
    partial = act(tmp_path, "transit_example", partial=True)["id"]
    measurement = run(tmp_path, partial, "contacts", clock=CLOCK)["result"]
    assert measurement["events"][0]["status"] == "incomplete baseline"
    assert measurement["rows"]
    fit = run(tmp_path, partial, "physical", clock=CLOCK, fraction=1, band="Synthetic")
    assert not fit["result"]["assumptions"]["hosts"][0]["fits"]


def test_radius_support(tmp_path: Path) -> None:
    key = act(tmp_path, "transit_example", partial=False)["id"]
    fit = run(tmp_path, key, "physical", clock=CLOCK, fraction=1, band="Synthetic")
    host = fit["result"]["assumptions"]["hosts"][0]
    assert host["star"] is None
    assert host["fits"][0]["intervals"]["k"][1] == pytest.approx(0.09, abs=0.004)
    assert not host["fits"][0]["orbit"].get("radius_earth")
    for row in fit["result"]["rows"]:
        assert float(row["native_flux"]) == row["raw"]


def visit(root: Path, start: int, *, errors: bool = True) -> str:
    # Short, strictly separated visits with a two-day recurrence.
    mapping: Document = dict(
        target="Synthetic",
        observation=f"Visit {start}",
        product="Test photometry",
        release="1",
        release_notes="Test",
        columns=dict(time="day", flux="SAP_FLUX", cadence="slot"),
        kind="flux",
        unit="relative",
        clock="BTJD_TDB",
        stamp="middle",
        cadence_s=900,
        exposure_s=600,
    )
    if errors:
        mapping["columns"]["error"] = "error"
    lines = ["slot,day,SAP_FLUX,error"]
    for i in range(96 * 7):
        day = start + i / 96
        separation = abs(day % 2 - 1)
        flux = 1 - 0.006 * min(1, max(0, (0.055 - separation) / 0.018))
        lines.append(f"{i},{day:.12f},{flux:.9f},0.0004")
    data = dict(file=pack(("\n".join(lines) + "\n").encode()), mapping=mapping)
    preview = act(root, "import", **data)
    return str(act(root, "import", save=True, preview=preview["id"], **data)["id"])


def test_visit_weights_and_frozen_forecast(tmp_path: Path) -> None:
    key = visit(tmp_path, 0)
    later = visit(tmp_path, 8, errors=False)
    grid = dict(GRID, period_days=[1.95, 2.05], duration_hours=[2.5])
    with pytest.raises(CaseError, match="uncertainty"):
        run(tmp_path, key, "periodic", grid=grid, visits=[later])
    cfg = dict(grid=grid, sigma=400)
    joint = run(tmp_path, key, "periodic", visits=[later], **cfg)["result"]
    assert {r["sector"] for r in joint["rows"]} == {0, 1}
    assert all(r["sigma"] == 400 for r in joint["rows"])
    training = run(tmp_path, key, "transit", **cfg)
    assert training["result"]["prediction"]
    assert training["result"]["later"] is None
    forecast = training["id"]
    with pytest.raises(CaseError, match="training set"):
        run(tmp_path, key, "transit", forecast=forecast, later=key, **cfg)
    with pytest.raises(CaseError, match="Frozen prediction"):
        run(tmp_path, key, "transit", forecast=forecast, later="invalid", grid=grid, sigma=500)
    test = run(tmp_path, key, "transit", forecast=forecast, later=later, **cfg)["result"]
    assert test["later"]["revision"] == later
    assert test["later"]["joint_delta_chi2"] > 0
    assert act(tmp_path, "record", id=forecast)["result"]["later"] is None


def test_exposure_drift_survives_replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    key = act(tmp_path, "transit_example", partial=True)["id"]
    saved = run(tmp_path, key, "contacts", clock=CLOCK)
    first = saved["result"]["rows"][0]["ppm"]
    next_value = math.nextafter(first, math.inf)

    def changed(*args: object) -> Document:
        result: Document = {**saved["result"]}
        rows = list(result["rows"])
        rows[0] = dict(rows[0], ppm=next_value)
        result["rows"] = rows
        return result

    monkeypatch.setattr(desk_science, "calculate", changed)
    replay = act(tmp_path, "replay", id=saved["id"])
    assert replay["comparison"] == "Numerical drift · preserve both measurements"
    assert replay["difference"] == dict(
        field="result.rows[0].ppm", saved=encode(first), replay=encode(next_value)
    )
    assert replay["recomputed"]["rows"][0]["ppm"] == next_value
    assert act(tmp_path, "record", id=saved["id"]) == saved
