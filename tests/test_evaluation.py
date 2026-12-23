import json
import subprocess
import sys
from pathlib import Path

import pytest

from missing_light.cli import main
from missing_light.evaluation import evaluate
from missing_light.evidence import CaseError, Document, digest, encode
from missing_light.reference import Collection


def claim(code: str = "CP", host: str | None = "A", when: str = "2020-01-01") -> Document:
    return {"available": when, "source": "evidence", "host": host, "disposition": code}


def signal(**changes: object) -> Document:
    return {
        "id": "s",
        "source": "linear clock",
        "target": "A",
        "period_days": "2",
        "duration_hours": "2.4",
        "epoch_bjd": "2457000",
        "claims": [claim()],
        "available": "2020-01-01",
        **changes,
    }


def alert(**changes: object) -> Document:
    return {
        "id": "a",
        "observation": "obs",
        "planet": True,
        "period_days": "2",
        "epoch_bjd": "2457000",
        **changes,
    }


def study(*signals: Document, **changes: object) -> Collection:
    data = {
        "schema": 1,
        "clock": "BJD_TDB",
        "captured": "2024-01-01",
        "as_of": "2023-01-01",
        "first_blind_sector": 9,
        "observations": [
            {
                "id": "obs",
                "target": "A",
                "sector": 9,
                "known": False,
                "parents": [],
                "neighbors": [],
                "sha256": digest(b"example"),
                "start_bjd": "2457000",
                "end_bjd": "2457010",
            }
        ],
        "signals": signals,
        **changes,
    }
    return Collection.parse(encode(data).encode())


def score(book: Collection, *alerts: Document, **changes: object) -> Document:
    raw = encode(
        {"snapshot": book.fingerprint, "role": "blind", "alerts": alerts, **changes}
    ).encode()
    return evaluate(book, raw)


@pytest.mark.parametrize(
    ("epoch", "period", "status"),
    [
        ("2456996", "2", "matched"),
        ("2457000.025", "2", "matched"),
        ("2457000.025000000000000001", "2", "unmatched"),
        ("2457000", "2.005", "matched"),
        ("2457000", "2.005000000000000001", "unmatched"),
        ("2457000", "2.5", "unmatched"),
        ("2457001", "2", "unmatched"),
        ("2457000", "1", "alias"),
        ("2457000", "4", "alias"),
        ("2457002", "4", "alias"),
    ],
)
def test_linear_clock_limits(epoch: str, period: str, status: str) -> None:
    report = score(study(signal()), alert(epoch_bjd=epoch, period_days=period))
    row = report["alerts"][0]
    assert row["status"] == status
    assert report["policies"]["agreement"]["scored"] == int(status == "matched")
    if status == "matched":
        assert row["candidates"][0]["limit_s"] == 2160
    if status == "alias":
        assert row["candidates"][0]["kind"] == ("double" if period == "4" else "half")


def test_competing_predictions_and_signals_do_not_get_duplicate_credit() -> None:
    for result in [
        score(study(signal(), signal(id="two")), alert()),
        score(study(signal()), alert(), alert(id="two")),
    ]:
        assert result["policies"]["latest"]["accuracy"] is None
        assert all(row["status"] == "ambiguous" for row in result["alerts"])
        assert all(row["reason"] == "ambiguous" for row in result["unrecovered"])


@pytest.mark.parametrize(
    ("claims", "agreement", "latest"),
    [
        ([claim(), claim("FP", None, "2021-01-01")], "conflict", "rejected"),
        ([claim(), claim("FP", None)], "conflict", "conflict"),
        ([claim(), claim("FP", None, "2024-01-01")], "planet", "planet"),
        ([claim("FA", None)], "rejected", "rejected"),
        ([claim("EB", "B")], "rejected", "rejected"),
        ([claim("KP")], "planet", "planet"),
        ([claim("CP", None)], "unknown_host", "unknown_host"),
        ([claim("CP", "B")], "off_target", "off_target"),
        ([claim("PC")], "unresolved", "unresolved"),
        ([claim("APC")], "unresolved", "unresolved"),
        ([claim("UNKNOWN")], "unresolved", "unresolved"),
        ([], "unlabelled", "unlabelled"),
        ([claim(), claim("EB", "B", "2021-01-01")], "host_conflict", "host_conflict"),
    ],
)
def test_claim_rules_and_cutoff(claims: list[Document], agreement: str, latest: str) -> None:
    report = score(study(signal(claims=claims)), alert())
    row = report["alerts"][0]
    assert row["agreement"] == agreement and row["latest"] == latest
    if agreement not in ("planet", "rejected"):
        assert report["policies"]["agreement"]["scored"] == 0


def test_missing_unseen_wrong_target_and_single_event() -> None:
    for book in [study(), study(signal(target="B")), study(signal(available="2024-01-01"))]:
        result = score(book, alert())
        assert result["unlabelled"] == ["obs"] and result["alerts"][0]["status"] == "unmatched"
        assert result["policies"]["latest"]["fp"] == 0
    once = score(study(signal(period_days="11")), alert(period_days="11"))
    assert once["unrecovered"][0]["reason"] == "short_span"
    empty = score(study(signal()))
    assert empty["unrecovered"][0]["centers"] == 6
    assert empty["policies"]["agreement"]["accuracy"] is None


def test_invalid_or_stale_predictions() -> None:
    book = study(signal())
    for change in [
        {"snapshot": "wrong"},
        {"role": "quarantine"},
        {"role": "train"},
        {"label": "CP"},
    ]:
        with pytest.raises(CaseError):
            score(book, alert(), **change)
    for batch in [
        [alert(), alert()],
        [alert(planet=1)],
        [alert(period_days="0")],
        [alert(observation="wrong")],
        [alert(truth=True)],
    ]:
        with pytest.raises(CaseError):
            score(book, *batch)


def test_command_line_trial(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    folder = tmp_path / "local trial"
    demo = Path(__file__).parents[1] / "examples/reference_trial.py"
    subprocess.run([sys.executable, str(demo), str(folder)], check=True)
    snapshot = str(folder / "study.json")
    alerts = str(folder / "alerts.json")
    assert main(["reference", "compare", snapshot, alerts, "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["table_check"] is None
    assert main(["reference", "verify", snapshot, str(folder), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["verified"] == 4
    assert main(["reference", "compare", snapshot, alerts, "--tables", str(folder), "--json"]) == 0
    checked = json.loads(capsys.readouterr().out)
    assert checked["table_check"]["verified"] == 4 and checked["policies"] == result["policies"]
    assert result["predictions"] == digest(Path(alerts).read_bytes())
    first = result["policies"]["agreement"]
    second = result["policies"]["latest"]
    assert (first["scored"], first["accuracy"]) == (1, 1)
    assert (second["scored"], second["accuracy"]) == (2, 0.5)
    assert result["changed"] == ["alert-b"] and second["fp"] == 1
    assert main(["reference", "inspect", snapshot, "star-3"]) == 0
    assert "conflict" in capsys.readouterr().out
    assert main(["reference", "split", snapshot, "--json"]) == 0
    split = capsys.readouterr().out
    saved = folder / "split.json"
    saved.write_text(split)
    assert main(["reference", "split", snapshot, "--audit", str(saved)]) == 0
    assert "blind 1" in capsys.readouterr().out
    corrupted = json.loads(split)
    corrupted["assignments"]["series-3"] = "train"
    saved.write_text(encode(corrupted))
    assert main(["reference", "split", snapshot, "--audit", str(saved)]) == 2
    assert "Unsafe assignment" in capsys.readouterr().err
    assert main(["reference", "project", snapshot, "series-3", str(folder / "series-3.json")]) == 0
    assert len(json.loads(capsys.readouterr().out)["samples"]) == 481
