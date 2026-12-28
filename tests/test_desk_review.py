"""End-to-end boundaries for the coordinator, portable studies and recipient."""

from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from missing_light import demo_review
from missing_light.desk_archive import binary, pack
from missing_light.desk_cli import VERSION, dispatch
from missing_light.evidence import CaseError, Document, decode, encode


def ask(root: Path, op: str, **params: object) -> Document:
    return dispatch(root, dict(format=VERSION, action="review", input=dict(op=op, **params)))


def start(root: Path, page: str, **params: object) -> Document:
    return ask(root, "start", page=page, example=True, **params)


def packed(doc: Document) -> str:
    return pack(encode(doc).encode())


def test_worker_never_gets_held_out_answers(tmp_path: Path) -> None:
    p = start(tmp_path, "model")
    key = p["meta"]["id"]
    state = p["result"]["progress"]
    assert state["completed"] == 2 and state["remaining"] > 0
    progress = ask(tmp_path, "load", id=key)["result"]["progress"]
    assert progress["completed"] == 2
    data = binary(ask(tmp_path, "portable", id=key)["result"]["file"])
    with ZipFile(BytesIO(data)) as folder:
        assert set(folder.namelist()) == {"request.json", "development.json", "blind.json"}
        for row in decode(folder.read("blind.json")):
            assert row is None or "labels" not in row
    result = ask(tmp_path, "finish", id=key)["result"]
    assert result["receipt"]["request"] == state["request"]
    assert result["receipt"]["compared"] > 0
    bins = result["audit"]["tasks"]["cause"]["methods"]["balanced"]["calibration"]["bins"]
    assert any(v["count"] == 0 and v["observed"] is None for group in bins for v in group)
    with pytest.raises(CaseError, match="sealed"):
        ask(tmp_path, "finish", id=key)


def test_prediction_date_and_answer_boundary(tmp_path: Path) -> None:
    source = tmp_path / "dated"
    demo_review.replay(source)
    spec = decode((source / "snapshot.json").read_bytes())
    cat = pack((source / "catalogue.json").read_bytes())
    with pytest.raises(CaseError, match="cutoff"):
        ask(
            tmp_path,
            "start",
            page="replay",
            snapshot=packed(dict(spec, catalogue=dict(spec["catalogue"], available="2099-01-01"))),
            catalogue=cat,
        )
    with pytest.raises(CaseError):
        ask(
            tmp_path,
            "start",
            page="replay",
            snapshot=packed(spec),
            catalogue=cat,
            file=pack((source / "outcomes.json").read_bytes()),
        )
    assert not ask(tmp_path, "index")["studies"]
    saved = ask(
        tmp_path,
        "start",
        page="replay",
        snapshot=pack((source / "snapshot.json").read_bytes()),
        catalogue=cat,
    )
    key = saved["meta"]["id"]
    frozen = saved["result"]["study"]
    assert set(frozen) == {"record", "checksum"}
    assert all(row["label"] is None for row in frozen["record"]["cases"])
    keyfile = pack((source / "outcomes.json").read_bytes())
    wrong = decode(binary(keyfile))
    wrong["snapshot"] = "0" * 64
    with pytest.raises(CaseError, match="matching snapshot"):
        ask(tmp_path, "reveal", id=key, file=packed(wrong))
    assert ask(tmp_path, "load", id=key)["result"]["study"] == frozen
    after = ask(tmp_path, "reveal", id=key, file=keyfile)["result"]["study"]
    assert after["record"] == frozen["record"] and set(after["analysis"]) == {
        "independent",
        "proxy",
    }
    assert decode(binary(ask(tmp_path, "frozen", id=key)["result"]["file"])) == frozen
    with pytest.raises(CaseError, match="already"):
        ask(tmp_path, "reveal", id=key, file=keyfile)


def test_paired_review_keeps_unreturned_cases_sealed(tmp_path: Path) -> None:
    item = start(tmp_path, "queue", minutes=128)
    key = item["meta"]["id"]
    report = item["result"]["report"]
    assert report["allocation"]["minutes"] <= 128
    assert sum(r["arm"] == "random" for r in report["rows"]) == 8
    first, second = report["allocation"]["order"][:2]

    def act(op: str, **args: object) -> Document:
        value: Document = ask(tmp_path, op, id=key, **args)["result"]
        return value

    with pytest.raises(CaseError, match="Freeze"):
        act("packet", slot=0)
    act("freeze", expect=report["campaign"])
    act("draft", case=first, note="private-canary", revision=0)
    with pytest.raises(CaseError, match="newer"):
        act("draft", case=first, note="stale", revision=0)
    pending = act("pending")
    assert pending["report"]["allocation"] == report["allocation"]
    assert pending["notes"][first]["note"] == "private-canary" and pending["pending"][0]["ids"]
    raw = binary(act("packet", slot=0)["file"])
    assert b"private-canary" not in raw and b"South" not in raw and first.encode() not in raw
    one = act("sample", case=first, slot=0)
    assert one["report"]["agreement"]["n"] == 0 and "Central loss" not in encode(one)
    assert "North" not in encode(one) and "South" not in encode(one)
    with pytest.raises(CaseError, match="Both independent"):
        act("preview", case=first, audience="team")
    paired = act("sample", case=first, slot=1)
    assert paired["report"]["agreement"]["n"] == 1
    assert paired["report"]["rows"][0]["disputed"]
    token = act("preview", case=first, audience="team")["preview"]["checksum"]
    act(
        "resolve",
        case=first,
        author="Meridian",
        decision=dict(
            verdict="uncertain", reason="Check baseline", bin=15, access="team", confidence="low"
        ),
    )
    with pytest.raises(CaseError, match="preview"):
        act("issue", case=first, audience="team", expect=token)
    token = act("preview", case=first, audience="team")["preview"]["checksum"]
    copy = act("issue", case=first, audience="team", expect=token)["file"]
    assert b"private-canary" not in binary(copy)
    assert act("check-copy", file=copy)["checked"]["issued"]
    refit = ask(
        tmp_path,
        "refit",
        author="Analyst",
        file=copy,
        access="team",
        mask=[],
        reason="Test duration",
        method="flexible",
        bin=15,
    )["file"]
    with pytest.raises(CaseError, match="another case"):
        act("attach", case=second, file=refit)
    result = act("attach", case=first, file=refit)["report"]
    assert result["rows"][0]["pair"] == paired["report"]["rows"][0]["pair"]
    assert [r["kind"] for r in result["rows"][0]["history"]] == ["adjudication", "reanalysis"]


def test_copy_needs_manifest_and_original_masks(tmp_path: Path) -> None:
    item = start(tmp_path, "export")
    key = item["meta"]["id"]
    digest = item["result"]["sha256"]
    with pytest.raises(CaseError, match="preview"):
        ask(tmp_path, "send", id=key, kind="case", expect="stale")
    raw = binary(ask(tmp_path, "send", id=key, kind="case", expect=digest)["result"]["file"])
    assert ask(tmp_path, "recipient", file=pack(raw), expect=digest)["verified"]
    with pytest.raises(CaseError, match="expected digest"):
        ask(tmp_path, "recipient", file=pack(raw), expect="bad")
    with ZipFile(BytesIO(raw)) as original:
        modified = BytesIO()
        with ZipFile(modified, "w") as files:
            for name in original.namelist():
                data = original.read(name)
                if name == "v01/spec.json":
                    spec = decode(data)
                    del spec["sources"][0]["mask"]
                    data = encode(spec).encode()
                files.writestr(name, data)
    with pytest.raises(CaseError, match="mask"):
        ask(tmp_path, "recipient", file=pack(modified.getvalue()), expect=digest)
    extra = BytesIO()
    with ZipFile(extra, "w") as files:
        files.writestr("../other", "unexpected")
    with pytest.raises(CaseError, match="Unexpected"):
        ask(tmp_path, "recipient", file=pack(extra.getvalue()), expect=digest)


def test_practice_keys_require_two_sealed_rounds(tmp_path: Path) -> None:
    item = start(tmp_path, "practice")
    key = item["meta"]["id"]
    for step in range(2):
        view = item["result"]
        assert view["step"] == step and "feedback" not in view and "expected" not in encode(view)
        v = view["packet"]
        answers = [
            dict(
                ticket=x["ticket"],
                decision="defer",
                note="Check coverage",
                reason=next(iter(v["options"])),
            )
            for x in v["cards"]
        ]
        reply = dict(
            mode="practice-return", check=v["check"], lesson=v["lesson"], step=step, answers=answers
        )
        item = ask(tmp_path, "answer", id=key, answer=reply)
    assert len(ask(tmp_path, "load", id=key)["result"]["feedback"]) == 2
    reply["answers"][0]["note"] = "replacement"
    with pytest.raises(CaseError, match="sealed"):
        ask(tmp_path, "answer", id=key, answer=reply)
    with pytest.raises(CaseError):
        ask(tmp_path, "packet", id=key, slot=0)


def test_watch_restores_the_contiguous_cursor(tmp_path: Path) -> None:
    first = start(tmp_path, "monitor", watch=True)
    key = first["meta"]["id"]
    assert first["result"]["watch"]["gaps"] == [2]
    fill = ask(tmp_path, "ingest", id=key)["result"]["watch"]
    duplicate = ask(tmp_path, "ingest", id=key)["result"]["watch"]
    assert fill["cursor"] == 3 and duplicate["added_batches"] == []
    assert duplicate["events"] == ask(tmp_path, "load", id=key)["result"]["watch"]["events"]
    with pytest.raises(CaseError):
        ask(tmp_path, "load", id="../wrong")
