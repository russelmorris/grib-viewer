"""Saved passage state — bundles {route, weather GRIB, waves GRIB, Windy NC,
splitter preset} under a user-chosen name so it can be re-opened in one step.

Storage: one JSON per passage under
``<platformdirs.user_config_dir("weather4d")>/passages/<slug>.json``.
File paths are stored as absolute strings (we don't try to be portable across
machines — passages reference real local files).
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import platformdirs

VALID_PRESETS = ("map", "fifty_fifty", "chart")


def _passages_dir() -> Path:
    p = Path(platformdirs.user_config_dir("weather4d", appauthor=False)) / "passages"
    p.mkdir(parents=True, exist_ok=True)
    return p


_SLUG_RE = re.compile(r"[^A-Za-z0-9._-]+")


def slugify(name: str) -> str:
    s = _SLUG_RE.sub("-", name.strip())
    return s.strip(".-_") or "passage"


@dataclass
class Passage:
    name: str
    route: str                              # absolute path
    weather: str | None = None
    waves: str | None = None
    windy_long_range: str | None = None
    splitter_preset: str = "fifty_fifty"
    notes: str = ""
    created: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def __post_init__(self) -> None:
        if self.splitter_preset not in VALID_PRESETS:
            raise ValueError(
                f"splitter_preset must be one of {VALID_PRESETS}, got {self.splitter_preset!r}"
            )
        if not self.name.strip():
            raise ValueError("Passage.name is required")
        if not self.route:
            raise ValueError("Passage.route is required")


def save_passage(p: Passage, *, dir_override: Path | None = None) -> Path:
    """Write a Passage as JSON. Returns the file path."""
    p.updated = datetime.now(UTC).isoformat()
    target = (dir_override or _passages_dir()) / f"{slugify(p.name)}.json"
    target.write_text(json.dumps(asdict(p), indent=2), encoding="utf-8")
    return target


def load_passage(name: str, *, dir_override: Path | None = None) -> Passage:
    """Load a Passage by exact name (slug-matched)."""
    target = (dir_override or _passages_dir()) / f"{slugify(name)}.json"
    if not target.exists():
        raise FileNotFoundError(f"no passage named {name!r} at {target}")
    data = json.loads(target.read_text(encoding="utf-8"))
    return Passage(**data)


def list_passages(*, dir_override: Path | None = None) -> list[Passage]:
    """Return all saved passages, newest first by ``updated``."""
    pdir = dir_override or _passages_dir()
    out: list[Passage] = []
    for f in pdir.glob("*.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            out.append(Passage(**data))
        except Exception:
            # Corrupt or schema-mismatched file — skip silently.
            continue
    out.sort(key=lambda p: p.updated, reverse=True)
    return out


def delete_passage(name: str, *, dir_override: Path | None = None) -> bool:
    """Remove a passage by name. Returns True if a file was removed."""
    target = (dir_override or _passages_dir()) / f"{slugify(name)}.json"
    if not target.exists():
        return False
    target.unlink()
    return True
