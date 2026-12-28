"""Separate local studies. Only the coordinator opens this workspace.

Downloads use explicit file lists. The workspace index never contains answer
keys, reviewer names or candidate identifiers.
"""

import io
import re
from pathlib import Path
from secrets import token_hex
from zipfile import ZIP_DEFLATED, ZipFile

from .desk_archive import binary, now, pack
from .evidence import CaseError, Document, decode, encode, fields
from .storage import check_directory, staged_directory, write_private

LIMIT = 34 * 1024**2


def put(path: Path, data: Document) -> None:
    write_private(path, encode(data).encode())


def read(path: Path) -> Document:
    value = decode(path.read_bytes())
    if not isinstance(value, dict):
        raise CaseError("Select a study document.")
    return value


def upload(root: Path, name: str, data: object) -> Path:
    path = root / name
    write_private(path, binary(data, LIMIT))
    return path


def table_name(name: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.+-]{0,99}", name)) and not name.endswith(
        (" ", ".")
    )


def attachments(root: Path, files: list[Document], names: set[str]) -> None:
    if not isinstance(files, list) or not 1 <= len(files) <= 120 or len(files) != len(names):
        raise CaseError("Select the complete set of referenced files only.")
    pending = names.copy()
    total = 0
    for row in files:
        fields(row, {"name", "file"})
        name = row["name"]
        if name not in pending or not table_name(name):
            raise CaseError("Match each attachment once by its plain filename.")
        pending.remove(name)
        raw = binary(row["file"], LIMIT)
        total += len(raw)
        if total > LIMIT:
            raise CaseError("Use the terminal for larger studies.")
        write_private(root / name, raw)


def download(name: str, raw: bytes) -> Document:
    return dict(name=name, file=pack(raw))


def bundle(name: str, root: Path, names: list[str]) -> Document:
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for entry in names:
            archive.writestr(entry, (root / entry).read_bytes())
    return download(name, buffer.getvalue())


def study(root: Path, key: str) -> tuple[Path, Document]:
    if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{32}", key):
        raise CaseError("Choose an existing study.")
    folder = root / ("review-" + key)
    check_directory(folder)
    meta = read(folder / "study.json")
    if meta["id"] != key:
        raise CaseError("Study identifier mismatch.")
    return folder, meta


def execute(folder: Path, meta: Document, data: Document) -> Document:
    page = meta["page"]
    if page in ("forecast", "campaign", "instruments", "timing", "orbital"):
        from . import desk_observing

        return desk_observing.run(folder, meta, data)
    if page in ("model", "replay"):
        from . import desk_learning

        return desk_learning.run(folder, meta, data)
    elif page in ("queue", "monitor"):
        from . import desk_campaign

        return desk_campaign.run(folder, meta, data)
    elif page in ("export", "practice"):
        from . import desk_handoff

        return desk_handoff.run(folder, meta, data)
    else:
        raise CaseError("Choose a review task.")


def dispatch(root: Path, data: Document) -> Document:
    check_directory(root)
    action = data["op"]
    if action == "index":
        studies = [study(root, p.name[7:])[1] for p in root.glob("review-" + "[0-9a-f]" * 32)]
        return dict(studies=sorted(studies, key=lambda item: item["stamp"], reverse=True))
    if action in ("recipient", "survey-table", "refit"):
        from .desk_handoff import receive

        return receive(data)
    if action == "start":
        key = token_hex(16)
        meta = dict(page=data["page"], example=data.get("example") is True, id=key, stamp=now())
        with staged_directory(root / ("review-" + key)) as folder:
            folder.mkdir(mode=0o700)
            result = execute(folder, meta, data)
            put(folder / "study.json", meta)
    else:
        folder, meta = study(root, data["id"])
        result = execute(folder, meta, data)
    return dict(meta=meta, result=result)
