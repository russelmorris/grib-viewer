"""In-memory GRIB + Route registries with optional folder scanning."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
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
        self._bundles: dict[str, Bundle] = {}  # keyed by bundle.id
        self._listeners: list[_OnChange] = []

    @property
    def bundles(self) -> tuple[Bundle, ...]:
        # Newest first by created timestamp.
        return tuple(sorted(self._bundles.values(),
                             key=lambda b: b.created, reverse=True))

    def add_bundle(self, bundle_dir: Path) -> Bundle | None:
        """Read ``bundle_dir/bundle.json`` and register the bundle. Returns
        the Bundle on success, None if the manifest is missing/corrupt."""
        manifest_path = bundle_dir / "bundle.json"
        if not manifest_path.exists():
            return None
        try:
            import json
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            return None
        weather: list[Path] = []
        waves: list[Path] = []
        currents: list[Path] = []
        for src in data.get("sources") or []:
            label = (src.get("label") or "").lower()
            for f in src.get("files") or []:
                p = Path(f)
                if not p.exists():
                    continue
                if "current" in label or "cmems" in label:
                    currents.append(p)
                elif "wave" in label:
                    waves.append(p)
                else:
                    weather.append(p)
        bundle = Bundle(
            id=data.get("bundle_id") or bundle_dir.name,
            dir=bundle_dir,
            label=(f"{Path(data.get('route_path') or '').stem} — "
                   f"{(data.get('created') or '')[:16].replace('T', ' ')}"),
            created=data.get("created") or "",
            route_path=data.get("route_path") or "",
            weather_files=tuple(weather),
            wave_files=tuple(waves),
            current_files=tuple(currents),
        )
        self._bundles[bundle.id] = bundle
        # Also register every file individually so chart code that resolves
        # by Path still finds them. The new bundle dropdown filters them
        # logically; the underlying GribFile records still need to exist.
        for p in bundle.all_files:
            try:
                self._gribs[p] = extract_grib_meta(p)
            except Exception:
                continue
        self._notify()
        return bundle

    def scan_for_bundles(self, downloads_root: Path) -> int:
        """Scan ``downloads_root`` for ``<bundle_id>/bundle.json`` manifests
        and register each as a Bundle. Returns the number registered."""
        if not downloads_root.exists():
            return 0
        n = 0
        for entry in downloads_root.iterdir():
            if entry.is_dir() and (entry / "bundle.json").exists():
                if self.add_bundle(entry) is not None:
                    n += 1
        return n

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
        (extension or content not recognised). Notifies listeners on success.

        Broad ``Exception`` catch on the GRIB path because cfgrib raises a
        long tail of error types (EOFError on truncated files, RuntimeError
        on corrupt indices, etc.) — none of which should be allowed to
        crash the viewer's library scan. A failed read = file is skipped
        for the session; user can delete or re-download."""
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
        except GpxParseError:
            return None
        except Exception:  # GribMetaError + cfgrib EOFError + ...
            return None
        self._notify()
        return kind

    def set_route(self, path: Path, route: RouteFile) -> None:
        """Replace the registered route at ``path`` with a custom RouteFile
        (e.g. one whose timestamps have been refined by polar simulation).
        Notifies listeners so dependent UI refreshes."""
        self._routes[path] = route
        self._notify()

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


_SKIP_DIRS = {"_downloads"}  # download cache — partial files may hang cfgrib


@dataclass(frozen=True)
class Bundle:
    """One ⬇ Download invocation's outputs, grouped by source kind. Built
    from the ``bundle.json`` manifest written by ``passage_download``."""

    id: str                              # e.g. "20260506_0930_Brisbane_to_Fiji"
    dir: Path                            # bundle root
    label: str                           # shown in the dropdown
    created: str                         # ISO datetime
    route_path: str
    weather_files: tuple[Path, ...] = ()  # GFS atm, ECMWF HRES atm, ECMWF ENS atm
    wave_files: tuple[Path, ...] = ()     # GFS wave, ECMWF HRES wave, ECMWF ENS wave
    current_files: tuple[Path, ...] = ()  # CMEMS uo/vo

    @property
    def all_files(self) -> tuple[Path, ...]:
        return self.weather_files + self.wave_files + self.current_files


def _walk_files(folder: Path) -> Iterable[Path]:
    # Some Windows paths are reparse points (OneDrive cloud-only files,
    # offline Documents redirections, etc.) where os.stat() raises
    # WinError 4393. We skip them rather than letting one bad file kill
    # the whole scan — and by extension, the viewer process.
    # Also skip the download cache (`_downloads/`) — its contents are
    # session-managed by the orchestrator, not user-curated, and may
    # contain partial files mid-download.
    for p in folder.rglob("*"):
        try:
            # Skip any path that traverses through a known cache dir.
            if any(part in _SKIP_DIRS for part in p.parts):
                continue
            if p.is_file():
                yield p
        except OSError:
            continue
