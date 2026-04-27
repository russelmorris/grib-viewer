"""Phase 2 viewer: file-driven GRIB + GPX visualization.

This subpackage adds the read/visualize half of the application that
complements Phase 1's downloader. Modules are organised by responsibility:
- types: in-memory dataclasses for the registries + active selection
- grib_meta: filename + cfgrib metadata extraction
- gpx_io: GPX parsing
- wind_math: true_to_apparent, bsp_from_leg
- interpolation: time/space sampling of GRIB datasets
- instruments: compute_instruments
- library: registries + watchdog file watcher
- raster_render: matplotlib -> PNG for Leaflet imageOverlay
"""
