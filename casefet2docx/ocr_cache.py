"""Process-wide cache of per-page OCR text, keyed by (canonical_path, page_idx).

Categorization OCRs every page of multi-page PDFs to assign categories;
the dedup pass later OCRs the same pages to detect re-scans. Both consult
this cache so each (file, page) is OCR'd at most once per process.
"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

_cache: dict[tuple[str, int], str] = {}


def _key(file_path: str, page_idx: int) -> tuple[str, int]:
    return (str(Path(file_path).resolve()), page_idx)


def ocr_page(file_path: str, page_idx: int, *, img=None, dpi: int = 150) -> str:
    """Return OCR text for a single page, OCRing only if not cached.

    If ``img`` is provided, it is OCR'd directly (no re-render). Otherwise
    the file is opened and the page rendered at ``dpi``. PDFs with embedded
    text return that text instead of OCR'ing.

    Returns '' on any failure or if pytesseract is unavailable.
    """
    key = _key(file_path, page_idx)
    cached = _cache.get(key)
    if cached is not None:
        return cached

    text = _ocr(file_path, page_idx, img=img, dpi=dpi)
    _cache[key] = text
    return text


def _ocr(file_path: str, page_idx: int, *, img, dpi: int) -> str:
    try:
        import pytesseract
    except ImportError:
        return ''

    if img is None:
        img = _render_pdf_page(file_path, page_idx, dpi)
        # _render_pdf_page returns either a PIL Image or a string of embedded
        # text (when the PDF has a real text layer — no OCR needed).
        if isinstance(img, str):
            return img
        if img is None:
            return ''

    try:
        return pytesseract.image_to_string(
            img, lang='heb', config='--oem 1 --psm 3'
        ).strip()
    except Exception as e:
        logger.warning(f'OCR failed for {file_path}[{page_idx}]: {e}')
        return ''


def _render_pdf_page(file_path: str, page_idx: int, dpi: int):
    """Return embedded text (str) if the page has a text layer, else a
    rendered PIL Image, else None on failure."""
    try:
        import fitz
    except ImportError:
        return None
    try:
        doc = fitz.open(file_path)
        if page_idx >= doc.page_count:
            doc.close()
            return None
        page = doc[page_idx]
        text = page.get_text()
        if len(text.strip()) > 20:
            doc.close()
            return text
        mat = fitz.Matrix(dpi / 72, dpi / 72)
        pix = page.get_pixmap(matrix=mat)
        from PIL import Image
        img = Image.frombytes('RGB', [pix.width, pix.height], pix.samples)
        doc.close()
        return img
    except Exception as e:
        logger.warning(f'render failed for {file_path}[{page_idx}]: {e}')
        return None


def clear():
    _cache.clear()
