"""Shared pytest configuration."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SEEDS_DIR = REPO_ROOT / "seeds"
DATA_DIR = REPO_ROOT / "data"


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Skip @pytest.mark.network when WEATHER4D_NO_NET=1."""
    if os.environ.get("WEATHER4D_NO_NET") == "1":
        skip_net = pytest.mark.skip(reason="WEATHER4D_NO_NET=1")
        for item in items:
            if "network" in item.keywords:
                item.add_marker(skip_net)


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def seeds_dir() -> Path:
    return SEEDS_DIR


@pytest.fixture(scope="session")
def data_dir() -> Path:
    return DATA_DIR
