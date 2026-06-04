# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Casefet2Docx — single Windows exe with bundled Tesseract."""

import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules, collect_data_files

block_cipher = None

# Tesseract binaries (must be placed in bundled_tesseract/ before building)
tesseract_binaries = []
tesseract_dir = Path('bundled_tesseract')
if tesseract_dir.exists():
    for f in tesseract_dir.rglob('*'):
        if f.is_file():
            dest = str(Path('tesseract') / f.relative_to(tesseract_dir).parent)
            tesseract_binaries.append((str(f), dest))

# Collect all data/binaries for packages that have complex native dependencies
pymupdf_datas, pymupdf_binaries, pymupdf_hiddenimports = collect_all('pymupdf')
pillow_datas, pillow_binaries, pillow_hiddenimports = collect_all('PIL')
docx_datas, docx_binaries, docx_hiddenimports = collect_all('docx')
lxml_datas, lxml_binaries, lxml_hiddenimports = collect_all('lxml')

all_datas = pymupdf_datas + pillow_datas + docx_datas + lxml_datas
all_binaries = tesseract_binaries + pymupdf_binaries + pillow_binaries + docx_binaries + lxml_binaries

all_hiddenimports = (
    pymupdf_hiddenimports + pillow_hiddenimports + docx_hiddenimports + lxml_hiddenimports + [
        # PyMuPDF
        'fitz',
        'fitz.fitz',
        'pymupdf',
        # Pillow image format plugins
        'PIL',
        'PIL.Image',
        'PIL.ImageDraw',
        'PIL.ImageFont',
        'PIL.JpegImagePlugin',
        'PIL.PngImagePlugin',
        'PIL.TiffImagePlugin',
        'PIL.BmpImagePlugin',
        'PIL.GifImagePlugin',
        # python-docx + lxml
        'docx',
        'docx.opc',
        'docx.oxml',
        'lxml',
        'lxml.etree',
        'lxml._elementpath',
        # pytesseract
        'pytesseract',
        # imagehash + numpy (perceptual-hash dedup)
        'imagehash',
        'numpy',
        # tkinter
        'tkinter',
        'tkinter.ttk',
        'tkinter.filedialog',
        'tkinter.messagebox',
        'tkinter.scrolledtext',
        'tkinter.font',
        '_tkinter',
        # stdlib used by the app
        'json',
        'logging',
        'threading',
        'pathlib',
        'io',
        're',
        'glob',
        'datetime',
        # VC++ runtime auto-install (download + registry + elevation)
        'urllib',
        'urllib.request',
        'ssl',
        'ctypes',
        'ctypes.wintypes',
        'winreg',
        'tempfile',
    ]
)

a = Analysis(
    ['casefet2docx_entry.py'],
    pathex=['.'],
    binaries=all_binaries,
    datas=all_datas,
    hiddenimports=all_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'scipy', 'pandas', 'numpy.testing', 'IPython', 'jupyter'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='Casefet2Docx',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
