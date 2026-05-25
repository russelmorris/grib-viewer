"""Three dropdowns above the charts: Weather / Waves+Currents / Route + Long-range Windy."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from ...viewer.library import Bundle
from ...viewer.types import GribFile, RouteFile

_WINDY_FETCH = "__fetch_now__"
_WINDY_NONE = "__none__"


class ChooserRow(QWidget):
    """Four combo boxes for the active selection. Holds GribFile/RouteFile
    objects in the userData of each item; the index 0 entry of each combo
    is always 'None' (the user can intentionally clear)."""

    selection_changed = Signal()
    bundle_changed = Signal()       # emitted when user picks a different download bundle
    request_windy_fetch = Signal()  # emitted when user picks "Fetch now"

    def __init__(self) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        # Download bundle selector — when a bundle is picked, the other
        # combos repopulate with just that bundle's files. (none) clears
        # the filter so loose files (PredictWind GRIBs etc.) are visible.
        layout.addWidget(QLabel("Download:"))
        self.bundle_combo = QComboBox()
        self.bundle_combo.currentIndexChanged.connect(
            lambda _: self.bundle_changed.emit()
        )
        layout.addWidget(self.bundle_combo, 1)

        layout.addWidget(QLabel("Weather:"))
        self.weather_combo = QComboBox()
        layout.addWidget(self.weather_combo, 1)

        layout.addWidget(QLabel("Waves/Currents:"))
        self.waves_combo = QComboBox()
        layout.addWidget(self.waves_combo, 1)

        layout.addWidget(QLabel("Route:"))
        self.route_combo = QComboBox()
        layout.addWidget(self.route_combo, 1)

        self.windy_label = QLabel("Long-range:")
        layout.addWidget(self.windy_label)
        self.windy_combo = QComboBox()
        layout.addWidget(self.windy_combo, 1)

        for combo in (self.weather_combo, self.waves_combo, self.route_combo):
            combo.currentIndexChanged.connect(lambda _: self.selection_changed.emit())
        self.windy_combo.currentIndexChanged.connect(self._on_windy_change)

    def populate(
        self,
        *,
        gribs: list[GribFile],
        routes: list[RouteFile],
        windy_files: list[GribFile] | None = None,
        bundles: list[Bundle] | None = None,
    ) -> None:
        def _mtime(item):
            try:
                return item.path.stat().st_mtime
            except OSError:
                return 0.0
        gribs = sorted(gribs, key=_mtime, reverse=True)
        routes = sorted(routes, key=_mtime, reverse=True)
        windy_files = sorted(windy_files or [], key=_mtime, reverse=True)
        bundles = list(bundles or [])

        # Remember by-path what the user had selected before we clear+rebuild
        # the combos. Without this, every populate() (e.g. after a Library
        # change) snaps every dropdown back to "(none)" — feels like
        # whack-a-mole when the user is mid-selection.
        prev_weather = self._path_of(self.weather_combo)
        prev_waves   = self._path_of(self.waves_combo)
        prev_route   = self._path_of(self.route_combo)
        prev_windy   = self._path_of(self.windy_combo)
        prev_bundle_id = self.selected_bundle_id()

        # Repopulate the bundle combo first; downstream filtering depends on
        # which bundle (if any) is currently selected.
        self.bundle_combo.blockSignals(True)
        self.bundle_combo.clear()
        self.bundle_combo.addItem("(none)", userData=None)
        for b in bundles:
            self.bundle_combo.addItem(b.label, userData=b)
        if prev_bundle_id:
            for i in range(self.bundle_combo.count()):
                d = self.bundle_combo.itemData(i)
                if isinstance(d, Bundle) and d.id == prev_bundle_id:
                    self.bundle_combo.setCurrentIndex(i)
                    break
        self.bundle_combo.blockSignals(False)

        sel_bundle = self.bundle_combo.currentData()
        if isinstance(sel_bundle, Bundle):
            wpaths = set(sel_bundle.weather_files)
            xpaths = set(sel_bundle.wave_files) | set(sel_bundle.current_files)
            weather = [g for g in gribs if g.path in wpaths]
            waves_currents = [g for g in gribs if g.path in xpaths]
            routes_filtered = [r for r in routes if str(r.path) == sel_bundle.route_path]
        else:
            weather = [g for g in gribs if g.kind == "weather"]
            waves_currents = [g for g in gribs if g.kind in ("waves", "currents", "mixed")]
            routes_filtered = routes
        self._reload(self.weather_combo, weather)
        self._reload(self.waves_combo, waves_currents)
        self._reload(self.route_combo, routes_filtered)

        self.windy_combo.blockSignals(True)
        self.windy_combo.clear()
        self.windy_combo.addItem("(none)", userData=_WINDY_NONE)
        for w in windy_files:
            self.windy_combo.addItem(w.label, userData=w)
        self.windy_combo.addItem("⟳ Fetch via Windy extension", userData=_WINDY_FETCH)
        self.windy_combo.blockSignals(False)

        # Restore prior selections if those files still exist.
        self._restore_by_path(self.weather_combo, prev_weather)
        self._restore_by_path(self.waves_combo, prev_waves)
        self._restore_by_path(self.route_combo, prev_route)
        self._restore_by_path(self.windy_combo, prev_windy)

    @staticmethod
    def _path_of(combo: QComboBox) -> str | None:
        d = combo.currentData()
        if d is None or not hasattr(d, "path"):
            return None
        return str(d.path)

    @staticmethod
    def _restore_by_path(combo: QComboBox, target_path: str | None) -> None:
        if not target_path:
            return
        combo.blockSignals(True)
        try:
            for i in range(combo.count()):
                item = combo.itemData(i)
                if item is not None and hasattr(item, "path") and str(item.path) == target_path:
                    combo.setCurrentIndex(i)
                    return
        finally:
            combo.blockSignals(False)

    def selected(self) -> tuple[GribFile | None, GribFile | None, RouteFile | None]:
        return (
            self.weather_combo.currentData(),
            self.waves_combo.currentData(),
            self.route_combo.currentData(),
        )

    def selected_windy(self) -> GribFile | None:
        d = self.windy_combo.currentData()
        return d if isinstance(d, GribFile) else None

    def selected_bundle_id(self) -> str | None:
        d = self.bundle_combo.currentData()
        return d.id if isinstance(d, Bundle) else None

    def _on_windy_change(self) -> None:
        d = self.windy_combo.currentData()
        if d == _WINDY_FETCH:
            self.request_windy_fetch.emit()
            # Snap back to (none) until the fetch completes; the parent will
            # re-populate with the new cached entry.
            self.windy_combo.blockSignals(True)
            self.windy_combo.setCurrentIndex(0)
            self.windy_combo.blockSignals(False)
        else:
            self.selection_changed.emit()

    def _reload(self, combo: QComboBox, items: list) -> None:
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("(none)", userData=None)
        for it in items:
            combo.addItem(it.label, userData=it)
        combo.blockSignals(False)
