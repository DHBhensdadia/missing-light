"""Paired sampling, disclosure boundaries and independent fits on a frozen release."""

import json
import os
import random
import sqlite3
import subprocess
import sys
from contextlib import closing
from copy import deepcopy
from pathlib import Path

import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, Document, encode
from missing_light.inspection import render_view
from missing_light.job_plan import fingerprint
from missing_light.review_plan import allocate, packet, policy, prepare
from missing_light.review_report import agreement, report
from missing_light.review_store import initialize, open_ledger, refit
from missing_light.survey_signals import release


def save(path: Path, value: object) -> Path:
    path.write_text(encode(value), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def sample(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("profiles")
    examples = Path(__file__).parents[1] / "examples"
    subprocess.run(
        [sys.executable, "-I", str(examples / "release_trial.py"), str(folder)], check=True
    )
    doc = json.loads((folder / "current.json").read_bytes())
    rows = doc["records"]
    doc["records"] = [rows[1], rows[298], *rows[160:220]]
    source = save(folder / "study.json", doc)
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(examples / "review_trial.py"),
            str(source),
            str(folder / "plan.json"),
        ],
        check=True,
    )
    return folder


@pytest.fixture()
def frozen(sample: Path) -> Document:
    return prepare(sample / "study.json", sample / "plan.json")


def test_random_sample_precedes_targeting(sample: Path, frozen: Document) -> None:
    study = release(sample / "study.json")
    plan = frozen["plan"]
    for item in study["records"]:
        item.update(truth="negative", review="dismiss")
    assert allocate(deepcopy(study), plan) == frozen["allocation"]
    rows = frozen["study"]["records"]
    pool = [r["id"] for r in rows if "signals" in r]
    assigned = random.Random(plan["seed"]).sample(pool, 8)
    assert frozen["allocation"]["order"][:8] == assigned
    assert {"restricted input", "reserved control", "insufficient coverage"} <= {
        r["excluded"] for r in rows
    }
    plan.update(due_by="2000-01-01", minimum_value=5)
    assert allocate(deepcopy(study), plan)["order"] == assigned
    plan.update(due_by=None, minimum_value=0, minutes=128)
    a = allocate(study, plan)
    assert a["minutes"] <= 128 and a["order"][:8] == assigned
    assert any(r["excluded"] == "time limit" for r in study["records"])
    with pytest.raises(CaseError, match="Budget"):
        allocate(study, dict(plan, minutes=127))
    with pytest.raises(CaseError, match="Too few"):
        allocate(study, dict(plan, random=70, limit=80))


def test_priority_ties_and_urgency(sample: Path) -> None:
    study = release(sample / "study.json")
    plan = policy(sample / "plan.json", study)
    plan.update(random=1, limit=4)
    for r in study["records"]:
        r.update(control=False, flux=study["records"][0]["flux"], probability=None)
        plan["items"][r["id"]].update(minutes=4, deadline=None, value=2, access="team")
    order = allocate(study, plan)["order"]
    remaining = [r["id"] for r in study["records"] if r["id"] != order[0]]
    assert order[1:] == remaining[:3]
    plan["items"][remaining[-1]]["deadline"] = plan["as_of"]
    assert allocate(study, plan)["order"][1] == remaining[-1]


@pytest.mark.parametrize(
    "changes",
    [
        dict(reviewers=["North", "north"]),
        dict(adjudicator="South"),
        dict(products=[[]]),
        dict(random=0),
        dict(items={}),
        dict(as_of="2000-01-01"),
        dict(limit=True),
    ],
)
def test_invalid_policy(sample: Path, tmp_path: Path, changes: Document) -> None:
    settings = json.loads((sample / "plan.json").read_bytes())
    with pytest.raises(CaseError):
        policy(save(tmp_path / "plan", settings | changes), release(sample / "study.json"))


def returned(data: Document, name: str, rids: list[str]) -> Document:
    p = packet(data, name)
    tickets = {rid: t for t, rid in data["packets"][name]["tickets"].items()}
    answers = [
        dict(
            ticket=tickets[rid],
            verdict="candidate" if name == "North" else "uncertain",
            bin=15,
            confidence="low",
            access="private" if name == "North" else "team",
            reason="Central depression </script><img> " + name,
        )
        for rid in rids
    ]
    return dict(mode="return", batch=p["batch"], check=p["check"], reviewer=name, answers=answers)


def test_blind_packet_and_atomic_import(tmp_path: Path, frozen: Document) -> None:
    db = tmp_path / "work"
    initialize(db, frozen)
    with pytest.raises(FileExistsError):
        initialize(db, frozen)
    a, b = frozen["allocation"]["order"][:2]
    p = packet(frozen, "North")
    q = packet(frozen, "South")
    assert set(p) == {"mode", "reviewer", "cards", "check", "batch"}
    assert all(
        set(c) == {"ticket", "loss_ppm", "noise_ppm", "hours", "cadence", "period_days"}
        for c in p["cards"]
    )
    assert {c["ticket"] for c in p["cards"]}.isdisjoint(c["ticket"] for c in q["cards"])
    assert "South" not in render_view(p, "review")
    answer = returned(frozen, "North", [a])
    with open_ledger(db) as ledger:
        assert p == packet(ledger.data, "North")
        for key, value in (
            ("mode", "draft"),
            ("reviewer", "South"),
            ("check", "changed"),
            ("batch", q["batch"]),
        ):
            with pytest.raises(CaseError):
                ledger.accept(answer | {key: value})
        for change in (
            dict(bin=True),
            dict(verdict="yes"),
            dict(access=None),
            dict(ticket=q["cards"][0]["ticket"]),
            dict(reason=" "),
            dict(extra=True),
        ):
            with pytest.raises(CaseError):
                ledger.accept(answer | dict(answers=[answer["answers"][0] | change]))
        assert ledger.accept(answer) == dict(added=1, duplicates=0)
        assert ledger.accept(answer) == dict(added=0, duplicates=1)
    mixed = returned(frozen, "North", [b, a])
    mixed["answers"][1]["reason"] = "Revised"
    with pytest.raises(CaseError, match="overwritten"), open_ledger(db) as ledger:
        ledger.accept(mixed)
    with pytest.raises(CaseError, match="repeated"), open_ledger(db) as ledger:
        ledger.accept(mixed | dict(answers=mixed["answers"][:1] * 2))
    with open_ledger(db) as ledger:
        assert not ledger.pair(b)
        value = report(ledger)
        assert value["agreement"]["n"] == 0
        assert "Central depression" not in render_view(value, "review")
        assert all(
            not set(r).intersection(
                {
                    "signals",
                    "pair",
                    "truth",
                    "earlier",
                    "probability",
                    "profile",
                    "catalogue",
                    "history",
                }
            )
            for r in value["rows"]
        )
        with pytest.raises(CaseError, match="Both independent"):
            ledger.share(a, "team")
        with pytest.raises(CaseError, match="Both independent"):
            ledger.resolve(a, "Meridian", {})
        assert ledger.accept(returned(frozen, "South", [a]))["added"] == 1
        pair = report(ledger)
        assert pair["rows"][0]["disputed"]
        markup = render_view(pair, "review")
        assert "Central depression" in markup and "</script><img>" not in markup
        assert p == packet(ledger.data, "North")
        assert pair["arms"]["random"]["candidate_bounds"] == [0, 7 / 8]
        assert pair["arms"]["targeted"]["agreement"]["kappa"] is None


def test_agreement_with_unequal_marginals() -> None:
    a, b, c = "candidate", "reject", "uncertain"
    assert agreement([])["observed"] is None
    assert agreement([(c, c)])["kappa"] is None
    result = agreement([(a, a), (a, b), (b, b), (c, c), (c, b)])
    assert result["counts"] == [[1, 1, 0], [0, 1, 0], [0, 1, 1]]
    assert result["chance"] == 7 / 25
    assert result["kappa"] == pytest.approx(4 / 9)


def test_adjudication_permissions_and_independent_branch(tmp_path: Path, frozen: Document) -> None:
    a, b = frozen["allocation"]["order"][:2]
    for r in frozen["study"]["records"]:
        if r["id"] == b:
            r["request"]["access"] = "public"
        if r["id"] == a:
            r["flux"]["loss_ppm"][0] = None
    db = tmp_path / "case"
    initialize(db, frozen)
    with open_ledger(db) as ledger:
        for name in ("South", "North"):
            ledger.accept(returned(frozen, name, [a, b]))
        before = report(ledger)
        assert [v["author"] for v in ledger.pair(a)] == ["North", "South"]
        with pytest.raises(CaseError, match="disallows"):
            ledger.share(a, "public")
        case = ledger.share(a, "team")
        assert [v["author"] for v in case["snapshot"]["annotations"]] == ["South"]
        decision = dict(
            bin=14, verdict="reject", confidence="medium", reason="Offset", access="public"
        )
        with pytest.raises(CaseError, match="adjudicator"):
            ledger.resolve(a, "South", decision)
        with pytest.raises(CaseError, match="measured"):
            ledger.resolve(a, "Meridian", dict(decision, bin=0))
        for rid in (a, b):
            assert ledger.resolve(rid, "Meridian", decision) == dict(added=1)
            assert ledger.resolve(rid, "Meridian", decision) == dict(added=0)
        with pytest.raises(CaseError, match="overwritten"):
            ledger.resolve(a, "Meridian", dict(decision, bin=13))
        published = ledger.share(b, "public")
        assert [v["author"] for v in published["snapshot"]["annotations"]] == ["Meridian"]
        assert published["snapshot"]["publication"] == "local export only"
        assert "North" not in encode(published)
    original = deepcopy(case)
    for mask in ([14, 14], [15], [0], [12, 13, 16, 17, 18]):
        with pytest.raises(CaseError):
            refit(case, "Third", "central", mask, "Check", 15, "private")
    with pytest.raises(CaseError, match="widen"):
        refit(case, "Third", "central", [], "Check", 15, "public")
    result = refit(case, "Third", "central", [8, 10], "Check flank", 15, "private")
    assert case == original
    with open_ledger(db) as ledger:
        with pytest.raises(CaseError, match="new contributor"):
            ledger.merge(result | dict(author="north"))
        with pytest.raises(CaseError, match="reproduce"):
            ledger.merge(result | dict(fit=result["fit"] | dict(score=-1.0)))
        altered = deepcopy(result)
        snap = altered["parent"]["snapshot"]
        snap["profile"]["loss_ppm"][15] += 20
        with pytest.raises(CaseError, match="Changed"):
            ledger.merge(altered)
        altered["parent"]["checksum"] = fingerprint(snap)
        with pytest.raises(CaseError, match="Unknown snapshot"):
            ledger.merge(altered)
        rounded = deepcopy(result)
        rounded["fit"]["score"] += 1e-11
        assert ledger.merge(rounded)["added"] == 1
        assert ledger.merge(result)["added"] == 0
        for edit in (dict(access="team"), dict(author="third")):
            with pytest.raises(CaseError, match="overwritten"):
                ledger.merge(result | edit)
        after = report(ledger)
        assert after["agreement"] == before["agreement"]
        assert after["rows"][0]["pair"] == before["rows"][0]["pair"]
        history = after["rows"][0]["history"]
        assert history[-1]["body"]["fit"] == result["fit"]
        assert history[-1]["body"]["parent"] == case["checksum"]
        assert history[-1]["body"]["through"] < history[0]["seq"]
        assert "Third" not in encode(ledger.share(a, "team"))
    other = tmp_path / "different"
    initialize(other, frozen | dict(version="review/1", plan=frozen["plan"] | dict(limit=31)))
    with pytest.raises(CaseError, match="different"), open_ledger(other) as ledger:
        ledger.merge(result)


def test_recover_interrupted_update_and_detect_changed_campaign(
    tmp_path: Path, frozen: Document
) -> None:
    db = tmp_path / "work"
    initialize(db, frozen)
    a = frozen["allocation"]["order"][0]
    with pytest.raises(InterruptedError), open_ledger(db) as ledger:
        ledger.accept(returned(frozen, "North", [a]))
        raise InterruptedError
    with open_ledger(db) as ledger:
        assert ledger.events == {}
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute("UPDATE campaign SET checksum='stale'")
    with pytest.raises(CaseError, match="changed"), open_ledger(db):
        pass


def test_cli_restricts_coordinator_files_and_preserves_output(
    tmp_path: Path, sample: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "coordinator.db"
    assert (
        main(
            [
                "review",
                "plan",
                str(db),
                str(sample / "study.json"),
                str(sample / "plan.json"),
                "--json",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["cases"] == 24
    form = tmp_path / "review.html"
    cards = tmp_path / "cards.json"
    args = [
        "review",
        "packet",
        str(db),
        "North",
        "--html",
        str(form),
        "--save",
        str(cards),
        "--json",
    ]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["reviewer"] == "North"
    if os.name == "posix":
        assert all(f.stat().st_mode & 0o077 == 0 for f in (db, form, cards))
    original = form.read_bytes()
    assert main(args) == 2
    assert "error" in json.loads(capsys.readouterr().out)
    assert form.read_bytes() == original
    assert main(["review", "receive", str(db), str(cards), "--json"]) == 2
    assert "error" in json.loads(capsys.readouterr().out)


def test_preview_issues_nothing_and_save_matches_reviewed_content(
    tmp_path: Path, frozen: Document, capsys: pytest.CaptureFixture[str]
) -> None:
    rid = frozen["allocation"]["order"][0]
    for row in frozen["study"]["records"]:
        if row["id"] == rid:
            row["request"]["access"] = "public"
    db = tmp_path / "work.sqlite"
    initialize(db, frozen)
    output = tmp_path / "exchange.json"
    cmd = ["review", "export", str(db), rid, "--audience"]
    team = [*cmd, "team"]
    with open_ledger(db) as ledger:
        ledger.accept(returned(frozen, "North", [rid]))
    assert main([*team, "--preview"]) == 2
    assert "Both independent" in capsys.readouterr().err
    with open_ledger(db) as ledger:
        ledger.accept(returned(frozen, "South", [rid]))

    before = db.read_bytes()
    assert main([*team, "--preview"]) == 0
    text = capsys.readouterr().out
    assert "no copy issued" in text and "South" in text
    assert "North" not in text and "Central depression" not in text
    assert main([*team, "--preview", "--json"]) == 0
    raw = capsys.readouterr().out
    draft = json.loads(raw)
    original = draft["checksum"]
    assert original in text
    assert "North" not in raw and "South" in raw and "Central depression" in raw
    assert set(draft["snapshot"]["annotations"][0]) == {"author", "kind", "recorded", "body"}
    assert main([*cmd, "public", "--preview", "--json"]) == 0
    public = json.loads(capsys.readouterr().out)
    assert public["snapshot"]["annotations"] == []
    assert public["checksum"] != original
    assert list(tmp_path.iterdir()) == [db] and db.read_bytes() == before
    analysis = refit(draft, "Delta", "central", [], "Check centre", 15, "team")
    with pytest.raises(CaseError, match="issued copy"), open_ledger(db) as ledger:
        ledger.merge(analysis)
    with open_ledger(db) as ledger:
        ledger.resolve(
            rid,
            "Meridian",
            dict(bin=15, verdict="reject", confidence="medium", reason="Offset", access="team"),
        )
    save_args = [*team, "--save", str(output)]
    assert main([*save_args, "--expect", original]) == 2
    assert "preview again" in capsys.readouterr().err
    assert not output.exists()
    assert main([*team, "--preview", "--expect", original]) == 2
    assert "--save" in capsys.readouterr().err
    assert main([*team, "--preview", "--json"]) == 0
    current = capsys.readouterr().out
    checksum = json.loads(current)["checksum"]
    assert "Meridian" in current
    assert main([*team, "--save", str(db), "--expect", checksum]) == 2
    capsys.readouterr()
    with open_ledger(db, readonly=True) as ledger:
        assert ledger.db.execute("SELECT count(*) FROM issued").fetchone() == (0,)
    assert main([*save_args, "--expect", checksum]) == 0
    assert output.read_bytes() == current.encode()
    capsys.readouterr()
    analysis = refit(json.loads(current), "Delta", "central", [], "Check centre", 15, "team")
    with open_ledger(db) as ledger:
        assert ledger.merge(analysis)["added"] == 1
        exported = ledger.preview(rid, "team")["snapshot"]["annotations"][-1]
        assert exported["body"]["parent"] == checksum
        assert "through" not in exported["body"] and "seq" not in exported
    assert main([*cmd, "public", "--save", str(tmp_path / "public.json")]) == 0
    assert json.loads((tmp_path / "public.json").read_bytes()) == public


def test_check_issuance_after_interrupted_export(
    frozen: Document, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from missing_light import snapshots

    db = tmp_path / "coordinator"
    rid = frozen["allocation"]["order"][0]
    initialize(db, frozen)
    with open_ledger(db) as ledger:
        for author in ("North", "South"):
            ledger.accept(returned(frozen, author, [rid]))
    saved = tmp_path / "copy.json"
    with pytest.raises(InterruptedError), open_ledger(db) as ledger:
        save(saved, ledger.share(rid, "team"))
        raise InterruptedError
    args = ["review", "verify", str(db), str(saved), "--json"]
    before = db.read_bytes()
    assert main(args) == 2
    assert "Keep the file private" in json.loads(capsys.readouterr().out)["error"]
    assert before == db.read_bytes()
    with open_ledger(db) as ledger:
        issued = ledger.share(rid, "team")
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out) == dict(
        issued=True, audience="team", checksum=issued["checksum"]
    )
    backup = tmp_path / "backup"
    recovered = tmp_path / "restored"
    receipt = snapshots.create(db, backup)
    assert receipt["store"] == "review"
    snapshots.restore(backup, recovered, receipt["sha256"])
    assert main(["review", "verify", str(recovered), str(saved)]) == 0
    changed = deepcopy(issued)
    changed["snapshot"]["annotations"] = []
    changed["checksum"] = fingerprint(changed["snapshot"])
    save(saved, changed)
    assert main(args) == 2
