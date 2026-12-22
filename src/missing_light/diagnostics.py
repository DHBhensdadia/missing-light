"""Exercise the installed runtime using only synthetic inputs and temporary storage."""

from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory


@dataclass(frozen=True)
class Check:
    name: str
    version: str | None
    passed: bool
    detail: str
    remedy: str | None = None


def _flux() -> tuple[str, bool]:
    import numpy as np

    # The flagged outlier would bias the middle sample. A second exclusion overlaps
    # a missing value, so counting reasons separately gives the wrong sample count.
    flux = np.array([998.0, 1001.0, np.nan, 997.0, 997.5, 1500.0, 998.0, np.nan, 999.0, 1002.0])
    flags = np.array([0, 0, 1, 0, 0, 1, 0, 0, 0, 0])
    valid = np.isfinite(flux) & (flags == 0)
    reference = valid.copy()
    reference[3:7] = False
    baseline = np.median(flux[reference])
    core = np.median(flux[3:7][valid[3:7]])
    loss = float(1e6 * (1 - core / baseline))
    ok = int(valid.sum()) == 7 and isclose(loss, 2500.0, rel_tol=0, abs_tol=1e-6)
    return np.__version__, ok


def _time() -> tuple[str, bool]:
    import astropy  # type: ignore[import-untyped]
    from astropy.time import Time  # type: ignore[import-untyped]

    # Adding this offset directly to a full Julian date in float64 would lose it.
    times = Time(2457000.0, [0.0, 1 / 86_400_000_000], format="jd", scale="tdb")
    elapsed_us = float((times[1] - times[0]).to_value("us"))
    return astropy.__version__, isclose(elapsed_us, 1.0, rel_tol=0, abs_tol=0.001)


def _storage() -> tuple[str, bool]:
    import sqlite3

    with TemporaryDirectory(prefix="missing-light-") as directory:
        path = Path(directory) / "check.sqlite"
        with closing(sqlite3.connect(path, autocommit=False)) as db:
            db.execute("CREATE TABLE sample (value INTEGER)")
            db.execute("INSERT INTO sample VALUES (1)")
            db.commit()
            db.execute("INSERT INTO sample VALUES (2)")
            db.rollback()
        with closing(sqlite3.connect(path, autocommit=True)) as reopened:
            rows = reopened.execute("SELECT value FROM sample").fetchall()
    return sqlite3.sqlite_version, rows == [(1,)]


def _check(name: str, probe: Callable[[], tuple[str, bool]], detail: str, remedy: str) -> Check:
    # A broken native library must not suppress the remaining checks. Third-party
    # exception messages can contain paths or environment values.
    try:
        version, passed = probe()
    except ImportError:
        return Check(name, None, False, "Could not import the runtime.", remedy)
    except Exception:
        return Check(name, None, False, f"Could not complete {detail}.", remedy)
    if not passed:
        return Check(name, version, False, f"Unexpected result for {detail}.", remedy)
    return Check(name, version, True, detail)


def run_checks() -> tuple[Check, ...]:
    """Load each library inside its own probe so a broken install is diagnosable."""
    repair = "Restore the locked environment with 'uv sync --locked' and retry."
    return (
        _check("NumPy", _flux, "masked flux calculation", repair),
        _check("Astropy", _time, "one-microsecond TDB interval", repair),
        _check(
            "SQLite",
            _storage,
            "commit, rollback and reopen",
            "Check temporary storage permissions, free space and Python's sqlite3 support.",
        ),
    )
