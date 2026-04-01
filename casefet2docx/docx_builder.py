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
    pdf_to_images, load_image, get_file_page_count,
    image_to_docx_bytes, fit_image_dimensions,
)
from .config import resolve_files

logger = logging.getLogger(__name__)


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

        files = resolve_files(appendix, folder_path)
        for file_path in files:
            current_page += get_file_page_count(file_path)

        end_page = current_page - 1
        ranges.append((appendix, start_page, end_page))

    return ranges


def build_docx(config: dict, folder_path: str, output_path: str, dpi: int = DEFAULT_DPI):
    """Build the complete DOCX document."""
    doc = Document()

    # Document-level setup
    _setup_document(doc, config)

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
    files = resolve_files(appendix, folder_path)

    for file_path in files:
        ext = Path(file_path).suffix.lower()

        if ext == '.pdf':
            images = pdf_to_images(file_path, dpi)
        else:
            images = [load_image(file_path)]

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
