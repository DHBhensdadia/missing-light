"""Independent occultation and noise simulator for the direct-event experiment."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def blocked(z, k, u):
    """Sum exact overlapping areas of nested luminous disks, with linear darkening."""
    radii = np.linspace(0, 1, 49)[1:]
    levels = 1 - u * (1 - np.sqrt(1 - (radii - 1 / 96) ** 2))
    weights = -np.diff(np.r_[levels, 0.0])
    d = np.maximum(z[..., None], 1e-10)
    a = np.arccos(np.clip((d * d + radii**2 - k * k) / (2 * d * radii), -1, 1))
    b = np.arccos(np.clip((d * d + k * k - radii**2) / (2 * d * k), -1, 1))
    area = radii**2 * (a - 0.5 * np.sin(2 * a)) + k * k * (b - 0.5 * np.sin(2 * b))
    return np.sum(area * weights, axis=-1) / (np.pi * np.sum(weights * radii**2))


def generate(folder, name, kind, rng):
    shifted = kind == "shifted"
    demo = kind == "example"
    step = (5 if demo else rng.choice([15, 20, 30] if shifted else [2, 5, 10, 15])) / 60
    t = np.arange(0, 56 if demo else 36, step)
    t = t[rng.random(len(t)) > 0.09]
    t += rng.uniform(-0.035, 0.035, len(t)) * step
    h = rng.uniform(11, 24)
    if shifted:
        t = t[abs(t - h - rng.uniform(-1, 1)) > rng.uniform(0.3, 1.5)]
    elif demo:
        t = t[(t < 24) | (t > 30)]
    exp = step * rng.uniform(0.76, 0.92, len(t))
    std = 0.00045 if demo else rng.uniform(0.00025, 0.0011)
    flux = 1 + std * rng.normal(size=len(t)) + 0.00042 * np.cos(t / 4.7)
    if shifted:
        flux += std * np.convolve(rng.normal(size=len(t)), np.ones(6) / 2.5, mode="same")
    if kind == "step":
        flux[t > h] -= 0.008
    if kind == "spike":
        flux[np.argmin(abs(t - h))] -= 0.017
    origin = 2459344.0
    truth = []
    centers = [13.4, 43.6] if demo else ([h] if kind in ("ordinary", "shifted") else [])
    for i, mid in enumerate(centers):
        k = [0.08, 0.064][i] if demo else rng.uniform(0.031, 0.117)
        impact = 0.32 if demo else rng.uniform(0.87, 1.01) if shifted else rng.uniform(0.05, 0.81)
        duration = [3.6, 2.55][i] if demo else rng.uniform(1.5, 5.6)
        limb = rng.uniform(0.2, 0.69)
        dilution = rng.uniform(0.4, 0.8) if shifted else 1.0
        # Sinusoidal sky motion on a circular orbit. Simulate only this passage.
        mask = abs(t - mid) < (duration + exp) / 2
        dt = t[mask, None] + exp[mask, None] * np.linspace(-5, 5, 11) / 11 - mid
        angular = 2 * np.pi / 132
        q = np.sin(angular * dt) / np.sin(0.5 * duration * angular)
        z = np.sqrt(impact**2 + ((1 + k) ** 2 - impact**2) * q * q)
        flux[mask] -= dilution * blocked(z, k, limb).mean(1)
        depth = float(blocked(np.array(impact), k, limb) * dilution)
        truth.append(dict(center=origin + mid / 24, hours=duration, depth_ppm=depth * 1e6))
    samples = dict(
        id=name,
        target="Simulation " + name,
        source="Independent disk simulation",
        time=(origin + t / 24).tolist(),
        flux=flux.tolist(),
        seconds=(exp * 3600).tolist(),
    )
    blob = json.dumps(samples, separators=(",", ":")).encode()
    (folder / (name + ".json")).write_bytes(blob)
    answers = dict(id=name, sample=hashlib.sha256(blob).hexdigest(), kind=kind, events=truth)
    (folder / (name + ".truth.json")).write_text(json.dumps(answers), encoding="utf-8")


def create(folder: Path, suite: bool = False) -> None:
    folder.mkdir()
    generate(folder, "visits", "example", np.random.default_rng(7209))
    generate(folder, "quiet", "quiet", np.random.default_rng(1093))
    if suite:
        rng = np.random.default_rng(90217)
        for kind, count in [
            ("ordinary", 128),
            ("shifted", 48),
            ("quiet", 16),
            ("step", 12),
            ("spike", 12),
        ]:
            for i in range(count):
                generate(folder, f"{kind}-{i:03}", kind, rng)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--suite", action="store_true")
    args = parser.parse_args()
    create(args.directory, args.suite)
