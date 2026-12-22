"""Exercise real numerical and storage operations as well as failure reporting."""

import math
import sqlite3
import tempfile
from pathlib import Path

import numpy as np
import pytest

from missing_light import diagnostics


def test_runtime_and_scratch_cleanup(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.chdir(tmp_path)

    checks = diagnostics.run_checks()

    assert [check.name for check in checks] == ["NumPy", "Astropy", "SQLite"]
    assert all(check.passed and check.version and check.remedy is None for check in checks)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("median", [math.nan, math.inf, 1.0])
def test_invalid_flux_measurement_fails(monkeypatch: pytest.MonkeyPatch, median: float) -> None:
    monkeypatch.setattr(np, "median", lambda _: median)
    result = diagnostics.run_checks()[0]
    assert not result.passed
    assert result.remedy


def test_lost_time_precision_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    from astropy.time import TimeDelta  # type: ignore[import-untyped]

    monkeypatch.setattr(TimeDelta, "to_value", lambda self, unit: 0.0)
    assert not diagnostics.run_checks()[1].passed


def test_rollback_really_must_discard_the_second_row(monkeypatch: pytest.MonkeyPatch) -> None:
    connect = sqlite3.connect

    class BrokenRollback(sqlite3.Connection):
        def rollback(self) -> None:
            self.commit()

    def faulty_connect(path: Path, *, autocommit: bool) -> sqlite3.Connection:
        return connect(path, autocommit=autocommit, factory=BrokenRollback)

    monkeypatch.setattr(sqlite3, "connect", faulty_connect)
    result = diagnostics.run_checks()[2]
    assert not result.passed
    assert result.version == sqlite3.sqlite_version


def test_keyboard_interrupt_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupt() -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(diagnostics, "_flux", interrupt)
    with pytest.raises(KeyboardInterrupt):
        diagnostics.run_checks()
