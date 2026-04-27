"""Aggregate GRIB samples + route position into a single instrument readout."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

from .interpolation import interpolate_route, sample_grib
from .types import ActiveSelection
from .wind_math import true_to_apparent

# cfgrib shortName aliases (some files use 10u, others u10, others UGRD).
_U_KEYS = ("10u", "u10", "UGRD")
_V_KEYS = ("10v", "v10", "VGRD")
_GUST_KEYS = ("10fg", "i10fg", "GUST")
_PRECIP_RATE_KEYS = ("prate",)  # PredictWind GFS uses prate (kg/m²/s)
_PRECIP_ACC_KEYS = ("tp", "APCP")  # ECMWF / NOMADS use accumulated total (m or mm)
_CAPE_KEYS = ("cape", "CAPE")
_HS_KEYS = ("swh", "HTSGW")

_MS_TO_KT = 1.943844                # m/s -> knots
_PRATE_TO_MM_PER_HOUR = 3600.0      # kg/m²/s == mm/s for water -> mm/h


@dataclass(frozen=True)
class Instruments:
    """Point-in-time readout displayed in the instrument strip."""

    tws: float                  # kt
    twd: float                  # deg, met convention "from"
    aws: float                  # kt
    awa: float                  # deg, magnitude in [0, 180]
    tack: str                   # "P" or "S"
    bsp: float                  # kt
    hs: float | None            # m
    precip: float | None        # mm/h
    cape: float | None          # J/kg
    pos: tuple[float, float]    # (lat, lon) — lon in same convention as the GRIB
    cog: float                  # deg


def compute_instruments(sel: ActiveSelection, t: datetime) -> Instruments:
    if sel.route is None:
        raise ValueError("compute_instruments requires a route in ActiveSelection")
    if sel.weather is None:
        raise ValueError("compute_instruments requires a weather source in ActiveSelection")

    wp = interpolate_route(sel.route, t)
    bsp = wp.bsp_kt
    cog = wp.cog_deg
    pos = (wp.lat, wp.lon)

    wx = sample_grib(sel.weather, lat=wp.lat, lon=wp.lon, t=t)
    u = _first_present(wx, _U_KEYS)
    v = _first_present(wx, _V_KEYS)
    if u is None or v is None:
        raise ValueError(
            f"weather GRIB missing wind components; have {sorted(wx)}"
        )
    tws = math.hypot(u, v) * _MS_TO_KT
    # Met convention: TWD is the direction the wind blows FROM. The (u, v)
    # vector points TO; "from" is opposite, hence atan2(-u, -v).
    twd = math.degrees(math.atan2(-u, -v)) % 360

    aws, awa_signed = true_to_apparent(tws=tws, twd=twd, bsp=bsp, cog=cog)
    tack = "P" if awa_signed < 0 else "S"

    hs: float | None = None
    if sel.waves_currents is not None:
        try:
            waves = sample_grib(sel.waves_currents, lat=wp.lat, lon=wp.lon, t=t)
            hs = _first_present(waves, _HS_KEYS)
        except Exception:
            hs = None

    return Instruments(
        tws=tws,
        twd=twd,
        aws=aws,
        awa=abs(awa_signed),
        tack=tack,
        bsp=bsp,
        hs=hs,
        precip=_precip_in_mm_per_hour(wx),
        cape=_first_present(wx, _CAPE_KEYS),
        pos=pos,
        cog=cog,
    )


def _first_present(d: dict[str, float], keys: tuple[str, ...]) -> float | None:
    for k in keys:
        if k in d:
            return d[k]
    return None


def _precip_in_mm_per_hour(wx: dict[str, float]) -> float | None:
    """GFS GRIBs use `prate` (kg/m²/s = mm/s); ECMWF uses `tp` (m or mm)."""
    rate = _first_present(wx, _PRECIP_RATE_KEYS)
    if rate is not None:
        return rate * _PRATE_TO_MM_PER_HOUR
    acc = _first_present(wx, _PRECIP_ACC_KEYS)
    if acc is not None:
        # `tp` is total accumulated precip; instantaneous rate is approximate.
        # ECMWF stores in m, NOMADS in mm — assume mm here. T15 may need to
        # divide by step interval if displaying as a rate.
        return acc
    return None
