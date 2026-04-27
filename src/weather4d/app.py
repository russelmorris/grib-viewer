"""QApplication entry."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication

from .ui.main_window import MainWindow


def main(argv: list[str]) -> int:
    app = QApplication(argv)
    app.setApplicationName("weather4d")
    win = MainWindow()
    win.resize(1280, 800)
    win.show()
    return app.exec()
