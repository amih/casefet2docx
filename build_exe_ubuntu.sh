#!/bin/bash
set -e

WINE_PYTHON_DIR="$HOME/.wine/drive_c/Python311"
WINE_PYTHON="wine $WINE_PYTHON_DIR/python.exe"

# python-build-standalone — full Python with tkinter, no installer needed
STANDALONE_URL="https://github.com/astral-sh/python-build-standalone/releases/download/20260414/cpython-3.11.15%2B20260414-x86_64-pc-windows-msvc-install_only.tar.gz"
STANDALONE_FILE="cpython-standalone-win64.tar.gz"

GET_PIP_URL="https://bootstrap.pypa.io/get-pip.py"

# Tesseract — extract from NSIS installer using 7z (no Wine needed)
TESSERACT_ZIP_URL="https://github.com/UB-Mannheim/tesseract/releases/download/v5.4.0.20240606/tesseract-ocr-w64-setup-5.4.0.20240606.exe"
TESSDATA_HEB_URL="https://github.com/tesseract-ocr/tessdata_best/raw/main/heb.traineddata"
TESSDATA_ENG_URL="https://github.com/tesseract-ocr/tessdata_best/raw/main/eng.traineddata"

export WINEDEBUG=-all

echo "Cross-building Casefet2Docx.exe from Ubuntu via Wine..."

# ── Step 1: Install Python in Wine ──
if [ ! -f "$WINE_PYTHON_DIR/python.exe" ]; then
    echo ""
    echo "=== Installing Python (python-build-standalone) ==="

    if [ ! -f "$STANDALONE_FILE" ]; then
        echo "Downloading..."
        curl -L "$STANDALONE_URL" -o "$STANDALONE_FILE"
    fi

    echo "Extracting..."
    tar xzf "$STANDALONE_FILE" -C "$HOME/.wine/drive_c/"
    mv "$HOME/.wine/drive_c/python" "$WINE_PYTHON_DIR"

    # Install pip
    echo "Installing pip..."
    if [ ! -f "get-pip.py" ]; then
        curl -sL "$GET_PIP_URL" -o get-pip.py
    fi
    $WINE_PYTHON get-pip.py --quiet 2>&1

    # Verify
    $WINE_PYTHON --version 2>&1
    $WINE_PYTHON -c "import tkinter; print('tkinter OK')" 2>&1
    echo "Python installed at $WINE_PYTHON_DIR"
else
    echo "Python already installed at $WINE_PYTHON_DIR"
fi

# ── Step 2: Bundle Tesseract OCR (extract from NSIS exe using 7z) ──
if [ ! -d "bundled_tesseract" ] || [ ! -f "bundled_tesseract/tesseract.exe" ]; then
    echo ""
    echo "=== Setting up Tesseract OCR ==="

    # Install 7z if needed (to extract NSIS installer without running it)
    if ! command -v 7z &>/dev/null; then
        echo "Installing p7zip..."
        sudo apt-get install -y p7zip-full >/dev/null 2>&1
    fi

    TESS_INSTALLER="tesseract-ocr-w64-setup-5.5.0.20241111.exe"
    if [ ! -f "$TESS_INSTALLER" ]; then
        echo "Downloading Tesseract installer..."
        curl -L "$TESSERACT_ZIP_URL" -o "$TESS_INSTALLER"
    fi

    echo "Extracting Tesseract binaries with 7z (no Wine needed)..."
    TMP_TESS=$(mktemp -d)
    7z x -o"$TMP_TESS" "$TESS_INSTALLER" -y >/dev/null 2>&1

    rm -rf bundled_tesseract
    mkdir -p bundled_tesseract/tessdata

    # Copy tesseract.exe and DLLs from the extracted installer
    cp "$TMP_TESS"/tesseract.exe bundled_tesseract/ 2>/dev/null || \
    cp "$TMP_TESS"/'$INSTDIR'/tesseract.exe bundled_tesseract/ 2>/dev/null || \
    find "$TMP_TESS" -name "tesseract.exe" -exec cp {} bundled_tesseract/ \;

    # Copy all DLLs alongside tesseract.exe
    TESS_DIR=$(dirname "$(find "$TMP_TESS" -name "tesseract.exe" -print -quit)")
    if [ -n "$TESS_DIR" ] && [ -d "$TESS_DIR" ]; then
        cp "$TESS_DIR"/*.dll bundled_tesseract/ 2>/dev/null || true
    fi

    rm -rf "$TMP_TESS"

    # Download best-quality tessdata
    echo "Downloading Hebrew tessdata (best)..."
    curl -sL "$TESSDATA_HEB_URL" -o bundled_tesseract/tessdata/heb.traineddata

    echo "Downloading English tessdata (best)..."
    curl -sL "$TESSDATA_ENG_URL" -o bundled_tesseract/tessdata/eng.traineddata

    if [ -f "bundled_tesseract/tesseract.exe" ]; then
        echo "Tesseract bundled: $(ls bundled_tesseract/ | tr '\n' ' ')"
    else
        echo "WARNING: Could not extract tesseract.exe. OCR will not be bundled."
        echo "Contents found: $(find bundled_tesseract/ -type f | head -10)"
    fi
else
    echo "Tesseract already bundled in bundled_tesseract/"
fi

# ── Step 3: Install project dependencies + PyInstaller ──
echo ""
echo "=== Installing dependencies ==="
$WINE_PYTHON -m pip install --upgrade pip --quiet
$WINE_PYTHON -m pip install --quiet -r requirements.txt
$WINE_PYTHON -m pip install --quiet pyinstaller

# ── Step 4: Build ──
echo ""
echo "=== Building exe ==="
$WINE_PYTHON -m PyInstaller casefet2docx.spec --clean --noconfirm

echo ""
echo "============================================"
echo "Done. Output: dist/Casefet2Docx.exe"
SIZE=$(du -sh dist/Casefet2Docx.exe 2>/dev/null | cut -f1)
echo "Size: $SIZE"
echo ""
echo "Bundled inside the exe:"
echo "  - Python 3.11 runtime + tkinter"
echo "  - PyMuPDF, Pillow, python-docx, lxml"
if [ -f "bundled_tesseract/tesseract.exe" ]; then
    echo "  - Tesseract OCR 5.4.0 (heb + eng)"
else
    echo "  - Tesseract OCR: NOT BUNDLED"
fi
echo ""
echo "No installation needed on target Windows machine."
echo "Test: wine dist/Casefet2Docx.exe"
echo "============================================"
