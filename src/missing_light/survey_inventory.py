"""Reconcile target nominations, archive listings and local SPOC copies."""

import csv
import io
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

from .evidence import CaseError, Document, digest, integer, read_input
from .fits_source import LIMIT, _spoc, opened

# A processing version in the archive name is distinct from FITS DATA_REL.
PRODUCT = re.compile(r"tess\d{13}-s(\d{4})-(\d{16})-(\d{4})-[a-z]_(lc|fast-lc)\.fits")


def read_fits(path: Path) -> bytes:
    with path.open("rb") as f:
        raw = f.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise CaseError("FITS exceeds 96 MiB.")
    return raw


def _positive_id(raw: str) -> int:
    if not re.fullmatch(r"[0-9]{1,19}", raw.strip()):
        raise CaseError("Expected a numeric TIC identifier.")
    return integer(int(raw), "TIC", 1)


def _coordinate(value: str, key: str) -> float | None:
    if value.strip().lower() in ("", "null", "na", "nan"):
        return None
    x = float(value)
    if (
        not math.isfinite(x)
        or (key == "RA" and not 0 <= x < 360)
        or (key == "Dec" and not -90 <= x <= 90)
        or (key == "Radius" and x <= 0)
    ):
        raise CaseError(f"Invalid {key} in the target table.")
    return x


def _targets(raw: bytes, *, parent: bool = False) -> tuple[dict[int, Document], int]:
    lines = io.StringIO(raw.decode("utf-8-sig"), newline="")
    source = csv.reader((line for line in lines if not line.lstrip().startswith("#")), strict=True)
    header = [v.strip() for v in next(source, [])]
    required = {"TICID"} if parent else {"TICID", "Camera", "CCD"}
    if not required <= set(header) or len(header) != len(set(header)):
        raise CaseError("Check target CSV headers.")
    result: dict[int, Document] = {}
    repeats = 0
    for row in source:
        if not row:
            continue
        if len(row) != len(header):
            raise CaseError("Uneven target CSV row.")
        item = dict(zip(header, row, strict=True))
        tic = _positive_id(item["TICID"])
        values = {k: _coordinate(item.get(k, ""), k) for k in ("RA", "Dec", "Tmag", "Radius")}
        if not parent:
            for k in ("Camera", "CCD"):
                if item[k].strip() not in ("1", "2", "3", "4"):
                    raise CaseError("Unknown camera or CCD.")
                values[k] = int(item[k])
        if tic in result:
            if result[tic] != values:
                raise CaseError(f"Conflicting target rows for TIC {tic}.")
            repeats += 1
        result[tic] = values
    if not result:
        raise CaseError("Empty target table.")
    return result, repeats


def _archive(raw: bytes, sector: int, cadence: int, processing: str) -> Document:
    if not re.fullmatch(r"\d{4}", processing):
        raise CaseError("Use the four-digit archive processing code.")
    groups: dict[str, set[int]] = defaultdict(set)
    names: set[str] = set()
    chosen_files: set[str] = set()
    count = other = 0
    for line in raw.decode("utf-8-sig").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        # Only read filenames. Never interpret an archive list as shell code.
        fields = line.split()
        if len(fields) == 1:
            name = fields[0]
        elif (
            len(fields) == 7
            and fields[:5] == ["curl", "-C", "-", "-L", "-o"]
            and fields[6].endswith("/" + fields[5])
        ):
            name = fields[5]
        else:
            raise CaseError("Expected a MAST download list or one light-curve filename per line.")
        match = PRODUCT.fullmatch(name)
        if not match:
            raise CaseError("Unknown TESS light-curve filename.")
        sec, target, version, kind = match.groups()
        if int(sec) != sector or (20 if kind == "fast-lc" else 120) != cadence:
            other += 1
            continue
        count += 1
        names.add(name)
        if version == processing:
            chosen_files.add(name)
        groups[version].add(integer(int(target), "TIC", 1))
    chosen = groups.get(processing, set())
    versions = Counter(tic for targets in groups.values() for tic in targets)
    return dict(
        processing=processing,
        matching_lines=count,
        unique_files=len(names),
        repeated_lines=count - len(names),
        outside_scope=other,
        files_in_processing=len(chosen_files),
        targets_by_processing={k: len(v) for k, v in groups.items()},
        reprocessed=sorted(k for k, n in versions.items() if n > 1),
        selected_ids=sorted(chosen),
        sha256=digest(raw),
    )


def _strata(parent: dict[int, Document], selected: set[int], listed: set[int]) -> Document:
    groups: dict[str, dict[str, list[int]]] = defaultdict(dict)

    def add(key: str, label: str, tic: int) -> None:
        cell = groups[key].setdefault(label, [0, 0, 0])
        cell[0] += 1
        cell[1] += int(tic in selected)
        cell[2] += int(tic in listed)

    for tic, item in parent.items():
        mag, radius, ra, dec = (item[k] for k in ("Tmag", "Radius", "RA", "Dec"))
        add(
            "Tmag",
            "missing"
            if mag is None
            else "<10"
            if mag < 10
            else "10 to <13"
            if mag < 13
            else ">=13",
            tic,
        )
        add(
            "Radius",
            "missing"
            if radius is None
            else "<1"
            if radius < 1
            else "1 to <2"
            if radius < 2
            else ">=2",
            tic,
        )
        add(
            "sky",
            "missing"
            if ra is None or dec is None
            else f"RA quadrant {int(ra // 90) + 1} " + ("S" if dec < 0 else "N"),
            tic,
        )
    output: Document = {}
    for key, cells in groups.items():
        output[key] = {
            k: dict(parent=n, selected=s, listed=a, selected_fraction=s / n, listed_fraction=a / n)
            for k, (n, s, a) in cells.items()
        }
    return output


def _local(
    paths: list[Path], targets: dict[int, Document], sector: int, cadence: int, release: int
) -> Document:
    seen: set[str] = set()
    accepted: set[int] = set()
    files = []
    versions: dict[int, set[tuple[int, str]]] = defaultdict(set)
    for path in paths:
        raw = read_fits(path)
        with opened(raw) as (hdus, report):
            ident = _spoc(hdus, "LIGHTCURVE")
            if any(h["status"] == "invalid" for h in report["checks"]):
                raise CaseError("Failed checksum in the local inventory.")
        tic = integer(ident["TICID"], "TIC", 1)
        sha = report["sha256"]
        reasons = []
        if sha in seen:
            reasons.append("duplicate")
        seen.add(sha)
        if ident["SECTOR"] != sector or not math.isclose(
            ident["TIMEDEL"] * 86400, cadence, abs_tol=0.01
        ):
            reasons.append("outside_scope")
        else:
            versions[tic].add((ident["DATA_REL"], ident["PROCVER"]))
        if ident["DATA_REL"] != release:
            reasons.append("other_release")
        if tic in targets and (ident["CAMERA"], ident["CCD"]) != (
            targets[tic]["Camera"],
            targets[tic]["CCD"],
        ):
            reasons.append("detector_mismatch")
        if not reasons:
            accepted.add(tic)
        files.append(
            dict(
                name=path.name,
                sha256=sha,
                identity=ident,
                reasons=reasons,
                checks=[h["status"] for h in report["checks"]],
            )
        )
    return dict(
        files=files,
        release=release,
        unique_files=len(seen),
        accepted_ids=sorted(accepted),
        reprocessed=sorted(tic for tic, v in versions.items() if len(v) > 1),
        missing=sorted(targets.keys() - accepted),
        unexpected=sorted(accepted - targets.keys()),
    )


def inventory(
    targets: Path,
    archive: Path,
    *,
    sector: int,
    cadence: int,
    processing: str,
    parent: Path | None = None,
    other_cadence_targets: Path | None = None,
    local: list[Path] | None = None,
    release: int | None = None,
) -> Document:
    integer(sector, "sector", 1, 9999)
    if cadence not in (20, 120):
        raise CaseError("Use 20 or 120 seconds.")
    raw = read_input(targets)
    expected, repeats = _targets(raw)
    available = _archive(read_input(archive), sector, cadence, processing)
    selected = set(expected)
    listed = set(available["selected_ids"])
    detectors: dict[str, Document] = {}
    for tic, row in expected.items():
        cell = detectors.setdefault(f"{row['Camera']}/{row['CCD']}", dict(expected=0, listed=0))
        cell["expected"] += 1
        cell["listed"] += int(tic in listed)
    result: Document = dict(
        sector=sector,
        cadence_s=cadence,
        target_sha256=digest(raw),
        expected=len(selected),
        expected_ids=sorted(selected),
        repeated_targets=repeats,
        detectors=detectors,
        archive=available,
        absent_from_index=sorted(selected - listed),
        unrequested=sorted(listed - selected),
        local=None,
        selection=None,
    )
    if other_cadence_targets and parent is None:
        raise CaseError("Cadence selection comparison requires an eligible parent list.")
    if parent is not None:
        cohort = read_input(parent)
        stars, duplicates = _targets(cohort, parent=True)
        result["selection"] = dict(
            sha256=digest(cohort),
            size=len(stars),
            parent_ids=sorted(stars),
            duplicates=duplicates,
            selected_in_parent=len(selected & stars.keys()),
            outside_parent=sorted(selected - stars.keys()),
            listed_outside_parent=sorted(listed - stars.keys()),
            strata=_strata(stars, selected, listed),
        )
        if other_cadence_targets:
            other_raw = read_input(other_cadence_targets)
            other_rows, other_repeats = _targets(other_raw)
            other = set(other_rows)
            strata = _strata(stars, other, set())
            for groups in strata.values():
                for cell in groups.values():
                    del cell["listed"], cell["listed_fraction"]
            result["other_cadence"] = dict(
                cadence_s=20 if cadence == 120 else 120,
                sha256=digest(other_raw),
                duplicates=other_repeats,
                selected_in_parent=len(other & stars.keys()),
                both=len(selected & other & stars.keys()),
                outside_parent=sorted(other - stars.keys()),
                strata=strata,
            )
    if local is not None:
        if release is None:
            raise CaseError("Specify the expected FITS data release.")
        result["local"] = _local(local, expected, sector, cadence, integer(release, "release", 1))
    elif release is not None:
        raise CaseError("A data release requires local files.")
    return result
