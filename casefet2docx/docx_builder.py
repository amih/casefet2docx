"""Core DOCX assembly — TOC, separator pages, content pages."""

import logging
from pathlib import Path

from docx import Document
from docx.shared import Mm, Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT

from .constants import (
    PAGE_WIDTH_MM, PAGE_HEIGHT_MM, MARGIN_MM,
    FONT_SIZE_SEPARATOR_TITLE, FONT_SIZE_SEPARATOR_DESC, FONT_SIZE_SEPARATOR_PAGES,
    FONT_SIZE_TOC_TITLE, FONT_SIZE_TOC_BODY, FONT_HEBREW, DEFAULT_DPI,
)
from .rtl_helpers import (
    set_paragraph_rtl, set_run_rtl, set_hebrew_font, set_table_rtl,
    set_section_rtl, set_vertical_alignment, set_page_number_start,
    add_page_number_footer, add_rtl_run, make_rtl_paragraph,
    set_cell_text_rtl, add_section_break,
)
from .converter import (
    file_to_images, get_file_page_count,
    image_to_docx_bytes, fit_image_dimensions,
)
from .config import resolve_files

logger = logging.getLogger(__name__)


def _set_table_fixed_layout(table):
    """Force Word/LibreOffice to honor explicit column widths instead of
    autofitting based on content. Without this, long Hebrew labels stretch
    their cell and squeeze the neighbor."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tblPr = table._tbl.tblPr
    if tblPr is None:
        tblPr = OxmlElement('w:tblPr')
        table._tbl.insert(0, tblPr)
    # Remove any existing layout element and add a fixed one.
    for existing in tblPr.findall(qn('w:tblLayout')):
        tblPr.remove(existing)
    layout = OxmlElement('w:tblLayout')
    layout.set(qn('w:type'), 'fixed')
    tblPr.append(layout)


def _is_blank_image(img, light_ratio: float = 0.995) -> bool:
    """True if the image is effectively blank (overwhelmingly white pixels)."""
    try:
        gray = img.convert('L')
        hist = gray.histogram()
        total = sum(hist)
        if total == 0:
            return True
        light = sum(hist[245:])
        return light / total >= light_ratio
    except Exception:
        return False


# OCR-based page dedup uses two tiers. Rescans of the same document have
# high text overlap and identical numeric tokens; template letters (e.g.,
# annual claim-history boilerplate) have high text overlap but different
# numerics. The combined rule is: text_sim must clear the LOW threshold,
# AND either (high text_sim + basic numeric agreement) or (lower text_sim
# compensated by strong numeric agreement).
PAGE_OCR_SIM_LOW = 0.85
PAGE_OCR_SIM_HIGH = 0.93
PAGE_OCR_NUMERIC_JACCARD_MIN = 0.75
PAGE_OCR_NUMERIC_JACCARD_STRONG = 0.9
PAGE_OCR_MIN_CHARS = 30
PAGE_OCR_COMPARE_CHAR_CAP = 1500
_NUMERIC_TOKEN_RE = None


def _numeric_tokens(text: str) -> set:
    """Extract runs of 3+ digits. Policy numbers, dates, and amounts live
    here; shared boilerplate doesn't."""
    global _NUMERIC_TOKEN_RE
    if _NUMERIC_TOKEN_RE is None:
        import re
        _NUMERIC_TOKEN_RE = re.compile(r'\d{3,}')
    return set(_NUMERIC_TOKEN_RE.findall(text))


def _jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _text_ratio(a: str, b: str, floor: float) -> float:
    """SequenceMatcher ratio with quick_ratio short-circuit. Returns the ratio,
    or 0 if quick_ratio is below floor (saves the expensive full pass)."""
    from difflib import SequenceMatcher
    m = SequenceMatcher(None, a, b, autojunk=True)
    if m.quick_ratio() < floor:
        return 0.0
    return m.ratio()


def add_phash_exclusions_in_place(config: dict, folder_path: str, dpi: int):
    """Mutate config's file entries to extend exclude_pages with pages that
    should not appear in the output: blank pages, perceptual-hash near-
    duplicates (same document rendered visually similarly), and OCR-text
    near-duplicates (re-scans of the same document that differ visually but
    share the text). Uses the shared file_to_images cache."""
    try:
        import imagehash
    except ImportError:
        return
    from .config import normalize_file_entry, resolve_files

    seen_hashes: list = []
    seen_texts: list[tuple[str, str, set]] = []  # (label, ocr_text, numeric_tokens)
    skipped_blank = 0
    skipped_phash = 0
    skipped_ocr = 0
    PHASH_DISTANCE_MAX = 5

    for appendix in config['appendices']:
        new_files = []
        for entry in appendix['files']:
            filename, existing_excl = normalize_file_entry(entry)
            excl: set[int] = set(existing_excl or [])

            # Resolve this single entry so a glob pattern is expanded but we
            # keep the 1-to-1 mapping between entry and underlying path when
            # the entry was an exact filename (the common case).
            try:
                resolved = resolve_files({'files': [entry]}, folder_path)
            except Exception:
                resolved = []

            if len(resolved) != 1:
                # Can't unambiguously record exclude_pages for a multi-match
                # glob entry. Keep original.
                new_files.append(entry)
                continue

            file_path, _ = resolved[0]
            try:
                images = file_to_images(file_path, dpi)
            except Exception as e:
                logger.warning(f"phash dedup: render failed for {file_path}: {e}")
                new_files.append(entry)
                continue

            for idx, img in enumerate(images):
                if idx in excl:
                    continue
                page_label = f"{Path(file_path).name}[page {idx + 1}]"
                from .report import get_report
                report = get_report()

                if _is_blank_image(img):
                    excl.add(idx)
                    skipped_blank += 1
                    if report:
                        report.add_duplicate(page_label, "blank page")
                    continue

                try:
                    h = imagehash.phash(img, hash_size=16)
                except Exception:
                    h = None

                if h is not None and any(
                    h - prev <= PHASH_DISTANCE_MAX for prev in seen_hashes
                ):
                    excl.add(idx)
                    skipped_phash += 1
                    if report:
                        report.add_duplicate(
                            page_label, "near-duplicate in main doc (phash)"
                        )
                    continue

                # OCR text dedup: catches re-scans of the same document whose
                # phashes differ (different scanner, orientation, contrast)
                # but whose text content is the same. The cache keyed by
                # (file_path, page_idx) lets categorization-time OCR be
                # reused here for free.
                from .ocr_cache import ocr_page
                text = ocr_page(file_path, idx, img=img)
                if len(text) >= PAGE_OCR_MIN_CHARS:
                    cmp_text = text[:PAGE_OCR_COMPARE_CHAR_CAP]
                    nums = _numeric_tokens(text)
                    match = None
                    for prev_label, prev_text, prev_nums in seen_texts:
                        ratio = _text_ratio(cmp_text, prev_text, PAGE_OCR_SIM_LOW)
                        if ratio < PAGE_OCR_SIM_LOW:
                            continue
                        jac = _jaccard(nums, prev_nums)
                        if ratio >= PAGE_OCR_SIM_HIGH:
                            if jac < PAGE_OCR_NUMERIC_JACCARD_MIN:
                                continue  # template sharing, not a dup
                        else:
                            if jac < PAGE_OCR_NUMERIC_JACCARD_STRONG:
                                continue  # need strong numeric agreement
                        match = prev_label
                        break
                    if match:
                        excl.add(idx)
                        skipped_ocr += 1
                        if report:
                            report.add_duplicate(
                                page_label, f"same text as {match} (OCR)"
                            )
                        continue
                    seen_texts.append((page_label, cmp_text, nums))

                if h is not None:
                    seen_hashes.append(h)

            if excl:
                new_files.append({
                    'file': filename,
                    'exclude_pages': sorted(excl),
                })
            else:
                new_files.append(filename)

        appendix['files'] = new_files

    total = skipped_blank + skipped_phash + skipped_ocr
    if skipped_blank:
        logger.info(f"Dedup — blank pages: {skipped_blank}")
    if skipped_phash:
        logger.info(f"Dedup — phash near-duplicates: {skipped_phash}")
    if skipped_ocr:
        logger.info(f"Dedup — OCR same-text rescans: {skipped_ocr}")
    if total:
        logger.info(
            f"סה\"כ עמודים כפולים שהוסרו: {total} "
            f"(ריקים {skipped_blank}, phash {skipped_phash}, OCR {skipped_ocr})"
        )
    else:
        logger.info("לא נמצאו עמודים כפולים או ריקים")


def calculate_page_ranges(config: dict, folder_path: str) -> list[tuple[dict, int, int]]:
    """Pass 1: Calculate page ranges for each appendix.

    Returns [(appendix_dict, start_page, end_page), ...]
    """
    starting_page = config.get('starting_page', 1)
    current_page = starting_page + 1  # +1 for TOC page

    ranges = []
    for appendix in config['appendices']:
        start_page = current_page
        current_page += 1  # separator page

        file_entries = resolve_files(appendix, folder_path)
        for file_path, exclude_pages in file_entries:
            current_page += get_file_page_count(file_path, exclude_pages)

        end_page = current_page - 1
        if end_page >= start_page:
            ranges.append((appendix, start_page, end_page))

    return ranges


def build_docx(config: dict, folder_path: str, output_path: str, dpi: int = DEFAULT_DPI):
    """Build the complete DOCX document."""
    doc = Document()

    # Document-level setup
    _setup_document(doc, config)

    # Pre-pass: mark near-duplicate pages (forwarded check photos, rescans of
    # the same doc, etc.) so they don't appear multiple times in the output
    # and so the TOC page ranges stay consistent.
    add_phash_exclusions_in_place(config, folder_path, dpi)

    # Pass 1: calculate page ranges
    page_ranges = calculate_page_ranges(config, folder_path)

    # Build TOC page
    _build_toc_page(doc, page_ranges)

    # Build each appendix
    for appendix, start_page, end_page in page_ranges:
        _build_separator_page(doc, appendix, start_page, end_page)
        _build_content_pages(doc, appendix, folder_path, dpi)

    # Save
    doc.save(output_path)
    logger.info(f"Output saved: {output_path}")


def build_split_docx(config: dict, folder_path: str, output_path: str,
                     page_assignments: dict, images_order: list,
                     dpi: int = DEFAULT_DPI):
    """Build two DOCX files: main (text pages) and images (text-free pages).

    Args:
        config: The appendices config dict.
        folder_path: Path to the document folder.
        output_path: Path for the main DOCX.
        page_assignments: Dict mapping (file_path, page_idx) -> 'text' or 'images'.
        images_order: Ordered list of (file_path, page_idx) for the images document.
        dpi: Image rendering DPI.
    """
    images_output = output_path.replace('.docx', '_images.docx')

    # Build main document (text pages only)
    text_config = _filter_config_by_assignment(config, page_assignments, 'text')
    if text_config['appendices']:
        build_docx(text_config, folder_path, output_path, dpi)
        logger.info(f"Main document: {output_path}")
    else:
        logger.warning("No text pages — main document not created")

    # Build images document (flat list, no appendix grouping)
    if images_order:
        _build_images_docx(images_order, folder_path, images_output, dpi,
                           config.get('starting_page', 1))
        logger.info(f"Images document: {images_output}")
    else:
        logger.info("No image-only pages — images document not created")


def build_three_docs(config: dict, folder_path: str,
                     main_output: str, images_output: str, deleted_output: str,
                     page_assignments: dict, dpi: int = DEFAULT_DPI):
    """Build up to three DOCX files from a page-level review.

    page_assignments: {(file_path, page_idx): 'keep'|'delete'|'images'}.
    - 'keep' pages → main_output (full appendix structure)
    - 'images' pages → images_output (flat sequence)
    - 'delete' pages → deleted_output (flat sequence)
    Missing keys default to 'keep'.
    """
    main_config = _filter_config_by_assignment(config, page_assignments, 'keep')
    if main_config['appendices']:
        build_docx(main_config, folder_path, main_output, dpi)
        logger.info(f'Main document: {main_output}')

    images_order = [k for k, v in page_assignments.items() if v == 'images']
    if images_order:
        _build_flat_pages_docx(
            images_order, images_output, dpi,
            starting_page=config.get('starting_page', 1),
            title='נספח תמונות',
        )
        logger.info(f'Images document: {images_output}')

    deleted_order = [k for k, v in page_assignments.items() if v == 'delete']
    if deleted_order:
        _build_flat_pages_docx(
            deleted_order, deleted_output, dpi,
            starting_page=config.get('starting_page', 1),
            title='עמודים שנמחקו',
        )
        logger.info(f'Deleted-pages document: {deleted_output}')


def _build_flat_pages_docx(pages: list, output_path: str, dpi: int,
                           starting_page: int, title: str):
    """Minimal flat-image DOCX with a given title page and one image per page.
    No dedup, no appendix separators — just renders the pages as-is."""
    doc = Document()

    section = doc.sections[0]
    section.page_width = Mm(PAGE_WIDTH_MM)
    section.page_height = Mm(PAGE_HEIGHT_MM)
    section.top_margin = Mm(MARGIN_MM)
    section.bottom_margin = Mm(MARGIN_MM)
    section.left_margin = Mm(MARGIN_MM)
    section.right_margin = Mm(MARGIN_MM)
    set_section_rtl(section)
    set_page_number_start(section, starting_page)
    add_page_number_footer(section)

    style = doc.styles['Normal']
    style.font.name = FONT_HEBREW
    style.font.size = Pt(12)

    make_rtl_paragraph(
        doc, title,
        alignment=WD_ALIGN_PARAGRAPH.CENTER,
        size=44, bold=True, underline=True,
        space_before=Mm(90),
    )

    for file_path, page_idx in pages:
        img = _render_single_page(file_path, page_idx, dpi)
        if img is None:
            continue
        doc.add_page_break()
        w, h = fit_image_dimensions(img.width, img.height)
        img_bytes = image_to_docx_bytes(img)
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Mm(0)
        p.paragraph_format.space_after = Mm(0)
        p.add_run().add_picture(img_bytes, width=w, height=h)

    doc.save(output_path)


def _filter_config_by_assignment(config: dict, page_assignments: dict,
                                 target: str) -> dict:
    """Create a config with only pages assigned to the target document."""
    filtered_appendices = []

    for appendix in config['appendices']:
        # For each file, figure out which pages to exclude
        new_files = []
        for entry in appendix['files']:
            from .config import normalize_file_entry
            filename, existing_excludes = normalize_file_entry(entry)
            # Find all page assignments for this file
            exclude = []
            for key, doc_type in page_assignments.items():
                fpath, page_idx = key
                if Path(fpath).name == filename and doc_type != target:
                    exclude.append(page_idx)
            if existing_excludes:
                exclude.extend(existing_excludes)
            exclude = sorted(set(exclude))

            if exclude:
                new_files.append({'file': filename, 'exclude_pages': exclude})
            else:
                new_files.append(filename)

        filtered_appendices.append({
            'letter': appendix['letter'],
            'title': appendix['title'],
            'files': new_files,
        })

    return {
        'starting_page': config.get('starting_page', 1),
        'appendices': filtered_appendices,
    }


def _build_images_docx(images_order: list, folder_path: str,
                        output_path: str, dpi: int, starting_page: int):
    """Build the images-only DOCX as a flat page sequence."""
    doc = Document()

    # Page setup
    section = doc.sections[0]
    section.page_width = Mm(PAGE_WIDTH_MM)
    section.page_height = Mm(PAGE_HEIGHT_MM)
    section.top_margin = Mm(MARGIN_MM)
    section.bottom_margin = Mm(MARGIN_MM)
    section.left_margin = Mm(MARGIN_MM)
    section.right_margin = Mm(MARGIN_MM)
    set_section_rtl(section)
    set_page_number_start(section, 1)
    add_page_number_footer(section)

    style = doc.styles['Normal']
    style.font.name = FONT_HEBREW
    style.font.size = Pt(12)

    # Title page
    make_rtl_paragraph(
        doc, 'נספח תמונות',
        alignment=WD_ALIGN_PARAGRAPH.CENTER,
        size=28, bold=True, underline=True,
        space_before=Mm(90),
    )

    # Render each page, skipping near-duplicates via perceptual hashing.
    try:
        import imagehash
    except ImportError:
        imagehash = None
    seen_hashes: list = []
    duplicates_skipped = 0
    PHASH_DISTANCE_MAX = 5

    for file_path, page_idx in images_order:
        img = _render_single_page(file_path, page_idx, dpi)
        if img is None:
            continue

        if _is_blank_image(img):
            from .report import get_report
            report = get_report()
            if report:
                report.add_duplicate(
                    f"{Path(file_path).name}[page {page_idx + 1}]",
                    "blank page",
                )
            continue

        if imagehash is not None:
            try:
                h = imagehash.phash(img, hash_size=16)
                if any(h - prev <= PHASH_DISTANCE_MAX for prev in seen_hashes):
                    duplicates_skipped += 1
                    from .report import get_report
                    report = get_report()
                    if report:
                        report.add_duplicate(
                            f"{Path(file_path).name}[page {page_idx + 1}]",
                            "near-duplicate image (phash)",
                        )
                    continue
                seen_hashes.append(h)
            except Exception as e:
                logger.warning(f"phash failed for {file_path}[{page_idx}]: {e}")

        doc.add_page_break()

        width, height = fit_image_dimensions(img.width, img.height)
        img_bytes = image_to_docx_bytes(img)

        paragraph = doc.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.space_before = Mm(0)
        paragraph.paragraph_format.space_after = Mm(0)

        run = paragraph.add_run()
        run.add_picture(img_bytes, width=width, height=height)

    if duplicates_skipped:
        logger.info(f"Skipped {duplicates_skipped} near-duplicate image pages")

    doc.save(output_path)


def _render_single_page(file_path: str, page_idx: int, dpi: int):
    """Render a single page from a file to a PIL Image."""
    try:
        imgs = file_to_images(file_path, dpi)
    except Exception as e:
        logger.error(f"Failed to render {file_path}: {e}")
        from .report import get_report
        report = get_report()
        if report:
            report.add_skipped(file_path, f"Render failed: {e}")
        return None
    if page_idx >= len(imgs):
        return None
    return imgs[page_idx]


def _setup_document(doc: Document, config: dict):
    """Configure document-level settings."""
    # Page size and margins
    section = doc.sections[0]
    section.page_width = Mm(PAGE_WIDTH_MM)
    section.page_height = Mm(PAGE_HEIGHT_MM)
    section.top_margin = Mm(MARGIN_MM)
    section.bottom_margin = Mm(MARGIN_MM)
    section.left_margin = Mm(MARGIN_MM)
    section.right_margin = Mm(MARGIN_MM)

    # RTL and page numbering
    set_section_rtl(section)
    starting_page = config.get('starting_page', 1)
    set_page_number_start(section, starting_page)
    add_page_number_footer(section)

    # Default font
    style = doc.styles['Normal']
    style.font.name = FONT_HEBREW
    style.font.size = Pt(12)


def _build_toc_page(doc: Document, page_ranges: list[tuple[dict, int, int]]):
    """Build the Table of Contents page."""
    # Title
    make_rtl_paragraph(
        doc, 'תוכן עניינים',
        alignment=WD_ALIGN_PARAGRAPH.CENTER,
        size=32, bold=True, underline=True,
        space_after=Mm(10),
    )

    # Table: 2 columns
    table = doc.add_table(rows=1, cols=2)
    table.style = 'Table Grid'
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    set_table_rtl(table)
    _set_table_fixed_layout(table)

    # Column widths — name gets most of the width to avoid wrapping long
    # Hebrew category titles; page range is numeric and fits in a narrow cell.
    NAME_W = Mm(140)
    PAGE_W = Mm(30)
    for col, w in zip(table.columns, (NAME_W, PAGE_W)):
        col.width = w
    for row in table.rows:
        row.cells[0].width = NAME_W
        row.cells[1].width = PAGE_W

    # Header row
    hdr = table.rows[0]
    set_cell_text_rtl(hdr.cells[0], "מס' ושם הנספח", size=18, bold=True, underline=True)
    set_cell_text_rtl(hdr.cells[1], 'עמוד', size=18, bold=True, underline=True)

    # Data rows
    for appendix, start_page, end_page in page_ranges:
        row = table.add_row()
        label = f'{appendix["letter"]} - {appendix["title"]}'
        set_cell_text_rtl(row.cells[0], label, size=16)

        if start_page == end_page:
            page_str = str(start_page)
        else:
            page_str = f'{start_page}-{end_page}'
        set_cell_text_rtl(row.cells[1], page_str, size=16)

        # Maintain column widths on the new row
        row.cells[0].width = NAME_W
        row.cells[1].width = PAGE_W


def _build_separator_page(doc: Document, appendix: dict, start_page: int, end_page: int):
    """Build an appendix separator page. Uses a full-page-height table with a
    vertically centered cell so the three lines sit in the middle of the page
    (w:spacing/space_before on a page's first paragraph is clamped by Word)."""
    from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    doc.add_page_break()

    # Single 1x1 borderless table that fills the page's usable height.
    table = doc.add_table(rows=1, cols=1)
    table.autofit = False
    _set_table_fixed_layout(table)
    _remove_table_borders(table)

    cell = table.rows[0].cells[0]
    cell.width = Mm(PAGE_WIDTH_MM - 2 * MARGIN_MM)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    # Force row to the full usable page height.
    usable_h = PAGE_HEIGHT_MM - 2 * MARGIN_MM - 10  # small pad for page-number footer
    trPr = table.rows[0]._tr.get_or_add_trPr()
    trHeight = OxmlElement('w:trHeight')
    trHeight.set(qn('w:val'), str(int(usable_h * 56.69)))  # twips
    trHeight.set(qn('w:hRule'), 'exact')
    trPr.append(trHeight)

    # Remove the paragraph python-docx auto-inserts so our content starts clean.
    existing = cell.paragraphs[0]
    existing._element.getparent().remove(existing._element)

    def add(text, size, **kw):
        p = cell.add_paragraph()
        from .rtl_helpers import set_paragraph_rtl, add_rtl_run
        set_paragraph_rtl(p)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_rtl_run(p, text, size=size, **kw)

    add(f'נספח {appendix["letter"]}', size=70, bold=True, underline=True)
    add(appendix['title'], size=44)
    add(f"עמ' {start_page}-{end_page}", size=32)


def _remove_table_borders(table):
    """Strip all borders from a table."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tblPr = table._tbl.tblPr
    if tblPr is None:
        tblPr = OxmlElement('w:tblPr')
        table._tbl.insert(0, tblPr)
    for existing in tblPr.findall(qn('w:tblBorders')):
        tblPr.remove(existing)
    borders = OxmlElement('w:tblBorders')
    for edge in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        e = OxmlElement(f'w:{edge}')
        e.set(qn('w:val'), 'nil')
        borders.append(e)
    tblPr.append(borders)


def _build_content_pages(doc: Document, appendix: dict, folder_path: str, dpi: int):
    """Build content pages for an appendix (embedded images)."""
    file_entries = resolve_files(appendix, folder_path)

    for file_path, exclude_pages in file_entries:
        images = file_to_images(file_path, dpi, exclude_pages)

        for img in images:
            doc.add_page_break()

            # Calculate dimensions
            width, height = fit_image_dimensions(img.width, img.height)

            # Convert to bytes and insert
            img_bytes = image_to_docx_bytes(img)

            paragraph = doc.add_paragraph()
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.space_before = Mm(0)
            paragraph.paragraph_format.space_after = Mm(0)

            run = paragraph.add_run()
            run.add_picture(img_bytes, width=width, height=height)
