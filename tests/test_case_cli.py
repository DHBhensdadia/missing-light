import json
from pathlib import Path

import pytest

from missing_light import investigation
from missing_light.cli import main
from missing_light.evidence import Document, Observation
from missing_light.measurement import Window, compute, environment

TABLE = str(Path(__file__).parents[1] / "examples/window.json")


def test_case_workflow_and_forced_drift(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    prefix = ["case", str(tmp_path / "local case.sqlite")]

    def write(*args: str, expected: int = 0) -> Document:
        assert main([*prefix, *args, "--by", "observer", "--json"]) == expected
        output = capsys.readouterr()
        assert not output.err
        entry: Document = json.loads(output.out)
        return entry

    write("init", "--question", "Where is the loss?")
    write("revise", "--input", TABLE, "--reason", "original")
    write(
        "plan",
        "--revision",
        "2",
        "--center",
        "1",
        "--duration-hours",
        "1.2",
        "--seed",
        "17",
        "--minimum",
        "3",
    )
    write("note", "--revision", "2", "--run", "3", "--cadence", "105", "--text", "inspect")
    write("revise", "--base", "2", "--exclude", "105=noisy", "--reason", "recheck")
    result = write("execute", "3")
    write("review", "3", "--field", "host", "--value", "uncertain", "--reason", "nearby star")
    assert main([*prefix, "history"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 7 and "from #2" in lines[4]
    assert "run #3  revision #2  3/3/3  2500.000000 ppm" in lines[5]
    assert main([*prefix, "show", "2", "--cadence", "105"]) == 0
    assert json.loads(capsys.readouterr().out)["notes"] == [4]
    assert main([*prefix, "compare", "2", "5", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["mask"]["105"]["after"] == "noisy"

    monkeypatch.setattr(investigation, "environment", lambda: {**environment(), "machine": "other"})
    replay = write("replay", "3")["data"]
    assert (
        replay["comparison"]["passed"]
        and replay["environment_changes"]["machine"]["after"] == "other"
    )

    def drift(obs: Observation, mask: Document, window: Window) -> Document:
        out = compute(obs, mask, window)
        out["loss_ppm"] += 0.125
        return out

    monkeypatch.setattr(investigation, "compute", drift)
    replay = write("replay", "3", expected=1)["data"]
    fields = replay["comparison"]["fields"]
    assert not fields["loss_ppm"]["passed"] and fields["loss_ppm"]["difference"] == 0.125
    assert fields["loss_ppm"]["allowed"] == pytest.approx(1.0025e-6)
    assert fields["resampling_sd_ppm"]["passed"]
    assert write("execute", "3") == result
    assert main([*prefix, "history", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[-1]["data"] == replay
    assert main([*prefix, "compare", "2", "5"]) == 0
    summary = capsys.readouterr().out
    assert "105  unmasked -> noisy" in summary and "host = uncertain" in summary
    assert main([*prefix, "check"]) == 0
    assert "9 entries" in capsys.readouterr().out


def test_case_usage_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    prefix = ["case", str(tmp_path / "case.sqlite")]
    assert main([*prefix, "init", "--question", "A?", "--by", "A"]) == 0
    capsys.readouterr()
    for args in [
        [
            "revise",
            "--input",
            TABLE,
            "--reason",
            "A",
            "--by",
            "B",
            "--exclude",
            "3=a",
            "--exclude",
            "3=b",
        ],
        ["show", "99"],
        ["execute", "1", "--by", "A"],
        ["revise", "--by", "B", "--reason", "no data"],
    ]:
        assert main([*prefix, *args]) == 2
        output = capsys.readouterr()
        assert (
            not output.out
            and output.err.startswith("Case error:")
            and "Traceback" not in output.err
        )
