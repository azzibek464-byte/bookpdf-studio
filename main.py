"""BookPDF Studio — desktop application entry point."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app.main_window import MainWindow


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("BookPDF Studio")
    app.setOrganizationName("BookPDF Studio")

    win = MainWindow()
    win.show()

    # Optional CLI argument: open a book directly (e.g., drag onto run.bat / .exe)
    if len(sys.argv) > 1:
        candidate = Path(sys.argv[1])
        if candidate.exists() and candidate.is_file():
            win.open_book_file(str(candidate.resolve()))

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
