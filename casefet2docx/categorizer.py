"""OCR + filename analysis for auto-categorizing documents into appendix groups."""

import logging
from pathlib import Path

from .constants import LEGAL_CATEGORIES, SUPPORTED_EXTENSIONS

logger = logging.getLogger(__name__)


def ocr_first_page(file_path: str, dpi: int = 150) -> str:
    """OCR the first page of a PDF or image file. Returns extracted text."""
    try:
        import pytesseract
    except ImportError:
        logger.warning("pytesseract not installed, skipping OCR")
        return ''

    ext = Path(file_path).suffix.lower()
    try:
        if ext == '.pdf':
            import fitz
            doc = fitz.open(file_path)
            if doc.page_count == 0:
                doc.close()
                return ''
            page = doc[0]
            # Try extracting embedded text first
            text = page.get_text()
            if len(text.strip()) > 20:
                doc.close()
                return text
            # Fall back to OCR
            mat = fitz.Matrix(dpi / 72, dpi / 72)
            pix = page.get_pixmap(matrix=mat)
            from PIL import Image
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            doc.close()
        else:
            from PIL import Image
            img = Image.open(file_path)
            if img.mode != 'RGB':
                img = img.convert('RGB')

        text = pytesseract.image_to_string(img, lang='heb', config='--psm 1')
        return text.strip()
    except Exception as e:
        logger.warning(f"OCR failed for {file_path}: {e}")
        return ''


def extract_title_from_filename(filename: str) -> tuple[int, str]:
    """Parse filename to extract sort number and Hebrew description.

    Pattern: NUMBER_HEBREW_DESCRIPTION_DD_MM_YYYYHASH.ext
    Returns (sort_number, description)
    """
    import re
    base = Path(filename).stem

    # Try to match the standard pattern
    match = re.match(r'^(\d+)_(.+?)_(\d{2}_\d{2}_\d{4})', base)
    if match:
        number = int(match.group(1))
        description = match.group(2).replace('_', ' ')
        return number, description

    # Fallback: split on first underscore
    parts = base.split('_', 1)
    if parts[0].isdigit():
        return int(parts[0]), parts[1].replace('_', ' ') if len(parts) > 1 else base
    return 0, base.replace('_', ' ')


def categorize_file(file_path: str, filename_desc: str, ocr_text: str) -> str | None:
    """Match a file to a legal category. Returns category title or None."""
    filename_lower = filename_desc.lower()

    best_match = None
    best_score = 0

    for cat in LEGAL_CATEGORIES:
        score = 0

        # Check filename keywords
        for kw in cat['filename_keywords']:
            if kw in filename_desc or kw.replace('_', ' ') in filename_desc:
                score += 3

        # Check OCR keywords
        if ocr_text:
            for kw in cat['ocr_keywords']:
                if kw in ocr_text:
                    score += 2

        if score > best_score:
            best_score = score
            best_match = cat['title']

    return best_match if best_score >= 2 else None


def auto_categorize_folder(folder_path: str, use_ocr: bool = True) -> list[dict]:
    """Scan folder and auto-categorize files into appendix groups.

    Returns list of appendix dicts: [{"title": ..., "files": [...]}, ...]
    """
    from .constants import HEBREW_LETTERS

    folder = Path(folder_path)
    files = sorted(
        [f for f in folder.iterdir() if f.suffix.lower() in SUPPORTED_EXTENSIONS],
        key=lambda f: extract_title_from_filename(f.name)[0]
    )

    if not files:
        logger.warning(f"No supported files found in {folder_path}")
        return []

    # Categorize each file
    file_categories = []
    for f in files:
        sort_num, desc = extract_title_from_filename(f.name)

        ocr_text = ''
        if use_ocr:
            logger.info(f"OCR: {f.name}...")
            ocr_text = ocr_first_page(str(f))

        category = categorize_file(str(f), desc, ocr_text)
        file_categories.append({
            'file': f.name,
            'sort_num': sort_num,
            'desc': desc,
            'category': category or 'אחר',
        })

    # Group by category, preserving sort order
    groups = {}
    group_order = []
    for fc in file_categories:
        cat = fc['category']
        if cat not in groups:
            groups[cat] = []
            group_order.append(cat)
        groups[cat].append(fc['file'])

    # Build appendices list
    appendices = []
    for i, cat_title in enumerate(group_order):
        if i >= len(HEBREW_LETTERS):
            logger.warning(f"Too many categories ({len(group_order)}), max {len(HEBREW_LETTERS)}")
            break
        appendices.append({
            'letter': HEBREW_LETTERS[i],
            'title': cat_title,
            'files': groups[cat_title],
        })

    return appendices
