# Plan: Windows Exe Packaging + Startup GUI for Casefet2Docx

## Context
Casefet2Docx is a standalone Python tool that compiles Israeli legal case documents (PDFs/images) into a formatted Hebrew DOCX. It uses **no external web APIs** — all processing is local (python-docx, PyMuPDF, Pillow, pytesseract). The goal is to distribute it as a single Windows `.exe` with a proper startup window for selecting the input folder.

## Decisions Made
- **Tesseract OCR**: Bundle inside the exe (~30MB extra) for a fully standalone experience
- **Build environment**: Build files prepared here; PyInstaller runs on Windows OR cross-compiled from Ubuntu via Wine+PyInstaller (see section below)
- **Packaging**: PyInstaller `--onefile` — single exe, no installer needed

---

## Changes Overview

### 1. New file: `casefet2docx/gui.py` — Full startup window
Replace the minimal `run_gui()` (bare folder dialog) with a proper tkinter application window:

```
+------------------------------------------+
|  Casefet2Docx - כלי הרכבת נספחים         |
+------------------------------------------+
|  :תיקיית מסמכים                          |
|  [________________________] [עיון...]    |
|                                          |
|  :הגדרות                                 |
|  עמוד התחלה: [4    ]   DPI: [150  ]      |
|  [x] השתמש ב-OCR לסיווג                 |
|  [x] פצל טקסט/תמונות                    |
|                                          |
|  +------------------------------------+  |
|  | (progress / log output)            |  |
|  +------------------------------------+  |
|                                          |
|  [הפעל]                                  |
+------------------------------------------+
```

**Defaults:**
- Starting page: **4** (Israeli legal filings typically have 3 preceding pages: cover page, TOC, and petition/motion)
- DPI: **150** (good balance of quality vs file size for legal submissions)
- OCR: **on** (most case folders contain scanned documents)
- Split text/images: **on** (the common workflow is to produce both documents)

**Key components:**
- `CasefetApp` class with tkinter widgets (RTL labels, folder browse button, spinboxes for page/DPI, OCR checkbox, split checkbox, ScrolledText for progress)
- `LogHandler(logging.Handler)` — routes log messages to the ScrolledText widget via `widget.after()` for thread safety
- Pipeline runs in `threading.Thread` to keep GUI responsive
- GUI mode skips the interactive JSON editor but **always shows the page review GUI** before building (unless user unchecks a "סקירת עמודים" option)
- Success/error shown via messagebox

**Full GUI flow on double-click:**
1. Startup window appears with defaults pre-filled
2. User selects folder, adjusts settings if needed, clicks "הפעל"
3. Pipeline thread: auto-categorizes files via OCR → generates config → classifies pages (text vs image-only)
4. Progress shown in log panel during steps above
5. **Page review GUI opens** (two-panel if split is on, single-panel if off) — user reorders, transfers, removes pages
6. User clicks "אישור" in review GUI
7. Pipeline thread resumes: builds DOCX(s) → progress shown in log panel
8. Success messagebox with output path(s)

### 2. New file: `casefet2docx/tesseract_setup.py` — Bundled Tesseract config
- Detects PyInstaller frozen environment (`sys.frozen` / `sys._MEIPASS`)
- Points `pytesseract.pytesseract.tesseract_cmd` to bundled `tesseract.exe`
- Sets `TESSDATA_PREFIX` for Hebrew language data
- Falls back gracefully if Tesseract is not bundled (user may have it installed system-wide)

### 3. Modify: `casefet2docx/__main__.py`
- Call `configure_tesseract()` at start of `main()`
- Replace `run_gui()` body → `from .gui import CasefetApp; CasefetApp().run()`
- **Refactor `run_pipeline()`**: replace `sys.exit(1)` calls with exceptions (`FileNotFoundError`, `ValueError`) so GUI can catch errors without killing the process
- Replace `print()` calls with `logger.info()` so the GUI LogHandler captures output

### 4. New file: `casefet2docx.spec` — PyInstaller spec (project root)
- `--onefile` mode (single exe, no installer)
- `console=False` (no terminal window)
- Bundle Tesseract binaries + Hebrew tessdata from `bundled_tesseract/` directory
- `hiddenimports` for fitz, PIL, pytesseract, docx (PyMuPDF is notorious for missing imports)
- `excludes` for unused large packages (matplotlib, scipy, pandas)
- `upx=True` for compression

### 5. New file: `build_exe.bat` — Windows build script
```bat
@echo off
echo Building Casefet2Docx.exe...
pip install pyinstaller
pyinstaller casefet2docx.spec --clean --noconfirm
echo Done. Output: dist\Casefet2Docx.exe
pause
```

### 5b. New file: `build_exe_ubuntu.sh` — Cross-build Windows EXE from Ubuntu

Build a Windows `.exe` on Ubuntu without a Windows machine, using Wine and a Windows Python environment.

**Prerequisites (one-time setup):**
```bash
sudo apt install wine64
# Download Windows Python embeddable package or use the installer via Wine:
wine python-3.11.x-amd64.exe /quiet InstallAllUsers=0 PrependPath=1
# Install pip inside Wine Python:
wine python -m ensurepip
wine python -m pip install pyinstaller
wine python -m pip install -r requirements.txt
```

**Build script (`build_exe_ubuntu.sh`):**
```bash
#!/bin/bash
set -e
echo "Cross-building Casefet2Docx.exe from Ubuntu via Wine..."

WINE_PYTHON="wine python"

# Install dependencies inside Wine Python
$WINE_PYTHON -m pip install --quiet -r requirements.txt
$WINE_PYTHON -m pip install --quiet pyinstaller

# Run PyInstaller under Wine — produces a real Windows exe
$WINE_PYTHON -m PyInstaller casefet2docx.spec --clean --noconfirm

echo "Done. Output: dist/Casefet2Docx.exe"
echo "Test: copy to a Windows machine or run via 'wine dist/Casefet2Docx.exe'"
```

**Notes:**
- Wine runs Windows Python, so PyInstaller produces a genuine Windows PE executable — not a Linux binary
- Tesseract Windows binaries still need to be in `bundled_tesseract/` (download from UB Mannheim, no need to install on Ubuntu)
- tkinter may not render in Wine during build, but the built exe works on real Windows
- Test the output exe on actual Windows or via `wine dist/Casefet2Docx.exe` for a quick smoke test

### 6. New file: `requirements-build.txt`
```
pyinstaller>=6.0
```

### 7. Directory: `bundled_tesseract/` (manual setup — download Windows binaries, works from Ubuntu too)
- Download Tesseract Windows build from UB Mannheim
- Extract into `bundled_tesseract/`:
  - `tesseract.exe`
  - Required DLLs
  - `tessdata/heb.traineddata`
  - `tessdata/eng.traineddata`
- Add `bundled_tesseract/` to `.gitignore`

---

## Files Summary

| Action | Path | Purpose |
|--------|------|---------|
| **Create** | `casefet2docx/casefet2docx/gui.py` | Full tkinter GUI with folder picker, settings, progress |
| **Create** | `casefet2docx/casefet2docx/tesseract_setup.py` | Tesseract path config for bundled/frozen mode |
| **Create** | `casefet2docx/casefet2docx/text_classifier.py` | Per-page text detection for image split |
| **Create** | `casefet2docx/casefet2docx/page_review_gui.py` | Intermediate page review/reorder GUI |
| **Create** | `casefet2docx/casefet2docx.spec` | PyInstaller build specification |
| **Create** | `casefet2docx/build_exe.bat` | Windows build convenience script |
| **Create** | `casefet2docx/build_exe_ubuntu.sh` | Cross-build Windows exe from Ubuntu via Wine+PyInstaller |
| **Create** | `casefet2docx/requirements-build.txt` | Build-only dependencies |
| **Modify** | `casefet2docx/casefet2docx/__main__.py` | Refactor run_pipeline + run_gui, add `--split-images` and `--no-gui-review` flags |
| **Modify** | `casefet2docx/casefet2docx/config.py` | Handle `exclude_pages` in file entries |
| **Modify** | `casefet2docx/casefet2docx/converter.py` | `pdf_to_images()` and `get_file_page_count()` respect page exclusions |
| **Modify** | `casefet2docx/casefet2docx/docx_builder.py` | Split DOCX support, page filter in build functions |
| **Modify** | `casefet2docx/casefet2docx/constants.py` | Add `MIN_TEXT_CHARS` threshold |
| **Modify** | `casefet2docx/.gitignore` | Add bundled_tesseract/, dist/, build/ |

---

---

## Feature: Separate DOCX for Text-Free Images

### Design

Split output into two DOCX files: one for pages with text (main document), one for pages without text (images-only document). Classification happens at build time — not persisted in config JSON.

**Text detection logic** (`text_classifier.py`):
1. Extract embedded text via `page.get_text()` (PyMuPDF) — if ≥ threshold chars, page has text (fast path, no OCR)
2. If insufficient embedded text, render page to image and run `pytesseract.image_to_string(img, lang='heb', config='--psm 1')`
3. Page is "text-free" if < `MIN_TEXT_CHARS` (10) non-whitespace chars after both passes

**Threshold**: `MIN_TEXT_CHARS = 10` added to `constants.py`, configurable.

**CLI**: `--split-images` flag (default off). Images DOCX named `*_images.docx` alongside main output.

### Files

| Action | Path | Purpose |
|--------|------|---------|
| **Create** | `casefet2docx/casefet2docx/text_classifier.py` | Per-page text detection (embedded text + OCR fallback) |
| **Modify** | `casefet2docx/casefet2docx/constants.py` | Add `MIN_TEXT_CHARS = 10` |
| **Modify** | `casefet2docx/casefet2docx/docx_builder.py` | Add `build_split_docx()`, page filter support in `_build_content_pages` and `calculate_page_ranges` |
| **Modify** | `casefet2docx/casefet2docx/__main__.py` | Add `--split-images` flag, call `build_split_docx` when set |

### Edge Cases

- All pages have text → no images DOCX created, log message only
- All pages text-free → main DOCX has TOC/separators only, all content in images DOCX
- Appendix empty in one DOCX → omit its separator page
- OCR classification runs regardless of `--no-ocr` flag (that flag controls categorization OCR, not text detection)

### Performance

Embedded text extraction first (instant for real text documents). OCR fallback only for scanned/photo pages.

---

## Feature: Intermediate Page Review Form (tkinter GUI)

### Design

A tkinter window inserted between config generation and DOCX building. User sees top-15% thumbnail of each page, grouped by appendix, and can reorder, remove, or move pages between appendices.

**Data model**: Internal "expanded config" that is page-granular during GUI only — never saved to JSON. After user confirms, collapsed back to file-level config with optional `exclude_pages` per file:

```json
"files": [
  "simple_image.jpg",
  {"file": "multipage.pdf", "exclude_pages": [2, 5]}
]
```

**Thumbnails**: Rendered at 72 DPI, cropped to top 15% of page, scaled to ~200px width.

**Drag-and-drop**: Implemented via tkinter bind events (`<ButtonPress-1>`, `<B1-Motion>`, `<ButtonRelease-1>`) — no native DnD in tkinter.

**Pipeline integration**: Runs when not in `--auto` mode. `--no-gui-review` flag to fall back to old JSON editing flow.

**Two-panel layout** when `--split-images` is active — left panel is the main (text) document, right panel is the images-only document. Pages can be transferred between the two documents via drag-and-drop or a transfer button. Both panels support full reordering.

```
+---------------------------+---------------------------+
|  מסמך ראשי (טקסט)         |  מסמך תמונות (ללא טקסט)    |
+---------------------------+---------------------------+
|  נספח א — רשימת הפוליסה   |  [thumb_img1] [thumb_img2]|
|  [thumb1] [thumb2] [th3]  |  [thumb_img3]             |
|                           |                           |
|  נספח ב — תעודת זהות      |  (drag to reorder)        |
|  [thumb5] [thumb6]        |                           |
|                           |                           |
|  (drag to reorder/move)   |                           |
|                           |                           |
|  ← → drag between panels to transfer pages            |
|                                                        |
|  [אישור]  [ביטול]                                       |
+--------------------------------------------------------+
```

**Single-panel layout** when `--split-images` is not active — standard single-document review as before:

```
+--------------------------------------------------+
|  סקירת עמודים - Casefet2Docx                     |
+--------------------------------------------------+
|  נספח א — רשימת הפוליסה                          |
|  [thumb1] [thumb2] [thumb3] [thumb4]             |
|                                                  |
|  נספח ב — תעודת זהות                             |
|  [thumb5] [thumb6]                               |
|                                                  |
|  (scrollable, drag to reorder/move)              |
|                                                  |
|  [אישור]  [ביטול]                                 |
+--------------------------------------------------+
```

**Two-panel behavior:**
- Text classification runs before the GUI opens, pre-assigning each page to the text or images document
- Left panel: main document pages grouped by appendix (same as single-panel mode)
- Right panel: image-only pages in a flat list (no appendix grouping — they go into a single images DOCX)
- Drag a page from left→right to move it to the images document; drag right→left to move it back to a specific appendix
- Right panel supports full drag-and-drop reordering — user controls page order in the images DOCX
- Transfer can also be done via right-click context menu ("העבר למסמך תמונות" / "העבר למסמך ראשי")
- Pages transferred to the images document are visually dimmed in their original appendix position (ghost) until confirmed
- On confirm, the final page assignments and orderings for both documents are passed to the build step

### Files

| Action | Path | Purpose |
|--------|------|---------|
| **Create** | `casefet2docx/casefet2docx/page_review_gui.py` | Tkinter GUI: thumbnails, drag-and-drop, reorder/remove |
| **Modify** | `casefet2docx/casefet2docx/config.py` | `resolve_files()` handles dict entries with `exclude_pages`; add `normalize_file_entry()` |
| **Modify** | `casefet2docx/casefet2docx/converter.py` | `pdf_to_images()` gains `exclude_pages` param; `get_file_page_count()` respects exclusions |
| **Modify** | `casefet2docx/casefet2docx/docx_builder.py` | `_build_content_pages()` and `calculate_page_ranges()` respect `exclude_pages` |
| **Modify** | `casefet2docx/casefet2docx/__main__.py` | Insert review step between config and build; add `--no-gui-review` flag |

### Edge Cases

- Large folders (100+ multi-page PDFs): all thumbnails generated upfront at 72 DPI to keep memory reasonable
- User removes all pages from an appendix → appendix removed from config
- User cancels → pipeline aborts
- tkinter unavailable (headless) → fall back to JSON editing

### Integration with Text-Free Split

If both `--split-images` and GUI review are active, text classification runs before the GUI, pre-assigning pages to the text or images panel. The two-panel review GUI opens, allowing the user to override classification by dragging pages between panels, reorder pages in both documents, and remove pages from either. On confirm, both documents are built with the user's final assignments and orderings.

---

## Running the GUI on Ubuntu

The GUI works natively on Ubuntu — no Wine needed. Install tkinter if missing:

```bash
sudo apt install python3-tk
```

Then run:

```bash
python -m casefet2docx --gui
```

Same GUI, same flow. The only difference is font rendering: David font may not be available on Ubuntu, so it falls back to Arial. For Hebrew tessdata on Ubuntu, install via `sudo apt install tesseract-ocr-heb`.

---

## Known Risks & Mitigations

1. **PyMuPDF hidden imports** — fitz has complex native bindings PyInstaller may miss. Use `--collect-all pymupdf` if standard hiddenimports fail.
2. **Antivirus false positives** — `--onefile` exes from PyInstaller are frequently flagged. Code-signing or submitting to Microsoft for review can help.
3. **Startup delay** — `--onefile` extracts to a temp dir on each launch (~5-15 sec). The tkinter window appears quickly once Python is extracted, acting as a natural "splash."
4. **Hebrew font rendering** — tkinter uses system fonts. Use "David" font on Hebrew Windows, fall back to "Arial." On Ubuntu, falls back to Arial or system default.

---

## Verification Plan

1. **CLI mode**: `python -m casefet2docx /path/to/folder --auto` — confirm still works unchanged
2. **GUI mode from source**: `python -m casefet2docx --gui` — confirm window appears, folder browse works, pipeline runs with progress output, Hebrew renders correctly
3. **Windows build**: Run `build_exe.bat` on Windows, test `dist/Casefet2Docx.exe` on a clean machine (no Python, no Tesseract)
4. **OCR verification**: Confirm OCR works with bundled Tesseract inside the exe
5. **Image split**: `python -m casefet2docx /path/to/folder --auto --split-images` — confirm two DOCX files produced, text-free pages in `*_images.docx`, text pages in main DOCX
6. **Page review GUI (single-panel)**: `python -m casefet2docx /path/to/folder` (no `--auto`, no `--split-images`) — confirm review window appears after config, thumbnails show top 15%, drag reorder works, removed pages excluded from output
7. **Page review GUI (two-panel)**: `python -m casefet2docx /path/to/folder --split-images` (no `--auto`) — confirm two-panel layout, pages pre-classified into text/images panels, drag pages between panels, reorder pages in both panels, removed pages excluded
8. **Cross-panel transfer**: Move a text page to images panel and vice versa — confirm final DOCX output reflects the transfer
9. **Images document reorder**: Reorder pages in the images panel — confirm `*_images.docx` respects the user-defined order
10. **Ubuntu cross-build**: Run `build_exe_ubuntu.sh` — confirm Wine+PyInstaller produces a working Windows exe

---

## Next Step
**Refine this plan using Ultraplan on Claude Code Web** — review the GUI design, confirm the Tesseract bundling approach, and finalize implementation details before coding.
