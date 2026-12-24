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

    # Optional CLI arguments: open 1 book, a .bookproj, or merge multiple files dropped onto exe/bat
    cli_files = [
        str(Path(arg).resolve())
        for arg in sys.argv[1:]
        if Path(arg).exists() and Path(arg).is_file()
    ]
    if cli_files:
        win.open_book_files(cli_files)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
