"""Diagnostic evidence in the local study workspace."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from missing_light import demo_fields
from missing_light.desk_archive import binary, journal, pack
from missing_light.desk_cli import VERSION, dispatch
from missing_light.evidence import CaseError, Document, decode, encode


def act(root: Path, action: str, **data: object) -> Document:
    return dispatch(root, dict(format=VERSION, action=action, input=data))


def case(root: Path, operation: str, **data: object) -> Document:
    return act(root, "diagnostic", operation=operation, **data)


def packed(data: Document) -> str:
    return pack(encode(data).encode())


def test_draft_remeasures_common_exposures(tmp_path: Path) -> None:
    original = case(tmp_path, "field", example="localize")
    assert "inputs" not in original
    key = original["id"]
    p = original["result"]["pixels"]
    loss = original["result"]["localize"]["layers"][0]
    assert loss["near"] == ["Companion"] and loss["image"][42] > 0
    mask = p["masks"][0] + [42]
    edit = case(tmp_path, "aperture", parent=key, mask=mask)
    assert edit["parent"] == key
    q = edit["result"]["pixels"]
    frame = q["frames"][72]
    assert frame["cadence"] == 801
    assert frame["sums"][1] - frame["sums"][0] == pytest.approx(frame["flux"][42])
    a, b = q["photometry"]["apertures"]
    assert b["delta"] == pytest.approx(b["depth"] - a["depth"])
    assert b["depth"] == pytest.approx(0.019278, abs=0.000001)
    for bad in ([], None, [-1], [81]):
        with pytest.raises(CaseError):
            case(tmp_path, "aperture", parent=key, mask=bad)
    assert case(tmp_path, "load", id=key) == original
    export = decode(binary(case(tmp_path, "export", id=key)["file"]))
    cfg = decode(binary(export["inputs"]["manifest"]))
    study = dict(study="../field.json")
    with pytest.raises(CaseError):
        case(tmp_path, "field", manifest=packed({**cfg, **study}), files=export["inputs"]["files"])
    with pytest.raises(CaseError, match="plain filename"):
        case(tmp_path, "field", manifest=packed(dict(pixels="../other", light=None)), files=[])


def test_detector_survives_missing_projection(tmp_path: Path) -> None:
    moving = case(tmp_path, "field", example="moving")["result"]
    assert moving["localize"]["verdict"] == "possible moving source"
    field = case(tmp_path, "field", example="detector")
    d = field["result"]
    assert d["localize"] is None
    assert d["pixels"]["info"]["coordinates"] is None
    assert d["pixels"]["photometry"]["tracks"] == moving["pixels"]["photometry"]["tracks"]
    assert d["pixels"]["photometry"]["tracks"]
    for sample in ("missing", "unresolved"):
        loc = case(tmp_path, "field", example=sample)["result"]["localize"]
        assert loc["verdict"] == "no catalogue overlap"


def test_detector_vote_is_not_clock_identity(tmp_path: Path) -> None:
    shared = case(tmp_path, "signals", example="detectors")["result"]
    assert [d["maximum"] for d in shared["detectors"]] == [6, 0]
    pair = shared["links"]["pairs"][0]
    assert pair["matched"] == 3 and len(pair["common"]) == 2
    cfg = dict(
        start_jd="2457000",
        end_jd="2457012",
        bin_minutes=60,
        radius_arcsec=40,
        series=[],
        positions=[dict(target="A", ra=20, dec=10), dict(target="B", ra=20.001, dec=10)],
        signals=[
            demo_fields.clock("first", "A", 2, 0.75),
            demo_fields.clock("second", "B", 2, 1.34),
        ],
        known=[],
    )
    d = case(tmp_path, "signals", manifest=packed(cfg), files=[])["result"]
    offset = d["links"]["pairs"][0]
    assert not d["detectors"] and not offset["edge"] and not offset["common"]
    assert offset["matched"] == 0


def test_missing_parity_and_exact_objection(tmp_path: Path) -> None:
    visit = act(tmp_path, "transit_example", partial=False)["id"]
    grid = dict(
        period_days=[1.4, 3.9],
        duration_hours=[2, 2.7, 3],
        drift_fraction=0.2,
        density_g_cm3=[0.2, 4],
        depth_ppm=[700, 15000],
        threshold=7,
    )

    def run(kind: str, **kw: object) -> Document:
        return act(tmp_path, "analyse", parent=visit, kind=kind, params=dict(grid=grid, **kw))

    search = run("periodic")
    a = run("vet", link=dict(run=search["id"], index=0))
    assert a["result"]["sectors"][0]["revision"] == visit
    assert a["result"]["clock"]["origin"] == "searched"
    b = run("vet", clock=["2457004.2", "3.2", "2.7"])
    for result, missing in ((a, "odd"), (b, "even")):
        parity = result["result"]["local"]["parity"]
        assert parity[missing] is None and parity["difference"] is None
    case(tmp_path, "note", run=a["id"], index=1, body="Check the gap.")
    (note,) = case(tmp_path, "index")["notes"]
    assert note["run"] == a["id"] and note["hypothesis"] == a["result"]["explanations"][1]["name"]
    with pytest.raises(CaseError):
        case(tmp_path, "note", run=search["id"], index=0, body="Wrong kind")


def test_first_open_survives_prior_change_and_failure(tmp_path: Path) -> None:
    plan = case(tmp_path, "forecast", example=True)
    key = plan["id"]
    assert plan["result"]["result"] is None
    first = case(tmp_path, "reveal", parent=key, visit="rotated", sample="rotated")
    assert first["result"]["access"]["previous"] == 0
    revised = case(tmp_path, "forecast", parent=key, scenario=0, prior=0.05)
    assert revised["result"]["forecast"] != plan["result"]["forecast"]
    replay = case(tmp_path, "reveal", parent=revised["id"], visit="rotated", sample="rotated")
    assert replay["result"]["access"]["previous"] == 1
    assert case(tmp_path, "load", id=first["id"]) == first
    with pytest.raises(CaseError):
        case(tmp_path, "reveal", parent=key, visit="east", file=packed(dict(visit="wrong")))
    gap = case(tmp_path, "reveal", parent=key, visit="east", sample="gap")["result"]
    assert gap["access"]["previous"] == 1
    assert gap["result"]["status"] == "no usable measurement"
    changed = case(tmp_path, "reveal", parent=key, visit="repeat", sample="changed")
    assert changed["result"]["result"]["status"] == "incompatible fit"
    before = case(tmp_path, "index")["opened"]
    with journal(tmp_path) as db:
        db.execute("UPDATE diagnostics SET result='{}' WHERE id=?", (key,))
    with pytest.raises(CaseError, match="changed"):
        case(tmp_path, "reveal", parent=key, visit="east", sample="gap")
    assert case(tmp_path, "index")["opened"] == before


def test_shared_pixel_uncertainty_and_reuse(tmp_path: Path) -> None:
    field = case(tmp_path, "field", example="localize")
    moment = case(tmp_path, "moments", parent=field["id"], visit="later")
    m = decode(binary(moment["file"]))
    inputs = decode(binary(case(tmp_path, "export", id=field["id"])["file"]))["inputs"]
    directory = tmp_path / "example"
    demo_fields.host(directory, training_only=True)
    spec = decode((directory / "study.json").read_bytes())
    assert not (directory / "rotated.json").exists()
    spec["training"]["mid_jd"] = "2458975"
    train = m["training"]
    for factor in (0.5, 2):
        spec["designs"] = [
            dict(
                visit="later",
                sector=1,
                mask="Pipeline",
                mid_jd="2459000",
                covariance=[[factor * x for x in row] for row in train["covariance"]],
                response=spec["training"]["response"],
            )
        ]
        key = case(tmp_path, "forecast", file=packed(spec))["id"]
        if factor < 1:
            with pytest.raises(CaseError, match="precision"):
                case(tmp_path, "reveal", parent=key, visit="later", **inputs)
        else:
            later = case(tmp_path, "reveal", parent=key, visit="later", **inputs)["result"]
            assert later["access"]["previous"] >= 2
            assert later["result"]["observed"] == train["observed"]
            assert later["result"]["measurement"]["pixels"] == m["pixels"]


def test_two_readers_cannot_both_be_first(tmp_path: Path) -> None:
    plan = case(tmp_path, "forecast", example=True)

    def reveal() -> int:
        event = case(tmp_path, "reveal", parent=plan["id"], visit="rotated", sample="rotated")
        return int(event["result"]["access"]["previous"])

    with ThreadPoolExecutor(max_workers=2) as readers:
        futures = [readers.submit(reveal) for _ in range(2)]
        assert sorted(task.result() for task in futures) == [0, 1]
