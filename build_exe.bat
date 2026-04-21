@echo off
echo ============================================
echo  Casefet2Docx — Windows Build Script
echo ============================================
echo.

:: Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found. Install Python 3.11 and check "Add to PATH"
    echo Download: https://python.org/downloads/release/python-3119/
    pause
    exit /b 1
)

:: Show Python version
echo Python version:
python --version
echo.
echo NOTE: Python 3.11 is recommended. Python 3.14 may have compatibility issues.
echo.

:: Install dependencies
echo [1/4] Installing Python dependencies...
python -m pip install --quiet -r requirements.txt
python -m pip install --quiet pyinstaller

:: Bundle Tesseract if not already done
if not exist "bundled_tesseract\tesseract.exe" (
    echo [2/4] Bundling Tesseract OCR...

    :: Try common install locations
    set "TESS_DIR="
    if exist "C:\Program Files\Tesseract-OCR\tesseract.exe" (
        set "TESS_DIR=C:\Program Files\Tesseract-OCR"
    )
    if exist "C:\Program Files (x86)\Tesseract-OCR\tesseract.exe" (
        set "TESS_DIR=C:\Program Files (x86)\Tesseract-OCR"
    )

    if defined TESS_DIR (
        echo Found Tesseract at: %TESS_DIR%
        mkdir bundled_tesseract\tessdata 2>nul
        copy "%TESS_DIR%\tesseract.exe" bundled_tesseract\ >nul
        copy "%TESS_DIR%\*.dll" bundled_tesseract\ >nul 2>nul

        :: Copy Hebrew and English tessdata
        if exist "%TESS_DIR%\tessdata\heb.traineddata" (
            copy "%TESS_DIR%\tessdata\heb.traineddata" bundled_tesseract\tessdata\ >nul
        ) else (
            echo WARNING: Hebrew tessdata not found. Install Tesseract with Hebrew language.
        )
        if exist "%TESS_DIR%\tessdata\eng.traineddata" (
            copy "%TESS_DIR%\tessdata\eng.traineddata" bundled_tesseract\tessdata\ >nul
        )
        echo Tesseract bundled successfully.
    ) else (
        echo WARNING: Tesseract OCR not found.
        echo Install from: https://github.com/UB-Mannheim/tesseract
        echo Make sure to check "Hebrew" language during installation.
        echo.
        echo Building without OCR support...
    )
) else (
    echo [2/4] Tesseract already bundled.
)

:: Remove OpenSSL exclusion filter from spec if on real Windows
:: (The filter was added for Wine compatibility — not needed on real Windows)

:: Build
echo [3/4] Building exe with PyInstaller...
python -m PyInstaller casefet2docx.spec --clean --noconfirm

if errorlevel 1 (
    echo.
    echo ERROR: Build failed. Check the output above for details.
    pause
    exit /b 1
)

echo.
echo ============================================
echo [4/4] Done!
echo.
echo Output: dist\Casefet2Docx.exe
for %%A in (dist\Casefet2Docx.exe) do echo Size: %%~zA bytes
echo.
if exist "bundled_tesseract\tesseract.exe" (
    echo Bundled: Python + tkinter + PyMuPDF + Pillow + python-docx + Tesseract OCR
) else (
    echo Bundled: Python + tkinter + PyMuPDF + Pillow + python-docx (no OCR)
)
echo.
echo No installation needed on target machine.
echo ============================================
pause
