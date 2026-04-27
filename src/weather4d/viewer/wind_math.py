"""Pure sailing-physics functions: true→apparent wind, BSP from route leg."""

from __future__ import annotations

import math
from datetime import datetime

# Earth radius in nautical miles for great-circle distance.
_R_NM = 3440.065


def true_to_apparent(*, tws: float, twd: float, bsp: float, cog: float) -> tuple[float, float]:
    """Compute (apparent wind speed kt, signed apparent wind angle deg).

    Convention:
      TWD/COG are compass bearings in degrees, "from where the wind blows /
      where the boat heads" respectively.
      AWA is signed: positive = starboard side (wind on right of bow),
      negative = port side. Magnitude in [0, 180].

    Formula (vector addition, boat-relative frame with bow along +y):
      relative wind direction = TWD - COG (degrees from bow)
      x: tws * sin(rel)               # crosswind component
      y: tws * cos(rel) + bsp         # longitudinal: boat motion adds opposing wind
      AWS = hypot(x, y)
      AWA = degrees(atan2(x, y))
    """
    rel = math.radians(twd - cog)
    awa_x = tws * math.sin(rel)
    awa_y = tws * math.cos(rel) + bsp
    aws = math.hypot(awa_x, awa_y)
    awa = math.degrees(math.atan2(awa_x, awa_y))
    return aws, awa


def bsp_from_leg(
    *, lat1: float, lon1: float, lat2: float, lon2: float, t1: datetime, t2: datetime
) -> float:
    """Boat speed for a leg = great-circle distance (nm) / hours elapsed."""
    dt_s = (t2 - t1).total_seconds()
    if dt_s <= 0:
        raise ValueError("leg has zero duration")
    return _great_circle_nm(lat1, lon1, lat2, lon2) / (dt_s / 3600)


def _great_circle_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    )
    return 2 * _R_NM * math.asin(math.sqrt(a))
