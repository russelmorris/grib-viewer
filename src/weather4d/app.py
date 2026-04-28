"""QApplication entry."""

from __future__ import annotations

import logging

from PySide6.QtWidgets import QApplication

from .ui.main_window import MainWindow


def main(argv: list[str]) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    app = QApplication(argv)
    app.setApplicationName("weather4d")
    win = MainWindow()
    # Chart needs ~700 px tall + map ~400 px; window must fit both without
    # forced scrolling on typical desktops.
    win.resize(1440, 1100)
    win.show()
    return app.exec()
