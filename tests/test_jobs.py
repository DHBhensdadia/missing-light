"""Exercise real task boundaries, independent processes and data-only returns."""

import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from missing_light import job_plan
from missing_light.cli import main
from missing_light.evidence import CaseError, Document, digest, encode
from missing_light.job_plan import Request, compute, estimate, fingerprint, load, prepare
from missing_light.job_store import accept, export_results, read_result, save, store, transaction
from missing_light.jobs import Budget, inspect_job, run
from missing_light.seasons import compare_seasons

EXAMPLE = Path(__file__).parents[1] / "examples" / "window.json"


@pytest.fixture
def spec(tmp_path: Path) -> Path:
    targets = []
    for target in ("A", "B", "C"):
        tables = []
        for i in range(2):
            item = json.loads(EXAMPLE.read_bytes())
            item.update(target=target, observation=f"visit {i}", reference_jd=str(2457000 + i * 10))
            if target == "C":
                for row in item["samples"]:
                    row["quality"] = 1
            path = tmp_path / f"{target}{i}.json"
            path.write_text(encode(item), encoding="utf-8")
            tables.append(path.name)
        targets.append(
            dict(
                tables=tables,
                exclude=[],
                grid=dict(
                    reference="2457000",
                    epochs=["1"],
                    periods=["1", "1.005"],
                    duration_hours="1.2",
                    minimum=2,
                ),
            )
        )
    path = tmp_path / "plan.json"
    path.write_bytes(encode(dict(targets=targets)).encode())
    return path


@pytest.fixture
def plan(spec: Path) -> Request:
    return prepare(spec, spec.parent / "snapshot")


def test_sample_and_actuals(plan: Request, tmp_path: Path) -> None:
    forecast = estimate(plan)
    assert forecast["request_bytes"] == sum(p.stat().st_size for p in plan.directory.iterdir())
    assert forecast["pixel_targets"] == 0 and forecast["trials"] == 6
    assert forecast["cadences"] == 66 and forecast["usable"] == 36
    assert forecast["evaluations"] == 72
    assert forecast["projected_s"] > 0 and forecast["projected_bytes"] > 0
    with store(tmp_path / "local.db") as db:
        report = run(db, plan, Budget(evaluations=72))
        assert report["charged_evaluations"] == forecast["evaluations"]
        assert report["verified"] == 3 and report["failed"] == 0
        assert report["items"][2]["outcome"] == "unsupported"
        for row in report["items"]:
            assert row["elapsed_s"] > 0 and row["result_bytes"] > 0
        result = inspect_job(db, plan, "A")["detail"]["record"]["result"]
        assert result == compare_seasons(
            [tmp_path / "A0.json", tmp_path / "A1.json"], **plan.tasks[0].spec["grid"]
        )


@pytest.mark.parametrize(
    ("limit", "reason"),
    [
        (Budget(targets=1), "target limit"),
        (Budget(evaluations=35), "evaluation limit"),
        (Budget(reserve_mib=10**15), "disk reserve"),
        (Budget(seconds=1e-15), "time limit"),
    ],
)
def test_pauses(plan: Request, tmp_path: Path, limit: Budget, reason: str) -> None:
    with store(tmp_path / "local.db") as db:
        paused = run(db, plan, limit)
        assert paused["stopped"] == reason
        assert paused["verified"] == int(reason == "target limit")
        assert run(db, plan, Budget())["verified"] == 3
        assert run(db, plan, limit)["attempted"] == 0


@pytest.mark.parametrize("change", ["mask", "release", "flux", "grid", "settings"])
def test_invalidation(plan: Request, spec: Path, tmp_path: Path, change: str) -> None:
    settings = json.loads(spec.read_bytes())
    first = settings["targets"][0]
    if change == "mask":
        first["exclude"] = [["visit 0", 101]]
    elif change == "grid":
        first["grid"]["epochs"].append("1.02")
    elif change == "settings":
        first["grid"]["minimum"] = 8
    else:
        path = tmp_path / "A0.json"
        table = json.loads(path.read_bytes())
        if change == "release":
            table["release"] = "2"
        else:
            table["samples"][0]["flux"] += 1
        path.write_bytes(encode(table).encode())
    spec.write_bytes(encode(settings).encode())
    fresh = prepare(spec, tmp_path / "changed")
    assert fresh.id != plan.id and fresh.tasks[1:] == plan.tasks[1:]
    if change == "grid":
        assert estimate(fresh)["evaluations"] == 108
    with store(tmp_path / "local.db") as db:
        run(db, plan, Budget())
        assert inspect_job(db, fresh)["verified"] == 2
        assert run(db, fresh, Budget())["added"] == 1
        assert run(db, plan, Budget())["attempted"] == 0
        if change == "mask":
            assert (
                inspect_job(db, fresh, "A")["detail"]["record"]["result"]["inputs"]["visit 0"][
                    "used"
                ]
                == 8
            )


def test_build_change_and_manifest(
    plan: Request, spec: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = plan.directory / "request.json"
    raw = manifest.read_bytes()
    manifest.write_bytes(raw.replace(b'"minimum":2', b'"minimum":3'))
    with pytest.raises(CaseError, match="checksum"):
        load(plan.directory)
    manifest.write_bytes(raw)
    monkeypatch.setattr(job_plan, "FORMAT", "season-search/2")
    with pytest.raises(CaseError, match="implementation"):
        load(plan.directory)
    assert all(
        a.key != b.key
        for a, b in zip(plan.tasks, prepare(spec, tmp_path / "fresh").tasks, strict=True)
    )


def test_damaged_inputs_and_retry(plan: Request, tmp_path: Path) -> None:
    table = plan.directory / (plan.tasks[0].spec["tables"][0] + ".json")
    raw = table.read_bytes()
    table.unlink()
    with store(tmp_path / "worker.db") as db:
        report = run(db, plan, Budget())
        assert report["verified"] == 2 and report["failed"] == 1
        with pytest.raises(CaseError):
            export_results(db, plan, tmp_path / "unfinished")
        assert not (tmp_path / "unfinished" / "receipt.json").exists()
        table.write_bytes(raw)
        assert inspect_job(db, plan)["failed"] == 1
        assert run(db, plan, Budget())["added"] == 1
        table.write_bytes(raw + b" ")
        assert inspect_job(db, plan)["verified"] == 2
        table.write_bytes(raw)
        db.execute("UPDATE results SET data=x'00' WHERE key=?", (plan.tasks[1].key,))
        assert inspect_job(db, plan)["failed"] == 1
        with pytest.raises(CaseError, match="Damaged checkpoint"):
            run(db, plan, Budget())


def test_kill_between_insert_and_commit(plan: Request, tmp_path: Path) -> None:
    path = tmp_path / "worker.db"
    code = """
import os
from pathlib import Path
from missing_light import jobs
from missing_light.job_plan import load
from missing_light.job_store import store
save=jobs.save
def crash(db, request, task, packet):
    added=save(db, request, task, packet)
    if task.target=='B' and db.in_transaction and added:
        os._exit(79)
    return added
jobs.save=crash
with store(Path('worker.db')) as db:
    jobs.run(db,load(Path('snapshot')),jobs.Budget())
"""
    process = subprocess.run([sys.executable, "-I", "-c", code], cwd=tmp_path, timeout=45)
    assert process.returncode == 79
    with store(path) as db:
        assert inspect_job(db, plan)["verified"] == 1
        assert run(db, plan, Budget())["added"] == 2
        assert run(db, plan, Budget())["added"] == 0
        assert db.execute("SELECT count(*) FROM results").fetchone() == (3,)
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        for task in plan.tasks:
            result = read_result(db, plan, task)
            assert result and result["result"] == compute(plan, task)["result"]


def test_independent_writers(plan: Request, tmp_path: Path) -> None:
    path = tmp_path / "worker.db"
    task = plan.tasks[0]
    with store(path) as a, store(path) as b:
        first = compute(plan, task)
        second = compute(plan, task)
        b.execute("PRAGMA busy_timeout=0")
        with transaction(a):
            assert save(a, plan, task, first)
            with pytest.raises(sqlite3.OperationalError, match="locked"), transaction(b):
                pytest.fail("concurrent writer entered")
        with transaction(b):
            assert not save(b, plan, task, second)
        assert read_result(b, plan, task) == first


@pytest.fixture
def bundle(plan: Request, tmp_path: Path) -> Path:
    remote = load(shutil.copytree(plan.directory, tmp_path / "remote"))
    out = tmp_path / "return"
    with store(tmp_path / "remote.db") as db:
        assert run(db, remote, Budget())["verified"] == 3
        export_results(db, remote, out)
    return out


def test_round_trip(plan: Request, bundle: Path, tmp_path: Path, spec: Path) -> None:
    with store(tmp_path / "receiver.db") as db:
        assert accept(db, plan, bundle) == 3
        assert accept(db, plan, bundle) == 0
        export_results(db, plan, tmp_path / "again")
        for path in bundle.iterdir():
            assert path.read_bytes() == (tmp_path / "again" / path.name).read_bytes()
        obj = json.loads(spec.read_bytes())
        obj["targets"].reverse()
        spec.write_bytes(encode(obj).encode())
        other = prepare(spec, tmp_path / "reordered")
        with pytest.raises(CaseError, match="Wrong request"):
            accept(db, other, bundle)
        assert inspect_job(db, other)["verified"] == 3


@pytest.mark.parametrize(
    "change", ["conflict", "missing", "truncated", "wrong_target", "wrong_grid", "score"]
)
def test_atomic_return(plan: Request, bundle: Path, tmp_path: Path, change: str) -> None:
    task = plan.tasks[1]
    path = bundle / f"{task.key}.json"
    packet = json.loads(path.read_bytes())
    if change == "missing":
        path.unlink()
    elif change == "truncated":
        path.write_bytes(path.read_bytes()[:40])
    else:
        result = packet["result"]
        if change == "conflict":
            result["trials"][0]["seasons"]["visit 0"]["loss_ppm"] += 1
        elif change == "wrong_target":
            result["identity"]["target"] = "C"
        elif change == "score":
            result["trials"][0]["score"] = 1e10
        else:
            result["trials"].reverse()
        path.write_bytes(encode(packet).encode())
        receipt = json.loads((bundle / "receipt.json").read_bytes())
        receipt["body"]["files"][task.key] = digest(path.read_bytes())
        receipt["id"] = fingerprint(receipt["body"])
        (bundle / "receipt.json").write_bytes(encode(receipt).encode())
    with store(tmp_path / "receiver.db") as db:
        if change == "conflict":
            with transaction(db):
                save(db, plan, task, compute(plan, task))
        with pytest.raises(CaseError):
            accept(db, plan, bundle)
        assert read_result(db, plan, plan.tasks[0]) is None
        assert inspect_job(db, plan)["verified"] == int(change == "conflict")


@pytest.mark.parametrize("problem", ["duplicate", "unknown", "bad_period", "missing", "wrong_type"])
def test_reject_invalid_spec(spec: Path, tmp_path: Path, problem: str) -> None:
    data = json.loads(spec.read_bytes())
    first = data["targets"][0]
    if problem == "duplicate":
        data["targets"].append(first)
    elif problem == "unknown":
        first["exclude"] = [["visit 0", 1]]
    elif problem == "bad_period":
        first["grid"]["periods"] = ["0"]
    elif problem == "missing":
        first.pop("grid")
    else:
        first["exclude"] = [False]
    spec.write_bytes(encode(data).encode())
    with pytest.raises(CaseError):
        prepare(spec, tmp_path / "invalid")
    assert not (tmp_path / "invalid" / "request.json").exists()


def test_cli(spec: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def call(command: str, *args: str, expected: int = 0) -> Document:
        assert main(["jobs", command, *args, "--json"]) == expected
        out = capsys.readouterr()
        if expected == 2:
            assert out.err and not out.out
            return {}
        data: Document = json.loads(out.out)
        return data

    directory = str(tmp_path / "new")
    out = str(tmp_path / "transfer")
    local = [directory, "--store", str(tmp_path / "local.db")]
    call("prepare", str(spec), "--out", directory)
    call("prepare", str(spec), "--out", directory, expected=2)
    call("estimate", directory)
    call("run", *local, "--seconds", "nan", expected=2)
    call("run", *local, "--targets", "1", expected=1)
    assert main(["jobs", "status", *local]) == 0
    assert "1/3 verified" in capsys.readouterr().out
    call("run", *local)
    call("export", *local, "--out", out)
    received = call("accept", directory, "--store", str(tmp_path / "home.db"), "--bundle", out)
    assert received["added"] == 3
    assert (
        call("status", *local, "--target", "C")["detail"]["record"]["result"]["status"]
        == "unsupported"
    )
    call("status", *local, "--target", "unknown", expected=2)


def test_terminal_help_and_unscored_trials(
    plan: Request, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["jobs", "--help"])
    assert exit_info.value.code == 0
    assert "run or resume" in capsys.readouterr().out
    worker = [str(plan.directory), "--store", str(tmp_path / "local.db")]
    assert main(["jobs", "run", *worker]) == 0
    capsys.readouterr()
    assert main(["jobs", "status", *worker, "--target", "C"]) == 0
    out = capsys.readouterr().out
    assert "unsupported" in out and "score unavailable" in out
    assert "\x1b" not in out and max(map(len, out.splitlines())) < 80


def test_resume_recovered_worker(plan: Request, tmp_path: Path) -> None:
    from missing_light import snapshots

    path = tmp_path / "local.db"
    with store(path) as db:
        assert run(db, plan, Budget(targets=1))["added"] == 1
        preserved = read_result(db, plan, plan.tasks[0])
        backup = tmp_path / "saved.db"
        receipt = snapshots.create(path, backup)
    recovered = tmp_path / "recovered.db"
    assert snapshots.restore(backup, recovered, receipt["sha256"]) == receipt
    with store(recovered) as db:
        assert run(db, plan, Budget())["added"] == 2
        assert read_result(db, plan, plan.tasks[0]) == preserved
        assert run(db, plan, Budget())["added"] == 0
    with store(path) as db:
        assert inspect_job(db, plan)["verified"] == 1
        db.execute("UPDATE results SET data=x'01'")
    with pytest.raises(CaseError, match="Damaged"):
        snapshots.create(path, tmp_path / "bad.db")
    assert not (tmp_path / "bad.db").exists()


def test_incomplete_cli_export_leaves_no_bundle(plan: Request, tmp_path: Path) -> None:
    path = tmp_path / "local.db"
    with store(path) as db:
        assert run(db, plan, Budget(targets=1))["added"] == 1
    output = tmp_path / "reply"
    args = ["jobs", "export", str(plan.directory), "--store", str(path), "--out", str(output)]
    assert main(args) == 2
    assert not output.exists()
    with store(path) as db:
        assert run(db, plan, Budget())["added"] == 2
    assert main(args) == 0
    assert (output / "receipt.json").is_file()
