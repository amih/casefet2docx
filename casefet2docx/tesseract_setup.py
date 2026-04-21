"""Bundled Tesseract configuration for PyInstaller frozen environment."""

import logging
import os
import sys
from pathlib import Path

logger = logging.getLogger(__name__)


def configure_tesseract():
    """Point pytesseract to bundled Tesseract if running from PyInstaller exe."""
    try:
        import pytesseract
    except ImportError:
        logger.warning("pytesseract not installed")
        return

    if getattr(sys, 'frozen', False):
        # Running from PyInstaller bundle
        bundle_dir = Path(sys._MEIPASS)
        tesseract_exe = bundle_dir / 'tesseract' / 'tesseract.exe'
        tessdata_dir = bundle_dir / 'tesseract' / 'tessdata'

        if tesseract_exe.exists():
            pytesseract.pytesseract.tesseract_cmd = str(tesseract_exe)
            os.environ['TESSDATA_PREFIX'] = str(tessdata_dir)
            logger.info(f"Using bundled Tesseract: {tesseract_exe}")
        else:
            logger.warning("Bundled Tesseract not found, falling back to system Tesseract")
    else:
        # Running from source — use system Tesseract
        logger.debug("Not frozen, using system Tesseract")
