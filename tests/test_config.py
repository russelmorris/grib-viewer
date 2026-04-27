import json
from pathlib import Path

import keyring
import pytest

from weather4d import config


@pytest.fixture
def memory_keyring():
    """Use an in-memory keyring backend so tests don't touch the OS store."""
    class MemoryBackend(keyring.backend.KeyringBackend):
        priority = 1

        def __init__(self) -> None:
            self._store: dict[tuple[str, str], str] = {}

        def set_password(self, service: str, user: str, pw: str) -> None:
            self._store[(service, user)] = pw

        def get_password(self, service: str, user: str) -> str | None:
            return self._store.get((service, user))

        def delete_password(self, service: str, user: str) -> None:
            self._store.pop((service, user), None)

    original = keyring.get_keyring()
    keyring.set_keyring(MemoryBackend())
    yield
    keyring.set_keyring(original)


def test_config_round_trips_download_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "_config_path", lambda: tmp_path / "config.json")
    cfg = config.load()
    assert cfg.download_dir == config.default_download_dir()
    cfg.download_dir = tmp_path / "downloads"
    config.save(cfg)
    raw = json.loads((tmp_path / "config.json").read_text())
    assert raw["download_dir"] == str(tmp_path / "downloads")
    assert config.load().download_dir == tmp_path / "downloads"


def test_config_load_returns_defaults_when_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "_config_path", lambda: tmp_path / "missing.json")
    cfg = config.load()
    assert cfg.download_dir == config.default_download_dir()
    assert cfg.last_source == "noaa_gfs"
    assert cfg.concurrency == 4


def test_keyring_round_trip(memory_keyring: None) -> None:
    assert config.get_cmems_credentials() is None
    config.set_cmems_credentials("user1", "pass1")
    assert config.get_cmems_credentials() == ("user1", "pass1")
    config.clear_cmems_credentials()
    assert config.get_cmems_credentials() is None


def test_keyring_partial_returns_none(memory_keyring: None) -> None:
    """If only username or only password is set, treat as no creds."""
    import keyring as kr

    kr.set_password("weather4d", "cmems_username", "u")
    # password not set
    assert config.get_cmems_credentials() is None


def test_clear_credentials_when_none_does_not_raise(memory_keyring: None) -> None:
    # Should be a no-op even if no creds were ever set.
    config.clear_cmems_credentials()
    assert config.get_cmems_credentials() is None


def test_set_credentials_rejects_empty(memory_keyring: None) -> None:
    with pytest.raises(ValueError, match="non-empty"):
        config.set_cmems_credentials("", "pw")
    with pytest.raises(ValueError, match="non-empty"):
        config.set_cmems_credentials("user", "")
    assert config.get_cmems_credentials() is None


def test_library_folders_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "_config_path", lambda: tmp_path / "config.json")
    cfg = config.load()
    assert cfg.library_folders == []
    cfg.library_folders = [tmp_path / "a", tmp_path / "b"]
    config.save(cfg)
    assert config.load().library_folders == [tmp_path / "a", tmp_path / "b"]
