"""NetCDF writer test — feed it parsed PointForecast objects, read back."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import xarray as xr

from weather4d.sources.windy_point import (
    PointForecast,
    write_route_forecast_nc,
)


def _stub_pf(start: datetime, n_steps: int = 8) -> PointForecast:
    times = [start + timedelta(hours=3 * i) for i in range(n_steps)]
    return PointForecast(
        times=times,
        variables={
            "u10": [float(i) for i in range(n_steps)],
            "v10": [float(-i) for i in range(n_steps)],
            "msl": [101325.0 + i for i in range(n_steps)],
        },
        run=start,
        model="ECMWF",
    )


def test_write_then_read_round_trip(tmp_path):
    start = datetime(2026, 5, 1, 0, 0, tzinfo=UTC)
    pfs = [
        (10.0, 20.0, _stub_pf(start)),
        (10.5, 20.0, _stub_pf(start)),
        (11.0, 20.0, _stub_pf(start)),
    ]
    out = tmp_path / "windy.nc"
    write_route_forecast_nc(out, waypoint_forecasts=pfs, run=start, model_label="ecmwf-ens")

    ds = xr.open_dataset(out)
    try:
        assert "u10" in ds.data_vars
        assert "v10" in ds.data_vars
        assert "msl" in ds.data_vars
        assert ds.sizes["time"] == 8
        assert ds.sizes["waypoint"] == 3
        # Per-waypoint coords preserved.
        assert list(ds["waypoint_lat"].values) == [10.0, 10.5, 11.0]
        # Variable shape (waypoint, time)
        assert ds["u10"].shape == (3, 8)
    finally:
        ds.close()


def test_write_refuses_when_empty(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        write_route_forecast_nc(
            tmp_path / "windy.nc",
            waypoint_forecasts=[],
            run=datetime(2026, 5, 1, 0, 0, tzinfo=UTC),
            model_label="ecmwf",
        )
