"""Clean, warm editorial stylesheet for BookPDF Studio (PySide6)."""

APP_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #F6F5F1;
    color: #1F242B;
    font-family: "Segoe UI", "PT Sans", "Liberation Sans", sans-serif;
    font-size: 13px;
}

QTabWidget::pane {
    border: 1px solid #DCD9D0;
    background: #FFFFFF;
    border-radius: 6px;
    top: -1px;
}

QTabBar::tab {
    background: #EAE7DF;
    color: #3B424D;
    border: 1px solid #DCD9D0;
    border-bottom: none;
    padding: 9px 18px;
    margin-right: 3px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-weight: 500;
}

QTabBar::tab:selected {
    background: #FFFFFF;
    color: #1D3557;
    font-weight: 700;
    border-bottom: 2px solid #FFFFFF;
}

QTabBar::tab:hover:!selected {
    background: #F1EFE9;
}

QGroupBox {
    background-color: #FFFFFF;
    border: 1px solid #E2DFD7;
    border-radius: 7px;
    margin-top: 12px;
    padding: 12px 12px 10px 12px;
    font-weight: 600;
    color: #1D3557;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
    background-color: #FFFFFF;
}

QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background-color: #FFFFFF;
    border: 1px solid #CFCBC0;
    border-radius: 5px;
    padding: 5px 8px;
    color: #1F242B;
    selection-background-color: #1D3557;
    selection-color: #FFFFFF;
}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 1.5px solid #1D3557;
}

QPushButton {
    background-color: #F0EEE8;
    color: #1F242B;
    border: 1px solid #CFCBC0;
    border-radius: 5px;
    padding: 6px 14px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #E5E1D8;
    border-color: #B5AFA2;
}

QPushButton:pressed {
    background-color: #D8D3C8;
}

QPushButton:disabled {
    background-color: #F3F2EE;
    color: #9A9FA6;
    border-color: #E2DFD7;
}

QPushButton[primary="true"] {
    background-color: #1D3557;
    color: #FFFFFF;
    border: 1px solid #152740;
    font-weight: 600;
    padding: 8px 18px;
}

QPushButton[primary="true"]:hover {
    background-color: #264673;
}

QPushButton[primary="true"]:pressed {
    background-color: #152740;
}

QPushButton[accent="true"] {
    background-color: #2A6F4E;
    color: #FFFFFF;
    border: 1px solid #1F553B;
    font-weight: 600;
    padding: 9px 18px;
}

QPushButton[accent="true"]:hover {
    background-color: #348760;
}

QListWidget {
    background-color: #FFFFFF;
    border: 1px solid #DCD9D0;
    border-radius: 5px;
    padding: 4px;
}

QListWidget::item {
    padding: 5px 6px;
    border-radius: 4px;
}

QListWidget::item:selected {
    background-color: #E3ECF7;
    color: #1D3557;
}

QScrollArea {
    border: none;
    background-color: transparent;
}

QStatusBar {
    background-color: #EAE7DF;
    color: #3B424D;
    border-top: 1px solid #DCD9D0;
}

QProgressBar {
    border: 1px solid #CFCBC0;
    border-radius: 4px;
    background-color: #FFFFFF;
    text-align: center;
    height: 16px;
}

QProgressBar::chunk {
    background-color: #1D3557;
    border-radius: 3px;
}

QFrame#DropZone {
    background-color: #F9F8F4;
    border: 2px dashed #9EB0C7;
    border-radius: 10px;
}

QFrame#DropZone[dragActive="true"] {
    background-color: #EBF2FA;
    border: 2px dashed #1D3557;
}

QLabel#WarnBanner {
    background-color: #FFF7E0;
    border: 1px solid #E8C76A;
    border-radius: 6px;
    padding: 8px 10px;
    color: #6B4E00;
}

QLabel#InfoBanner {
    background-color: #EAF3FF;
    border: 1px solid #B5D0F2;
    border-radius: 6px;
    padding: 8px 10px;
    color: #173A63;
}

QLabel#OkBanner {
    background-color: #E8F6EE;
    border: 1px solid #A4D9BA;
    border-radius: 6px;
    padding: 8px 10px;
    color: #1B5E3A;
}
"""
