"""Persistent settings + secure credential storage."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import keyring
import keyring.errors
import platformdirs

_KEYRING_SERVICE = "weather4d"
_CMEMS_USER_KEY = "cmems_username"
_CMEMS_PASS_KEY = "cmems_password"


def _config_path() -> Path:
    return Path(platformdirs.user_config_dir("weather4d")) / "config.json"


def default_download_dir() -> Path:
    return Path(platformdirs.user_documents_dir()) / "weather4d" / "outputs"


@dataclass
class Config:
    download_dir: Path = field(default_factory=default_download_dir)
    last_source: str = "noaa_gfs"
    concurrency: int = 4


def load() -> Config:
    path = _config_path()
    if not path.exists():
        return Config()
    raw = json.loads(path.read_text())
    return Config(
        download_dir=Path(raw.get("download_dir", str(default_download_dir()))),
        last_source=raw.get("last_source", "noaa_gfs"),
        concurrency=int(raw.get("concurrency", 4)),
    )


def save(cfg: Config) -> None:
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    serial = asdict(cfg)
    serial["download_dir"] = str(cfg.download_dir)
    path.write_text(json.dumps(serial, indent=2))


def get_cmems_credentials() -> tuple[str, str] | None:
    user = keyring.get_password(_KEYRING_SERVICE, _CMEMS_USER_KEY)
    pw = keyring.get_password(_KEYRING_SERVICE, _CMEMS_PASS_KEY)
    if user and pw:
        return user, pw
    return None


def set_cmems_credentials(username: str, password: str) -> None:
    keyring.set_password(_KEYRING_SERVICE, _CMEMS_USER_KEY, username)
    keyring.set_password(_KEYRING_SERVICE, _CMEMS_PASS_KEY, password)


def clear_cmems_credentials() -> None:
    for k in (_CMEMS_USER_KEY, _CMEMS_PASS_KEY):
        try:
            keyring.delete_password(_KEYRING_SERVICE, k)
        except keyring.errors.PasswordDeleteError:
            pass
