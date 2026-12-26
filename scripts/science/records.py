"""Keep the projection, hidden ledger and predictions separately verifiable."""

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np

type Record = dict[str, Any]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path: Path, obj: object) -> str:
    raw = json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    with path.open("xb") as f:
        f.write(raw)
    return digest(path)


def read(path: Path, expected: str | None = None) -> Record:
    raw = path.read_bytes()
    if expected is not None and hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Record differs from its commitment")
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise ValueError("Expected a record")
    return obj


def publish(folder: Path, groups: list[Record], seed: int) -> None:
    """Only the matrix of times, flux, uncertainties and integration lengths travels."""
    projected = folder / "projected"
    projected.mkdir(parents=True)
    rng = np.random.default_rng(seed)
    ledger: Record = {}
    curves: Record = {}
    for group in groups:
        row = dict(group)
        observations = row.pop("observations")
        row["curves"] = []
        for curve in observations:
            key = rng.bytes(16).hex()
            path = projected / (key + ".npy")
            np.save(path, curve, allow_pickle=False)
            curves[key] = digest(path)
            row["curves"].append(key)
        name = row.pop("group")
        if name in ledger:
            raise ValueError("Repeated system")
        ledger[name] = row
    ledger_hash = write(folder / "answers.json", ledger)
    write(projected / "manifest.json", dict(curves=curves, commitment=ledger_hash))


def verify(projected: Path, manifest: Record) -> list[str]:
    keys = sorted(manifest["curves"])
    if not keys or len(keys) > 500:
        raise ValueError("Expected one to 500 curves")
    for key in keys:
        if len(key) != 32 or set(key) - set("0123456789abcdef"):
            raise ValueError("Invalid curve ID")
        if digest(projected / (key + ".npy")) != manifest["curves"][key]:
            raise ValueError("Curve differs from its commitment")
    return keys
