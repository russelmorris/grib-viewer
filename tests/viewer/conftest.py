"""Shared fixtures for viewer tests."""

from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PREDICTWIND_DIR = REPO_ROOT / "preditcWind"


@pytest.fixture(scope="session")
def predictwind_dir() -> Path:
    return PREDICTWIND_DIR


@pytest.fixture(scope="session")
def sample_gpx(predictwind_dir: Path) -> Path:
    return predictwind_dir / "Offshore_Route_GFS_20260502_0151Z.gpx"


@pytest.fixture(scope="session")
def sample_gfs_grib(predictwind_dir: Path) -> Path:
    grib_dir = predictwind_dir / "GRIB Files"
    return next(grib_dir.glob("*GFS_WRPaG*.grb"))


@pytest.fixture(scope="session")
def sample_ecmwf_wave_grib(predictwind_dir: Path) -> Path:
    grib_dir = predictwind_dir / "GRIB Files"
    return next(grib_dir.glob("*ECMWF_Wave*.grb"))
