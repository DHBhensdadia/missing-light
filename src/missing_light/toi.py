"""Import a bounded NASA Exoplanet Archive TOI extract without inferring a time scale."""

import csv
import io
import re
from datetime import datetime

from .evidence import MAX_BYTES, CaseError, Document, digest, encode
from .reference import PLANETS, Collection, day

COLUMNS = ["toi", "tid", "tfopwg_disp", "pl_orbper", "pl_tranmid", "pl_trandurh", "rowupdate"]


def import_toi(raw: bytes, captured: str, first_blind_sector: int) -> Document:
    day(captured)
    if len(raw) > MAX_BYTES:
        raise CaseError("TOI extract exceeds 8 MiB.")
    fingerprint = digest(raw)
    signals = []
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        if next(reader, None) != COLUMNS:
            raise CaseError("Expected TOI columns in order: " + ", ".join(COLUMNS))
        for line, row in enumerate(reader, 2):
            if len(row) != len(COLUMNS):
                raise CaseError(f"Wrong field count in TOI row {line}.")
            toi, tic, code, period, epoch, hours, updated = row
            if not re.fullmatch(r"[1-9][0-9]*\.[0-9]+", toi) or not re.fullmatch(
                "[1-9][0-9]*", tic
            ):
                raise CaseError(f"Invalid TOI or TIC in row {line}.")
            try:
                if datetime.fromisoformat(updated).date().isoformat() > captured:
                    raise CaseError("TOI update postdates extraction.")
            except ValueError as error:
                raise CaseError(f"Invalid or future update date in row {line}.") from error
            source = f"NASA Exoplanet Archive TOI {toi} updated {updated} CSV SHA256 {fingerprint}"
            target = "TIC:" + tic
            signals.append(
                {
                    "id": "TOI:" + toi,
                    "target": target,
                    "period_days": period,
                    "epoch_bjd": epoch,
                    "duration_hours": hours,
                    "source": source,
                    "available": captured,
                    "claims": [
                        {
                            "source": source,
                            "available": captured,
                            "disposition": code or "UNKNOWN",
                            "host": target if code in PLANETS else None,
                        }
                    ],
                }
            )
    except (UnicodeError, csv.Error) as error:
        raise CaseError("Invalid UTF-8 TOI CSV.") from error
    snapshot = {
        "schema": 1,
        "clock": "BJD_unspecified",
        "captured": captured,
        "as_of": captured,
        "first_blind_sector": first_blind_sector,
        "observations": [],
        "signals": signals,
    }
    Collection.parse(encode(snapshot).encode())
    return snapshot
