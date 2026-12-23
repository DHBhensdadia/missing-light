"""Convert explicitly identified exposure stamps to BJD_TDB minus 2457000."""

import warnings
from decimal import Context, Decimal, localcontext

from .evidence import CaseError, Document, fields, number
from .targets import position

ORIGIN = Decimal(2457000)
DAY = Decimal(86400)
PHASE = {"start": Decimal("0.5"), "middle": Decimal(0), "end": Decimal("-0.5")}


def _ground(times: list[Decimal], shifts: list[Decimal], site: object) -> list[Decimal]:
    from astropy.coordinates import EarthLocation, SkyCoord  # type: ignore[import-untyped]
    from astropy.time import Time, TimeDelta  # type: ignore[import-untyped]
    from astropy.utils import iers  # type: ignore[import-untyped]

    data = fields(site, {"ra", "dec", "lon", "lat", "height_m"})
    target = SkyCoord(*position(data["ra"], data["dec"]), unit="deg", frame="icrs")
    lon, lat, height = (number(data[k], k) for k in ("lon", "lat", "height_m"))
    if not -180 <= lon <= 180 or not -90 <= lat <= 90 or not -500 <= height <= 10000:
        raise CaseError("Check east longitude, latitude and observatory height in metres.")
    location = EarthLocation.from_geodetic(lon, lat, height)
    if not times:
        return []
    try:
        with warnings.catch_warnings(), iers.conf.set_temp("auto_download", False):
            warnings.simplefilter("error")
            t = Time([str(x) for x in times], format="jd", scale="utc", location=location)
            t = t + TimeDelta([float(x) for x in shifts], format="sec")
            delay = t.light_travel_time(target, kind="barycentric", ephemeris="builtin")
            return list((t.tdb + delay).to_value("jd", subfmt="decimal"))
    except (ValueError, RuntimeError, Warning, OverflowError) as error:
        raise CaseError(
            "UTC correction unavailable. Check dates and local IERS coverage."
        ) from error


def plain(value: Decimal) -> str:
    with localcontext(Context(prec=50)):
        s = format(value.quantize(Decimal("1e-18")), "f").rstrip("0").rstrip(".")
        return "0" if s == "-0" else s


def convert(samples: list[Document], clock: str, stamp: str, site: object = None) -> Document:
    """Apply midpoint shifts exactly once. Unknown clocks remain inspectable."""
    if clock not in ("BJD_TDB", "BTJD_TDB", "JD_UTC", "MJD_UTC", "unknown"):
        raise CaseError("Unsupported clock. Use unknown to audit without conversion.")
    if not isinstance(stamp, str) or stamp not in PHASE:
        raise CaseError("Exposure stamp must be start, middle or end.")
    terrestrial = clock in ("JD_UTC", "MJD_UTC")
    if not terrestrial and site is not None:
        raise CaseError("Only topocentric UTC inputs may request a light-time correction.")
    info = {
        "input": clock,
        "stamp": stamp,
        "output": "BTJD_TDB",
        "reference_jd": str(ORIGIN),
        "correction": "already barycentric",
        "site": site,
    }
    if clock == "unknown" or (terrestrial and site is None):
        info.update(output=None, correction="unresolved")
        return info
    valid = [s for s in samples if s["native_time"] is not None and s["exposure_s"] is not None]
    with localcontext(Context(prec=50)):
        offset = {"BTJD_TDB": ORIGIN, "MJD_UTC": Decimal("2400000.5")}.get(clock, Decimal(0))
        times = [Decimal(s["native_time"]) + offset for s in valid]
        shifts = [Decimal(s["exposure_s"]) * PHASE[stamp] for s in valid]
        if terrestrial:
            from importlib.metadata import version

            import astropy  # type: ignore[import-untyped]

            info.update(
                correction="topocentric UTC to barycentric TDB",
                ephemeris="builtin",
                astropy=astropy.__version__,
                iers=version("astropy-iers-data"),
            )
            result = _ground(times, shifts, site)
        else:
            result = [t + dt / DAY for t, dt in zip(times, shifts, strict=True)]
        for row, t in zip(valid, result, strict=True):
            row["time"] = plain(t - ORIGIN)
            row["bjd_tdb"] = plain(t)
    return info
