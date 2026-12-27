"""Exercise local revision, replay, reader and disconnected worker boundaries."""

import json
import shutil
from pathlib import Path

import pytest

from missing_light import desk_science
from missing_light.atlas_cli import workspace
from missing_light.cli import command_parser
from missing_light.desk_archive import journal, pack
from missing_light.desk_cli import VERSION, dispatch
from missing_light.evidence import CaseError, Document, encode

EXAMPLES = Path(__file__).parents[1] / "examples"


def act(root: Path, verb: str, **data: object) -> Document:
    return dispatch(root, dict(format=VERSION, action=verb, input=data))


def night(root: Path, clock: str = "BTJD_TDB", label: str = "Night A") -> Document:
    mapping = json.loads((EXAMPLES / "night.json").read_bytes())
    mapping.update(observation=label, clock=clock)
    data = dict(mapping=mapping, file=pack((EXAMPLES / "night.csv").read_bytes()))
    review = act(root, "import", **data)
    return act(root, "import", **data, preview=review["id"], save=True)


def test_reader_boundary(tmp_path: Path) -> None:
    parser = command_parser()
    local = workspace(parser, local=True)
    offline = workspace(parser)
    assert "connect-src 'self'" in local and 'id="workbench"' in local
    assert "connect-src" not in offline and 'id="workbench"' not in offline
    assert "X-Study" not in offline
    assert local.count("</script>") == offline.count("</script>") == 2
    with pytest.raises(CaseError):
        dispatch(tmp_path, dict(action="register", input={}, format="older"))
    with pytest.raises(CaseError):
        act(tmp_path, "unknown")
    assert not list(tmp_path.glob("*.html"))


def test_read_only_preview_and_unsupported_clock(tmp_path: Path) -> None:
    raw = (EXAMPLES / "night.csv").read_bytes()
    mapping = json.loads((EXAMPLES / "night.json").read_bytes())
    assert act(tmp_path, "columns", file=pack(raw))["header"][2] == "mag"
    data = dict(mapping=mapping, file=pack(raw))
    proposal = act(tmp_path, "import", **data)
    assert not act(tmp_path, "register")["sources"]
    mapping["reference_mag"] = 11
    with pytest.raises(CaseError, match="changed"):
        act(tmp_path, "import", **data, save=True, preview=proposal["id"])
    assert not act(tmp_path, "register")["sources"]
    unknown = night(tmp_path, "unknown")
    assert unknown["report"]["rows"][1]["native_time"] == "1.01"
    assert unknown["report"]["rows"][1]["time"] is None
    assert unknown["report"]["rows"][1]["flux"] == pytest.approx(0.9817479430199848)
    with pytest.raises(CaseError, match="unresolved"):
        act(tmp_path, "table", parent=unknown["id"])
    ready = night(tmp_path)
    assert ready["saved"] and not night(tmp_path)["saved"]
    assert ready["report"]["coverage"]["lost"] == 2
    assert len(act(tmp_path, "register")["sources"]) == 2
    key = ready["id"]
    assert act(tmp_path, "original", parent=key)["file"] == pack(raw)
    assert act(tmp_path, "lag", parent=key, count=1)["pairs"] == 2
    no = act(tmp_path, "lag", parent=key, count=100)
    assert no["pairs"] == 0 and no["median_absolute_difference"] is None
    with journal(tmp_path) as db:
        db.execute("UPDATE sources SET original=? WHERE id=?", (raw + b" ", key))
    with pytest.raises(CaseError, match="changed"):
        act(tmp_path, "table", parent=key)


def test_clocks_notes_and_replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    parent = night(tmp_path)["id"]
    note = dict(parent=parent, author="observer", body="Gap\nkeep the original.")
    saved = act(tmp_path, "draft", **note)
    other = night(tmp_path, label="Night B")["id"]
    with pytest.raises(CaseError, match="changed"):
        act(tmp_path, "attach", **note, draft=saved["id"], head=parent, selection=parent)
    assert act(tmp_path, "register")["notes"][0]["body"] == note["body"]
    with pytest.raises(CaseError, match="changed"):
        act(tmp_path, "attach", **note, draft=saved["id"], head=other, selection=other)
    act(tmp_path, "attach", **note, draft=saved["id"], head=other, selection=parent)
    with pytest.raises(CaseError, match="exact draft"):
        act(tmp_path, "attach", **note, draft=saved["id"], head=other, selection=parent)
    # Timed data with a discontinuity, a protected dip and one excluded input.
    csv = "n,t,f,q\n" + "".join(
        f"{i},{1 + i / 100:.18f},{990 if i in (45, 46) else 1000},{int(i == 8)}\n"
        for i in range(95)
        if i not in range(40, 45)
    )
    m = json.loads((EXAMPLES / "night.json").read_bytes())
    m.update(
        kind="flux", unit="relative", columns=dict(cadence="n", time="t", flux="f", quality="q")
    )
    del m["reference_mag"]
    args = dict(mapping=m, file=pack(csv.encode()))
    proposal = act(tmp_path, "import", **args)
    key = act(tmp_path, "import", **args, save=True, preview=proposal["id"])["id"]
    assert act(tmp_path, "source", parent=key)["report"]["rows"][3]["native_time"] == f"{1.03:.18f}"
    params = dict(method="median", gap=0.5, window=6, epoch="1.45", period="1", duration="1.2")
    run = act(tmp_path, "analyse", kind="baseline", parent=key, params=params)
    assert run["result"]["segments"] == 2 and run["result"]["predicted"] > 0
    assert run["result"]["rows"][8]["segment"] is None
    assert act(tmp_path, "replay", id=run["id"])["comparison"] == "Exact scientific match"
    monkeypatch.setattr(desk_science, "environment", lambda: dict(python="changed"))
    assert "withheld" in act(tmp_path, "replay", id=run["id"])["comparison"]
    with journal(tmp_path) as db:
        db.execute("DELETE FROM sources WHERE id=?", (key,))
    with pytest.raises(CaseError, match="Missing source"):
        act(tmp_path, "replay", id=run["id"])
    assert act(tmp_path, "record", id=run["id"])["result"] == run["result"]


def test_catalogue_and_blind_limits(tmp_path: Path) -> None:
    stars = json.loads((EXAMPLES / "stars.json").read_bytes())
    query = dict(epoch=2010, radius=2, name="Variable A")
    r = act(tmp_path, "match", file=pack(encode(stars).encode()), **query)
    assert r["review"] and len(r["matches"]) == 2
    stars["stars"][0]["id"] = "TIC 00017"
    r = act(tmp_path, "match", file=pack(encode(stars).encode()), **query)
    assert any(
        star["id"] == "TIC:17" and star["native"]["id"] == "TIC 00017" for star in r["matches"]
    )
    del stars["stars"][0]["epoch"]
    r = act(tmp_path, "match", file=pack(encode(stars).encode()), **query)
    assert len(r["unresolved"]) == 2 and r["identity"] is None
    assert act(tmp_path, "validation") == {"status": "withheld"}
    with pytest.raises(CaseError):
        act(tmp_path, "validation", name="../x", file=pack(b"x"), reveal=True)
    d = act(
        tmp_path,
        "profile",
        file=pack((EXAMPLES / "stellar.json").read_bytes()),
        tic=17,
        solution="photometry",
    )
    assert d["selected"] == "photometry"


def prepare(root: Path, period: str = "1") -> str:
    tables = []
    for name in ("A", "B"):
        for i in range(2):
            item = json.loads((EXAMPLES / "window.json").read_bytes())
            item.update(target=name, observation=f"visit {i}", reference_jd=str(2457000 + i * 10))
            tables.append(pack(encode(item).encode()))
    plan = act(
        root,
        "prepare",
        files=tables,
        sources=[],
        grid=dict(
            reference="2457000", epochs=["1"], periods=[period], duration_hours="1.2", minimum=2
        ),
    )
    return str(plan["request"])


def test_restart_corruption_and_portable_round_trip(tmp_path: Path) -> None:
    home = tmp_path / "desk"
    worker = tmp_path / "worker"
    home.mkdir()
    worker.mkdir()
    key = prepare(home)
    assert prepare(home) == key and len(act(home, "register")["jobs"]) == 1
    assert act(home, "pilot", request=key)["evaluations"] == 36
    outbound = act(home, "outbound", request=key)
    packet = pack(encode(outbound).encode())
    assert act(worker, "receive", packet=packet)["request"] == key
    first = act(worker, "step", request=key)
    assert first["verified"] == 1 and first["stopped"] == "target limit"
    assert act(worker, "status", request=key)["verified"] == 1
    with pytest.raises(CaseError):
        act(worker, "return", request=key)
    second = act(worker, "step", request=key)
    assert second["verified"] == 2 and second["added"] == 1
    assert act(worker, "step", request=key)["attempted"] == 0
    incoming = act(worker, "return", request=key)
    receipt = pack(encode(incoming).encode())
    with pytest.raises(CaseError, match="different request"):
        act(home, "accept", request=prepare(home, "1.003"), packet=receipt)
    bad = {**incoming, "files": dict(incoming["files"])}
    bad["files"][second["items"][1]["key"]] = pack(b"{}")
    with pytest.raises(CaseError, match="Damaged"):
        act(home, "accept", request=key, packet=pack(encode(bad).encode()))
    assert act(home, "status", request=key)["verified"] == 0
    assert act(home, "accept", request=key, packet=receipt)["added"] == 2
    assert act(home, "accept", request=key, packet=receipt)["added"] == 0
    table = next(p for p in (worker / key).glob("*.json") if p.name != "request.json")
    backup = tmp_path / "safe.json"
    shutil.move(table, backup)
    assert act(worker, "status", request=key)["failed"] == 1
    table.write_bytes(b"{}")
    assert act(worker, "status", request=key)["failed"] == 1
    table.write_bytes(backup.read_bytes())
    assert act(worker, "status", request=key)["verified"] == 2
    outbound["files"]["../unexpected"] = pack(b"x")
    with pytest.raises(CaseError, match="Unexpected transfer"):
        act(worker, "receive", packet=pack(encode(outbound).encode()))
    assert not (tmp_path / "unexpected.json").exists()
