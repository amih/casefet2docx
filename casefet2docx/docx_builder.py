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


def _add_phash_exclusions_in_place(config: dict, folder_path: str, dpi: int):
    """Mutate config's file entries to extend exclude_pages with near-duplicate
    page indices (perceptual hash within Hamming 5 of any earlier page in the
    appendix order). Uses the shared file_to_images cache so this is cheap
    when classification has already run."""
    try:
        import imagehash
    except ImportError:
        return
    from .config import normalize_file_entry, resolve_files

    seen_hashes: list = []
    skipped_total = 0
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
                try:
                    h = imagehash.phash(img, hash_size=16)
                except Exception:
                    continue
                if any(h - prev <= PHASH_DISTANCE_MAX for prev in seen_hashes):
                    excl.add(idx)
                    skipped_total += 1
                    from .report import get_report
                    report = get_report()
                    if report:
                        report.add_duplicate(
                            f"{Path(file_path).name}[page {idx + 1}]",
                            "near-duplicate in main doc (phash)",
                        )
                else:
                    seen_hashes.append(h)

            if excl:
                new_files.append({
                    'file': filename,
                    'exclude_pages': sorted(excl),
                })
            else:
                new_files.append(filename)

        appendix['files'] = new_files

    if skipped_total:
        logger.info(
            f"Main doc phash dedup: marked {skipped_total} near-duplicate pages"
        )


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
    _add_phash_exclusions_in_place(config, folder_path, dpi)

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
        size=16, bold=True, underline=True,
        space_after=Mm(10),
    )

    # Table: 2 columns
    table = doc.add_table(rows=1, cols=2)
    table.style = 'Table Grid'
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_rtl(table)

    # Set column widths
    for row in table.rows:
        row.cells[0].width = Mm(145)
        row.cells[1].width = Mm(25)

    # Header row
    hdr = table.rows[0]
    set_cell_text_rtl(hdr.cells[0], "מס' ושם הנספח", size=12, bold=True, underline=True)
    set_cell_text_rtl(hdr.cells[1], 'עמוד', size=12, bold=True, underline=True)

    # Data rows
    for appendix, start_page, end_page in page_ranges:
        row = table.add_row()
        label = f'{appendix["letter"]} - {appendix["title"]}'
        set_cell_text_rtl(row.cells[0], label, size=12)

        if start_page == end_page:
            page_str = str(start_page)
        else:
            page_str = f'{start_page}-{end_page}'
        set_cell_text_rtl(row.cells[1], page_str, size=12)

        # Maintain column widths
        row.cells[0].width = Mm(145)
        row.cells[1].width = Mm(25)


def _build_separator_page(doc: Document, appendix: dict, start_page: int, end_page: int):
    """Build an appendix separator page with centered text."""
    # Page break
    doc.add_page_break()

    # "נספח X" — bold, underlined, large
    make_rtl_paragraph(
        doc, f'נספח {appendix["letter"]}',
        alignment=WD_ALIGN_PARAGRAPH.CENTER,
        size=28, bold=True, underline=True,
        space_before=Mm(90),  # push toward vertical center
    )

    # Title description
    make_rtl_paragraph(
        doc, appendix['title'],
        alignment=WD_ALIGN_PARAGRAPH.CENTER,
        size=20,
    )

    # Page range
    page_text = f"עמ' {start_page}-{end_page}"
    make_rtl_paragraph(
        doc, page_text,
        alignment=WD_ALIGN_PARAGRAPH.CENTER,
        size=18,
    )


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
