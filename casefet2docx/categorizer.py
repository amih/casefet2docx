"""OCR + filename analysis for auto-categorizing documents into appendix groups."""

import hashlib
import logging
from pathlib import Path

from .constants import LEGAL_CATEGORIES, SUPPORTED_EXTENSIONS

logger = logging.getLogger(__name__)


def ocr_first_page(file_path: str, dpi: int = 150) -> str:
    """Return text from the first page for category matching. For .eml and
    .html files this is just the parsed body/subject, not OCR."""
    ext = Path(file_path).suffix.lower()

    if ext == '.eml':
        try:
            from .email_converter import eml_body_text_for_ocr
            return eml_body_text_for_ocr(file_path)
        except Exception as e:
            logger.warning(f"Email parse failed for {file_path}: {e}")
            return ''
    if ext in ('.html', '.htm'):
        try:
            import re, html as html_lib
            with open(file_path, 'rb') as f:
                data = f.read()
            for enc in ('utf-8', 'cp1255', 'iso-8859-8'):
                try:
                    text = data.decode(enc); break
                except UnicodeDecodeError:
                    continue
            else:
                text = data.decode('utf-8', errors='replace')
            text = re.sub(r'<[^>]+>', ' ', text)
            return html_lib.unescape(text)
        except Exception as e:
            logger.warning(f"HTML parse failed for {file_path}: {e}")
            return ''

    try:
        import pytesseract
    except ImportError:
        logger.warning("pytesseract not installed, skipping OCR")
        return ''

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

        text = pytesseract.image_to_string(img, lang='heb', config='--oem 1 --psm 3')
        return text.strip()
    except Exception as e:
        logger.warning(f"OCR failed for {file_path}: {e}")
        from .report import get_report
        report = get_report()
        if report:
            report.add_skipped(file_path, f"OCR failed: {e}")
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


OCR_SIMILARITY_THRESHOLD = 0.85


def detect_duplicates(files: list[Path], use_ocr: bool = False,
                      dpi: int = 150) -> tuple[list[Path], list[tuple[str, str]], dict[str, str]]:
    """Find duplicate files by SHA-256 hash and optionally by OCR text similarity.

    Returns (unique_files, duplicates, ocr_cache) where:
    - unique_files: deduplicated file list
    - duplicates: list of (duplicate_name, original_name) pairs
    - ocr_cache: dict mapping file path str -> OCR text (reuse in categorization)
    """
    from difflib import SequenceMatcher

    # Phase 1: exact hash dedup
    seen_hashes: dict[str, Path] = {}
    hash_unique = []
    duplicates = []

    for f in files:
        file_hash = hashlib.sha256(f.read_bytes()).hexdigest()
        if file_hash in seen_hashes:
            duplicates.append((f.name, seen_hashes[file_hash].name))
            logger.info(f"Duplicate (identical): {f.name} == {seen_hashes[file_hash].name}")
        else:
            seen_hashes[file_hash] = f
            hash_unique.append(f)

    if not use_ocr:
        return hash_unique, duplicates, {}

    # Phase 2: OCR-based dedup (catches re-scans of the same document)
    ocr_cache: dict[str, str] = {}
    ocr_unique = []
    ocr_texts: list[tuple[Path, str]] = []  # kept unique texts for comparison

    for f in hash_unique:
        logger.info(f"Dedup OCR: {f.name}...")
        text = ocr_first_page(str(f), dpi)
        ocr_cache[str(f)] = text

        if not text or len(text.strip()) < 20:
            # Not enough text to compare meaningfully
            ocr_unique.append(f)
            ocr_texts.append((f, text))
            continue

        is_dup = False
        for prev_f, prev_text in ocr_texts:
            if not prev_text or len(prev_text.strip()) < 20:
                continue
            ratio = SequenceMatcher(None, text, prev_text).ratio()
            if ratio >= OCR_SIMILARITY_THRESHOLD:
                duplicates.append((f.name, prev_f.name))
                logger.info(f"Duplicate (OCR {ratio:.0%}): {f.name} == {prev_f.name}")
                is_dup = True
                break

        if not is_dup:
            ocr_unique.append(f)
            ocr_texts.append((f, text))

    return ocr_unique, duplicates, ocr_cache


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

    # Report files in folder that were skipped due to unsupported extension
    all_files = [f for f in folder.iterdir() if f.is_file()]
    for f in all_files:
        if f.suffix.lower() not in SUPPORTED_EXTENSIONS and f.name != 'casefet_config.json':
            from .report import get_report
            report = get_report()
            if report:
                report.add_skipped(str(f), f"Unsupported file type: {f.suffix}")

    # Detect and remove duplicates (OCR dedup also caches text for reuse)
    files, duplicates, ocr_cache = detect_duplicates(files, use_ocr=use_ocr)
    if duplicates:
        from .report import get_report
        report = get_report()
        if report:
            for dup_name, orig_name in duplicates:
                report.add_duplicate(dup_name, orig_name)
        logger.info(f'נמצאו {len(duplicates)} עמודים כפולים:')
        for dup_name, orig_name in duplicates:
            logger.info(f'  • {dup_name} זהה ל-{orig_name}')
    else:
        logger.info('לא נמצאו עמודים כפולים')

    # Per-page categorization: each page's category is determined
    # independently so a single multi-page file can split across appendices.
    # eml/html files are treated as one unit (first-page text).
    file_entries = []  # list of (sort_num, filename, path, total_pages, {page_idx: category})
    for f in files:
        sort_num, desc = extract_title_from_filename(f.name)
        filename = f.name
        total_pages, page_cats = _categorize_file_pages(
            f, desc, ocr_cache.get(str(f), ''), use_ocr
        )
        file_entries.append((sort_num, filename, f, total_pages, page_cats))

    # Group (file, page) pairs by category, preserving file sort order.
    groups: dict[str, list[tuple[int, str, list[int], int]]] = {}
    group_order: list[str] = []
    for sort_num, filename, f, total_pages, page_cats in file_entries:
        # Car-insurance policy PDFs: keep only page 0 regardless of per-page
        # categorization — the rest is boilerplate.
        policy_entry = _policy_first_page_entry(f)
        if policy_entry is not None:
            cat = page_cats.get(0, 'אחר')
            groups.setdefault(cat, []).append((sort_num, filename, [0], total_pages))
            if cat not in group_order:
                group_order.append(cat)
            continue

        by_cat: dict[str, list[int]] = {}
        for p in range(total_pages):
            c = page_cats.get(p, 'אחר')
            by_cat.setdefault(c, []).append(p)
        for cat, pages in by_cat.items():
            groups.setdefault(cat, []).append((sort_num, filename, pages, total_pages))
            if cat not in group_order:
                group_order.append(cat)

    # 'אחר' (uncategorized) always sorts last so structured categories come first.
    if 'אחר' in group_order:
        group_order.remove('אחר')
        group_order.append('אחר')

    appendices = []
    for i, cat_title in enumerate(group_order):
        if i >= len(HEBREW_LETTERS):
            logger.warning(f"Too many categories ({len(group_order)}), max {len(HEBREW_LETTERS)}")
            break
        files_in_cat = sorted(groups[cat_title], key=lambda x: (x[0], x[1]))
        out_files = []
        for _, filename, pages, total in files_in_cat:
            if len(pages) == total:
                out_files.append(filename)  # whole file
            else:
                excl = [p for p in range(total) if p not in set(pages)]
                out_files.append({'file': filename, 'exclude_pages': sorted(excl)})
        appendices.append({
            'letter': HEBREW_LETTERS[i],
            'title': cat_title,
            'files': out_files,
        })

    return appendices


def _categorize_file_pages(f: Path, desc: str, first_page_ocr: str,
                           use_ocr: bool) -> tuple[int, dict[int, str]]:
    """Return (total_pages, {page_idx: category}) for a file.

    PDFs with more than one page get per-page OCR + categorization.
    Single-page files and eml/html use the first-page text only.
    """
    ext = f.suffix.lower()
    if ext == '.pdf':
        try:
            import fitz
            doc = fitz.open(str(f))
            n = doc.page_count
            doc.close()
        except Exception as e:
            logger.warning(f'page count failed for {f.name}: {e}')
            return 1, {0: categorize_file(str(f), desc, first_page_ocr) or 'אחר'}

        if n <= 1 or not use_ocr:
            cat = categorize_file(str(f), desc, first_page_ocr) or 'אחר'
            return max(n, 1), {p: cat for p in range(max(n, 1))}

        logger.info(f'OCR per-page: {f.name} ({n} pages)…')
        from .ocr_cache import ocr_page
        page_cats: dict[int, str] = {}
        for p in range(n):
            text = ocr_page(str(f), p) or ''
            if p == 0 and first_page_ocr and len(first_page_ocr) > len(text):
                text = first_page_ocr
            page_cats[p] = categorize_file(str(f), desc, text) or 'אחר'
        return n, page_cats

    # eml/html/image — single-unit categorization
    cat = categorize_file(str(f), desc, first_page_ocr) or 'אחר'
    return 1, {0: cat}


# Filename tokens that identify a car-insurance policy document.
_POLICY_TOKENS = ('פוליסה', 'רשימה', 'חידוש')
# Filename tokens that mean "vehicle license" — keep all pages for these.
_VEHICLE_LICENSE_TOKENS = ('רישיון_רכב', 'רשיון_רכב', 'רישיון רכב', 'רשיון רכב')


def _is_car_insurance_policy(filename: str) -> bool:
    name = filename
    if any(tok in name for tok in _VEHICLE_LICENSE_TOKENS):
        return False
    return any(tok in name for tok in _POLICY_TOKENS)


def _policy_first_page_entry(file_path: Path):
    """Return a first-page-only file entry dict if file is a car-insurance
    policy PDF with more than one page, else None."""
    if not _is_car_insurance_policy(file_path.name):
        return None
    if file_path.suffix.lower() != '.pdf':
        return None
    try:
        import fitz
        doc = fitz.open(str(file_path))
        page_count = doc.page_count
        doc.close()
    except Exception:
        return None
    if page_count <= 1:
        return None
    return {
        'file': file_path.name,
        'exclude_pages': list(range(1, page_count)),
    }
