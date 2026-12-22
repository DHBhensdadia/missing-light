import json
import platform
import sqlite3
from importlib.metadata import version

import pytest

from missing_light import diagnostics
from missing_light.cli import main


def test_readable_report(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["doctor"]) == 0
    output = capsys.readouterr()
    assert output.err == ""
    assert output.out.count("PASS") == 3
    assert "masked flux" in output.out
    assert "microsecond" in output.out
    assert "rollback" in output.out
    assert "\x1b" not in output.out


def test_json_contract(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["doctor", "--json"]) == 0
    output = capsys.readouterr()
    report = json.loads(output.out)
    assert output.err == ""
    assert report["schema_version"] == 1
    assert report["version"] == version("missing-light")
    assert report["python"] == platform.python_version()
    assert report["passed"] is True
    checks = report["checks"]
    assert [check["version"] for check in checks] == [
        version("numpy"),
        version("astropy"),
        sqlite3.sqlite_version,
    ]
    for check in checks:
        assert check["passed"] is True
        assert check["detail"]
        assert check["remedy"] is None


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--help"], "doctor"),
        (["doctor", "--help"], "--json"),
        (["--version"], version("missing-light")),
    ],
)
def test_discovery_does_not_run_checks(
    args: list[str],
    expected: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("missing_light.cli.run_checks", lambda: pytest.fail("ran diagnostics"))
    with pytest.raises(SystemExit) as exit_info:
        main(args)
    assert exit_info.value.code == 0
    assert expected in capsys.readouterr().out


@pytest.mark.parametrize("args", [[], ["unknown"], ["doctor", "--js"], ["doctor", "data.fits"]])
def test_bad_usage(args: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(args)
    assert exit_info.value.code == 2
    output = capsys.readouterr()
    assert not output.out
    assert "usage:" in output.err


@pytest.mark.parametrize("as_json", [False, True])
def test_failures_are_actionable_and_do_not_disclose_paths(
    as_json: bool, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def missing_dependency() -> None:
        raise ImportError("secret module location")

    def denied(*args: object, **kwargs: object) -> None:
        raise PermissionError("secret directory")

    monkeypatch.setattr(diagnostics, "_time", missing_dependency)
    monkeypatch.setattr(diagnostics, "TemporaryDirectory", denied)
    args = ["doctor", "--json"] if as_json else ["doctor"]
    assert main(args) == 1
    output = capsys.readouterr()
    assert "secret" not in output.out
    assert "uv sync --locked" in output.out
    assert "temporary storage" in output.out
    assert not output.err
    if as_json:
        report = json.loads(output.out)
        assert report["passed"] is False
        assert [check["passed"] for check in report["checks"]] == [True, False, False]
    else:
        assert output.out.count("FAIL") == 2
        assert output.out.count("PASS") == 1
