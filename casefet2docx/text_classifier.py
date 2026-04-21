"""Per-page text detection — classify pages as text or image-only."""

import logging
import re
from pathlib import Path
from PIL import Image

from .constants import MIN_TEXT_CHARS, DEFAULT_DPI

_HEB_WORD_RE = re.compile(r'[\u0590-\u05FF]{2,}')
_ENG_WORD_RE = re.compile(r'[A-Za-z]{3,}')


def _word_char_count(text: str) -> int:
    """Count letters inside Hebrew (≥2 letters) or English (≥3 letters) words.
    Short fragments and isolated symbols are ignored so OCR noise doesn't
    register as text."""
    heb = sum(len(w) for w in _HEB_WORD_RE.findall(text))
    eng = sum(len(w) for w in _ENG_WORD_RE.findall(text))
    return heb + eng

logger = logging.getLogger(__name__)


def page_has_text(img: Image.Image = None, pdf_page=None) -> bool:
    """Determine if a page contains meaningful text.

    Args:
        img: PIL Image of the page (for OCR fallback).
        pdf_page: fitz page object (for embedded text extraction).

    Returns True if the page has >= MIN_TEXT_CHARS non-whitespace characters.
    """
    # Fast path: extract embedded text from PDF page
    if pdf_page is not None:
        text = pdf_page.get_text().strip()
        if len(text) >= MIN_TEXT_CHARS:
            return True

    # OCR fallback. Noisy photos of cars etc. produce garbled OCR output;
    # binarizing at a fixed threshold and counting only characters inside
    # real word-shaped runs filters that noise out while still catching
    # faint Hebrew forms.
    if img is not None:
        try:
            import pytesseract
            gray = img.convert('L') if img.mode != 'L' else img
            binary = gray.point(lambda x: 0 if x < 140 else 255, '1')
            text = pytesseract.image_to_string(
                binary, lang='heb+eng', config='--oem 1 --psm 3',
            )
            if _word_char_count(text) >= MIN_TEXT_CHARS:
                return True
        except Exception as e:
            logger.warning(f"OCR text detection failed: {e}")

    return False


def classify_file_pages(file_path: str, dpi: int = DEFAULT_DPI) -> list[bool]:
    """Classify each page of a file as text (True) or image-only (False).

    Returns a list of booleans, one per page.
    """
    ext = Path(file_path).suffix.lower()

    if ext == '.pdf':
        return _classify_pdf_pages(file_path, dpi)
    if ext == '.eml':
        return _classify_eml(file_path, dpi)
    if ext in ('.html', '.htm'):
        return _classify_html(file_path, dpi)
    return [_classify_single_image(file_path)]


def _classify_eml(eml_path: str, dpi: int) -> list[bool]:
    """Classify an email's rendered pages: body pages are text; attachment
    pages are classified via the same pipeline as top-level files."""
    from .email_converter import (
        parse_eml, render_email_body, processable_attachments,
    )
    name = Path(eml_path).name
    try:
        parsed = parse_eml(eml_path)
    except Exception as e:
        logger.error(f"Failed to parse {eml_path} for classification: {e}")
        return [True]

    body_imgs = render_email_body(parsed, dpi=dpi)
    body_count = len(body_imgs)
    atts = processable_attachments(parsed, eml_path)
    logger.info(f'מסווג דוא״ל {name} ({body_count} עמודי גוף, '
                f'{len(atts)} מצורפים)')
    results = [True] * body_count

    for att in atts:
        try:
            results.extend(classify_file_pages(str(att), dpi))
        except Exception as e:
            logger.warning(f"Classify attachment {att.name} failed: {e}")
            results.append(True)
    return results


def _classify_html(html_path: str, dpi: int) -> list[bool]:
    """HTML pages are treated as text."""
    from .converter import file_to_images
    try:
        imgs = file_to_images(html_path, dpi=dpi)
        return [True] * max(len(imgs), 1)
    except Exception as e:
        logger.warning(f"Classify HTML {html_path} failed: {e}")
        return [True]


def _classify_pdf_pages(pdf_path: str, dpi: int) -> list[bool]:
    """Classify each page of a PDF."""
    import fitz

    name = Path(pdf_path).name
    results = []
    try:
        doc = fitz.open(pdf_path)
        total = doc.page_count
        logger.info(f'מסווג {name} ({total} עמודים)...')
        for page_num in range(total):
            page = doc[page_num]

            # Try embedded text first
            text = page.get_text().strip()
            if len(text) >= MIN_TEXT_CHARS:
                results.append(True)
                logger.info(f'  עמוד {page_num + 1}/{total} — טקסט (מוטבע)')
                continue

            # Render to image for OCR
            try:
                mat = fitz.Matrix(dpi / 72, dpi / 72)
                pix = page.get_pixmap(matrix=mat)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                has_text = page_has_text(img=img)
                results.append(has_text)
                label = 'טקסט (OCR)' if has_text else 'תמונה'
                logger.info(f'  עמוד {page_num + 1}/{total} — {label}')
            except Exception as e:
                logger.warning(f"Failed to classify page {page_num + 1} of {pdf_path}: {e}")
                results.append(True)  # Assume text on failure

        doc.close()
    except Exception as e:
        logger.error(f"Failed to open {pdf_path} for classification: {e}")
        from .report import get_report
        report = get_report()
        if report:
            report.add_skipped(pdf_path, f"Classification failed, assumed text: {e}")
        results.append(True)

    return results


def _classify_single_image(image_path: str) -> bool:
    """Classify a single image file."""
    name = Path(image_path).name
    logger.info(f'מסווג {name}...')
    try:
        img = Image.open(image_path)
        if img.mode != 'RGB':
            img = img.convert('RGB')
        has_text = page_has_text(img=img)
        label = 'טקסט' if has_text else 'תמונה'
        logger.info(f'  {name} — {label}')
        return has_text
    except Exception as e:
        logger.warning(f"Failed to classify image {image_path}: {e}")
        from .report import get_report
        report = get_report()
        if report:
            report.add_skipped(image_path, f"Image classification failed, assumed text: {e}")
        return True  # Assume text on failure
