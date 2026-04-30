"""In-memory GRIB + Route registries with optional folder scanning."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Literal

from .gpx_io import GpxParseError, parse_route
from .grib_meta import GribMetaError, extract_grib_meta
from .types import GribFile, RouteFile

_GRIB_EXTS = {".grb", ".grib", ".grib2", ".nc"}
_GPX_EXTS = {".gpx"}

_OnChange = Callable[[], None]


def _is_within(child: Path, parent: Path) -> bool:
    """True if ``child`` is at or below ``parent`` after resolving symlinks
    where possible.  Returns False on permission/IO errors."""
    try:
        c = child.resolve()
        p = parent.resolve()
    except OSError:
        c, p = child, parent
    try:
        c.relative_to(p)
        return True
    except ValueError:
        return False


class Library:
    """In-memory registry of loaded GRIBs and routes.

    Use `scan_folder` to populate from a directory, or `add_file` for
    individual file additions (e.g. drag-drop from the GUI). Listeners
    registered via `on_change` are called whenever the inventory changes.

    A future task (T13) will wire watchdog folder-watching to call
    `add_file` / `remove_file` on filesystem events.
    """

    def __init__(self) -> None:
        self._gribs: dict[Path, GribFile] = {}
        self._routes: dict[Path, RouteFile] = {}
        self._listeners: list[_OnChange] = []

    @property
    def gribs(self) -> tuple[GribFile, ...]:
        return tuple(self._gribs.values())

    @property
    def routes(self) -> tuple[RouteFile, ...]:
        return tuple(self._routes.values())

    def on_change(self, listener: _OnChange) -> None:
        self._listeners.append(listener)

    def add_file(self, path: Path) -> Literal["grib", "route"] | None:
        """Add a single file. Returns kind on success, None if unsupported
        (extension or content not recognised). Notifies listeners on success."""
        kind = _classify(path)
        if kind is None:
            return None
        try:
            if kind == "grib":
                self._gribs[path] = extract_grib_meta(path)
            else:
                from .gpx_io import densify_route
                raw = parse_route(path)
                self._routes[path] = densify_route(raw, max_leg_nm=30.0)
        except (GribMetaError, GpxParseError):
            return None
        self._notify()
        return kind

    def remove_file(self, path: Path) -> bool:
        """Remove a file from the registry. Returns True if anything changed."""
        removed = False
        if path in self._gribs:
            del self._gribs[path]
            removed = True
        if path in self._routes:
            del self._routes[path]
            removed = True
        if removed:
            self._notify()
        return removed

    def remove_folder(self, folder: Path) -> int:
        """Remove every registered file whose path is inside ``folder``.
        Returns the number of files removed.  Triggers ONE on_change
        notification at the end."""
        try:
            folder = folder.resolve()
        except OSError:
            pass
        to_drop_g = [
            p for p in self._gribs
            if _is_within(p, folder)
        ]
        to_drop_r = [
            p for p in self._routes
            if _is_within(p, folder)
        ]
        for p in to_drop_g:
            del self._gribs[p]
        for p in to_drop_r:
            del self._routes[p]
        n = len(to_drop_g) + len(to_drop_r)
        if n > 0:
            self._notify()
        return n

    def scan_folder(self, folder: Path) -> None:
        """Recursively add every file under `folder` that has a recognised
        extension. Notifies once per added file."""
        for child in _walk_files(folder):
            self.add_file(child)

    def _notify(self) -> None:
        for ln in self._listeners:
            ln()


def _classify(path: Path) -> Literal["grib", "route"] | None:
    suffix = path.suffix.lower()
    if suffix in _GRIB_EXTS:
        return "grib"
    if suffix in _GPX_EXTS:
        return "route"
    return None


def _walk_files(folder: Path) -> Iterable[Path]:
    for p in folder.rglob("*"):
        if p.is_file():
            yield p
