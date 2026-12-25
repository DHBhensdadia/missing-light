"""Audit predicted visits and matched comparison windows on original cadences."""

import math

import numpy as np

from .activity import mad
from .evidence import CaseError, Document
from .signal_detector import Trace
from .targets import _distance

_TESS = {
    1: "attitude tweak",
    2: "safe mode",
    4: "coarse pointing",
    8: "Earth pointing",
    16: "argabrightening",
    32: "momentum desaturation",
    64: "aperture cosmic ray",
    128: "manual exclusion",
    256: "corrected discontinuity",
    512: "impulsive outlier",
    1024: "collateral cosmic ray",
    2048: "manual stray light",
    4096: "automatic stray light",
    8192: "planet search exclusion",
    16384: "calibration exclusion",
    32768: "insufficient targets",
}


def _window(tr: Trace, t: float, width: float) -> Document:
    s = tr.s
    left, right = np.searchsorted(s.t, [t - width / 2, t + width / 2])
    a, b = np.searchsorted(s.t, [t - 1.75 * width, t + 1.75 * width])
    section = slice(left, right)
    times = s.t[a:b] - t
    valid = np.isfinite(s.flux[a:b]) & (s.quality[a:b] == 0)
    inside = valid & (times >= -width / 2) & (times < width / 2)
    before = valid & (times < -0.75 * width)
    after = valid & (times > 0.75 * width)
    out: Document = dict(
        day=t,
        rows=int(right - left),
        usable=int(inside.sum()),
        depth=None,
        score=None,
        error=None,
        cadences=None,
        quality_or=None,
        bits=[],
        peaks={},
        bins=[],
        triggers=[],
        trigger_bins={},
        flagged=0,
        status="gap",
    )
    if left == right:
        return out
    out.update(
        cadences=[int(s.cadence[left]), int(s.cadence[right - 1])],
        quality_or=int(np.bitwise_or.reduce(s.quality[section])),
        flagged=int(np.count_nonzero(s.quality[section])),
        triggers=[k for k, x in tr.flags.items() if x[section].any()],
        trigger_bins={
            key: np.unique(tr.bins[section][arr[section]]).tolist() for key, arr in tr.flags.items()
        },
        bins=np.unique(tr.bins[section]).tolist(),
        status="incomplete",
    )
    for i in range(out["quality_or"].bit_length()):
        bit = 1 << i
        if out["quality_or"] & bit:
            selected = (s.quality[section] & bit) != 0
            out["bits"].append(
                dict(
                    value=bit,
                    count=int(selected.sum()),
                    name=_TESS.get(bit) if s.info["native"] else None,
                    bins=np.unique(tr.bins[section][selected]).tolist(),
                )
            )
    for key, arr in tr.scores.items():
        x = arr[section]
        if np.isfinite(x).any():
            i = int(np.nanargmax(x))
            out["peaks"][key] = dict(score=float(x[i]), cadence=int(s.cadence[left + i]))
    if min(inside.sum(), before.sum(), after.sum()) < 3 or not (
        times[inside].min() <= -0.2 * width and times[inside].max() >= 0.2 * width
    ):
        return out
    # A signed depth relative to a line through two sideband medians.
    side = before | after
    flux = s.flux[a:b]
    u, v = np.median(times[before]), np.median(times[after])
    first, last = np.median(flux[before]), np.median(flux[after])
    residual = flux - (first + (last - first) * (times - u) / (v - u))
    depth = -float(np.median(residual[inside]))
    noise = mad(residual[side])
    out.update(depth=depth, status="measured")
    if noise > 0:
        error = 1.2533 * noise * math.sqrt(1 / inside.sum() + 1 / side.sum())
        out.update(score=depth / error, error=error)
    return out


def _overlap(t: float, width: float, clocks: list[Document]) -> bool:
    for r in clocks:
        p = r["period_days"]
        if abs(math.remainder(t - r["day"], p)) < 1.75 * width + r["hours"] / 48:
            return True
    return False


def _peers(tr: Trace, others: list[Trace], window: Document, radius: float) -> list[Document]:
    bins = window["bins"]
    result: list[Document] = []
    if not bins:
        return result
    for peer in others:
        if tr is peer or tr.s.info["sector"] != peer.s.info["sector"]:
            continue
        a, b = np.searchsorted(peer.bins, [bins[0], bins[-1] + 1])
        loc = np.isin(peer.bins[a:b], bins)
        bits = [
            r["value"]
            for r in window["bits"]
            if np.isin(peer.bins[a:b][(peer.s.quality[a:b] & r["value"]) != 0], r["bins"]).any()
        ]
        result.append(
            dict(
                target=peer.s.target,
                shared_bits=bits,
                same_detector=tr.s.key == peer.s.key,
                nearby=_distance(tr.s.info["sky"], peer.s.info["sky"]) <= radius,
                same_cell=tr.s.key == peer.s.key and tr.cell == peer.cell,
                synchronous=[
                    k
                    for k, x in peer.flags.items()
                    if (k != "quality" or bits)
                    and np.isin(peer.bins[a:b][x[a:b]], window["trigger_bins"][k]).any()
                ],
                rows=int(loc.sum()),
                triggers=[k for k, x in peer.flags.items() if x[a:b][loc].any()],
            )
        )
    return result


def visits(
    traces: list[Trace], signals: list[Document], maps: list[Document], radius: float
) -> list[Document]:
    out: list[Document] = []
    tracks = {m["detector"]: m for m in maps}
    for tr in traces:
        own = [r for r in signals if r["target"] == tr.s.target]
        for r in own:
            p = r["period_days"]
            width = r["hours"] / 24
            start = math.ceil((tr.s.t[0] - r["day"]) / p)
            stop = math.floor((tr.s.t[-1] - r["day"]) / p)
            if len(out) + stop - start + 1 > 4096:
                raise CaseError("Limit the field to 4096 predicted visits.")
            for cycle in range(start, stop + 1):
                t = r["day"] + cycle * p
                main = _window(tr, t, width)
                controls = []
                for shift in (-3.0, 3.0):
                    at = t + shift * width
                    if not _overlap(at, width, own):
                        controls.append(_window(tr, at, width))
                peers = _peers(tr, traces, main, radius)
                track = tracks[tr.s.key]
                bins = [i for i in main["bins"] if 0 <= i < len(track["votes"])]
                peak = max(bins, key=lambda i: track["votes"][i], default=None)
                votes = track["votes"][peak] if peak is not None else None
                instrument = set(main["triggers"]) & {"quality", "background", "pointing", "jump"}
                corroborated = any(
                    x["same_detector"]
                    and not x["same_cell"]
                    and instrument.intersection(x["synchronous"])
                    for x in peers
                )
                quiet = [c for c in controls if c["status"] == "measured" and not c["triggers"]]
                if not main["rows"]:
                    state = "gap"
                elif instrument and corroborated and quiet:
                    state = "shared warning"
                elif instrument:
                    state = "local warning"
                elif votes is not None and votes >= 3:
                    state = "coincidence"
                elif not quiet or main["status"] != "measured" or len(main["peaks"]) < 4:
                    state = "limited comparison"
                else:
                    state = "no instrument trigger"
                out.append(
                    dict(
                        id=r["id"],
                        target=tr.s.target,
                        detector=tr.s.key,
                        cycle=cycle,
                        event=main,
                        controls=controls,
                        quiet=len(quiet),
                        peers=peers,
                        peak=peak,
                        votes=votes,
                        state=state,
                    )
                )
    return out
