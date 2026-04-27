from datetime import timedelta
from pathlib import Path

import pytest

from weather4d.viewer.gpx_io import parse_route
from weather4d.viewer.grib_meta import extract_grib_meta
from weather4d.viewer.instruments import Instruments, compute_instruments
from weather4d.viewer.types import ActiveSelection


def test_compute_instruments_full_selection(
    sample_gfs_grib: Path, sample_ecmwf_wave_grib: Path, sample_gpx: Path
) -> None:
    weather = extract_grib_meta(sample_gfs_grib)
    waves = extract_grib_meta(sample_ecmwf_wave_grib)
    route = parse_route(sample_gpx)
    sel = ActiveSelection(
        weather=weather,
        waves_currents=waves,
        route=route,
        playhead_time=route.departure + timedelta(hours=12),
    )
    inst = compute_instruments(sel, sel.playhead_time)
    assert isinstance(inst, Instruments)
    assert 0 <= inst.tws <= 100
    assert 0 <= inst.twd < 360
    assert inst.aws >= 0
    assert -180 <= inst.awa <= 180
    assert inst.tack in {"P", "S"}
    assert inst.bsp > 0
    # Hs may be None if the wave GRIB doesn't cover this exact point/time
    assert inst.hs is None or inst.hs >= 0
    assert -90 <= inst.pos[0] <= 90
    # Position lon could be in either signed convention
    assert -180 <= inst.pos[1] <= 360
    assert 0 <= inst.cog < 360


def test_compute_instruments_without_route_raises(sample_gfs_grib: Path) -> None:
    weather = extract_grib_meta(sample_gfs_grib)
    sel = ActiveSelection(
        weather=weather, waves_currents=None, route=None,
        playhead_time=weather.run,
    )
    with pytest.raises(ValueError, match="route"):
        compute_instruments(sel, sel.playhead_time)


def test_compute_instruments_without_weather_raises(sample_gpx: Path) -> None:
    route = parse_route(sample_gpx)
    sel = ActiveSelection(
        weather=None, waves_currents=None, route=route,
        playhead_time=route.departure,
    )
    with pytest.raises(ValueError, match="weather"):
        compute_instruments(sel, sel.playhead_time)


def test_compute_instruments_unit_conversions(
    sample_gfs_grib: Path, sample_gpx: Path
) -> None:
    """Wind values in GRIB are m/s — TWS must be in knots in the output."""
    weather = extract_grib_meta(sample_gfs_grib)
    route = parse_route(sample_gpx)
    sel = ActiveSelection(
        weather=weather, waves_currents=None, route=route,
        playhead_time=route.departure + timedelta(hours=12),
    )
    inst = compute_instruments(sel, sel.playhead_time)
    # Sanity: GFS winds at this place/time should be in 0–40 kt range
    assert 0 <= inst.tws <= 40
    # Precip rate should be in mm/h, typically 0–20 in normal conditions
    if inst.precip is not None:
        assert 0 <= inst.precip <= 100
