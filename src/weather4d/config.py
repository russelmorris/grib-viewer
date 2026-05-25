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
    # appauthor=False so Windows produces `AppData\Local\weather4d\config.json`
    # instead of the double-nested `AppData\Local\weather4d\weather4d\config.json`
    # (platformdirs defaults appauthor to the appname on Windows).
    return Path(platformdirs.user_config_dir("weather4d", appauthor=False)) / "config.json"


def default_download_dir() -> Path:
    return Path(platformdirs.user_documents_dir()) / "weather4d" / "outputs"


@dataclass
class Config:
    download_dir: Path = field(default_factory=default_download_dir)
    last_source: str = "noaa_gfs"
    concurrency: int = 4
    library_folders: list[Path] = field(default_factory=list)
    splitter_preset: str = "50_50"  # "map_full" | "50_50" | "chart_full" | "side_by_side"
    sidebar_collapsed: bool = True
    # Remembered departure datetimes per plain GPX route (ISO UTC string),
    # keyed by absolute file path. Lets the viewer auto-restore the last
    # chosen departure when the user re-selects a familiar route.
    route_departures: dict[str, str] = field(default_factory=dict)


def load() -> Config:
    path = _config_path()
    if not path.exists():
        return Config()
    raw = json.loads(path.read_text())
    return Config(
        download_dir=Path(raw.get("download_dir", str(default_download_dir()))),
        last_source=raw.get("last_source", "noaa_gfs"),
        concurrency=int(raw.get("concurrency", 4)),
        library_folders=[Path(p) for p in raw.get("library_folders", [])],
        splitter_preset=raw.get("splitter_preset", "50_50"),
        sidebar_collapsed=bool(raw.get("sidebar_collapsed", True)),
        route_departures=dict(raw.get("route_departures") or {}),
    )


def save(cfg: Config) -> None:
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    serial = asdict(cfg)
    serial["download_dir"] = str(cfg.download_dir)
    serial["library_folders"] = [str(p) for p in cfg.library_folders]
    path.write_text(json.dumps(serial, indent=2))


def get_cmems_credentials() -> tuple[str, str] | None:
    """Return (username, password) if both are set to non-empty values, else None."""
    user = keyring.get_password(_KEYRING_SERVICE, _CMEMS_USER_KEY)
    pw = keyring.get_password(_KEYRING_SERVICE, _CMEMS_PASS_KEY)
    # `is not None` rather than truthy so a partially-empty pair surfaces as
    # "broken" rather than "missing" — but we still reject empty strings since
    # the CMEMS API would reject them anyway.
    if user is None or pw is None or not user or not pw:
        return None
    return user, pw


def set_cmems_credentials(username: str, password: str) -> None:
    if not username or not password:
        raise ValueError("CMEMS username and password must both be non-empty")
    keyring.set_password(_KEYRING_SERVICE, _CMEMS_USER_KEY, username)
    keyring.set_password(_KEYRING_SERVICE, _CMEMS_PASS_KEY, password)


def clear_cmems_credentials() -> None:
    for k in (_CMEMS_USER_KEY, _CMEMS_PASS_KEY):
        try:
            keyring.delete_password(_KEYRING_SERVICE, k)
        except keyring.errors.PasswordDeleteError:
            pass
