"""RTL XML helpers for python-docx (Hebrew support)."""

from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.shared import Pt
from .constants import FONT_HEBREW


def set_paragraph_rtl(paragraph):
    """Set paragraph direction to RTL."""
    pPr = paragraph._p.get_or_add_pPr()
    bidi = OxmlElement('w:bidi')
    pPr.append(bidi)


def set_run_rtl(run):
    """Set run direction to RTL."""
    rPr = run._r.get_or_add_rPr()
    rtl = OxmlElement('w:rtl')
    rPr.append(rtl)


def set_hebrew_font(run, font_name=FONT_HEBREW, size_pt=None):
    """Set Hebrew complex-script font on a run."""
    run.font.name = font_name
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = OxmlElement('w:rFonts')
        rPr.append(rFonts)
    rFonts.set(qn('w:cs'), font_name)
    rFonts.set(qn('w:hint'), 'cs')
    # Word uses w:szCs (complex-script size) for Hebrew/Arabic glyphs; without
    # it run.font.size (w:sz) is ignored and text renders at the default size.
    # Value is in half-points.
    if size_pt is not None:
        szCs = rPr.find(qn('w:szCs'))
        if szCs is None:
            szCs = OxmlElement('w:szCs')
            rPr.append(szCs)
        szCs.set(qn('w:val'), str(int(size_pt * 2)))


def set_table_rtl(table):
    """Make table RTL (columns read right-to-left)."""
    tblPr = table._tbl.tblPr
    if tblPr is None:
        tblPr = OxmlElement('w:tblPr')
        table._tbl.insert(0, tblPr)
    bidi_visual = OxmlElement('w:bidiVisual')
    tblPr.append(bidi_visual)


def set_section_rtl(section):
    """Set section to RTL layout."""
    sectPr = section._sectPr
    bidi = OxmlElement('w:bidi')
    sectPr.append(bidi)


def set_vertical_alignment(section, alignment='center'):
    """Set vertical alignment on a section (center, top, bottom)."""
    sectPr = section._sectPr
    vAlign = OxmlElement('w:vAlign')
    vAlign.set(qn('w:val'), alignment)
    sectPr.append(vAlign)


def set_page_number_start(section, start_num):
    """Set starting page number for a section."""
    sectPr = section._sectPr
    pgNumType = OxmlElement('w:pgNumType')
    pgNumType.set(qn('w:start'), str(start_num))
    sectPr.append(pgNumType)


def add_page_number_footer(section):
    """Add centered page number field to section footer."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    footer = section.footer
    footer.is_linked_to_previous = False

    paragraph = footer.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # PAGE field: begin
    run1 = paragraph.add_run()
    fldChar_begin = OxmlElement('w:fldChar')
    fldChar_begin.set(qn('w:fldCharType'), 'begin')
    run1._r.append(fldChar_begin)

    # PAGE field: instruction
    run2 = paragraph.add_run()
    instrText = OxmlElement('w:instrText')
    instrText.set(qn('xml:space'), 'preserve')
    instrText.text = ' PAGE '
    run2._r.append(instrText)

    # PAGE field: end
    run3 = paragraph.add_run()
    fldChar_end = OxmlElement('w:fldChar')
    fldChar_end.set(qn('w:fldCharType'), 'end')
    run3._r.append(fldChar_end)


def add_rtl_run(paragraph, text, font_name=FONT_HEBREW, size=None, bold=False, underline=False):
    """Add an RTL Hebrew run to a paragraph."""
    run = paragraph.add_run(text)
    set_run_rtl(run)
    set_hebrew_font(run, font_name, size)
    if bold:
        run.bold = True
    if underline:
        run.underline = True
    return run


def make_rtl_paragraph(doc_or_element, text='', alignment=None, font_name=FONT_HEBREW,
                       size=None, bold=False, underline=False, space_before=None, space_after=None):
    """Create a complete RTL paragraph with Hebrew text."""
    from docx.shared import Mm

    paragraph = doc_or_element.add_paragraph()
    set_paragraph_rtl(paragraph)

    if alignment is not None:
        paragraph.alignment = alignment

    if space_before is not None:
        paragraph.paragraph_format.space_before = space_before
    if space_after is not None:
        paragraph.paragraph_format.space_after = space_after

    if text:
        add_rtl_run(paragraph, text, font_name, size, bold, underline)

    return paragraph


def set_cell_text_rtl(cell, text, font_name=FONT_HEBREW, size=None, bold=False, underline=False):
    """Set RTL Hebrew text in a table cell."""
    paragraph = cell.paragraphs[0]
    set_paragraph_rtl(paragraph)
    paragraph.clear()
    add_rtl_run(paragraph, text, font_name, size, bold, underline)


def add_section_break(doc, break_type='nextPage'):
    """Add a section break. Returns the new section."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    new_para = doc.add_paragraph()
    pPr = new_para._p.get_or_add_pPr()
    sectPr = OxmlElement('w:sectPr')
    sect_type = OxmlElement('w:type')
    sect_type.set(qn('w:val'), break_type)
    sectPr.append(sect_type)
    pPr.append(sectPr)

    return doc.sections[-1]
