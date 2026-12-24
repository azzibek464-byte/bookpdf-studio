# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for BookPDF Studio (Windows 10 standalone bundle)."""

from pathlib import Path

block_cipher = None
project_root = Path(SPECPATH).resolve()

datas = [
    (str(project_root / "fonts"), "fonts"),
]

hiddenimports = [
    "typst",
    "pymupdf",
    "fitz",
    "lxml.etree",
    "lxml._elementpath",
    "bs4",
    "ebooklib",
    "ebooklib.epub",
    "docx",
    "mobi",
    "striprtf",
    "striprtf.striprtf",
    "odf",
    "odf.opendocument",
    "odf.text",
    "odf.meta",
    "odf.teletype",
    "PIL",
]

a = Analysis(
    ["main.py"],
    pathex=[str(project_root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="BookPDFStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="BookPDFStudio",
)
