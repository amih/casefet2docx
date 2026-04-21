"""Constants for Casefet2Docx."""

from docx.shared import Mm, Pt

# A4 page dimensions
PAGE_WIDTH_MM = 210
PAGE_HEIGHT_MM = 297
MARGIN_MM = 12.7

# Usable area for images (leaving room for footer page number)
IMAGE_MAX_WIDTH_MM = PAGE_WIDTH_MM - 2 * MARGIN_MM  # 184.6
IMAGE_MAX_HEIGHT_MM = PAGE_HEIGHT_MM - 2 * MARGIN_MM - 15  # ~257

# Font sizes
FONT_SIZE_SEPARATOR_TITLE = Pt(28)
FONT_SIZE_SEPARATOR_DESC = Pt(20)
FONT_SIZE_SEPARATOR_PAGES = Pt(18)
FONT_SIZE_TOC_TITLE = Pt(16)
FONT_SIZE_TOC_BODY = Pt(12)
FONT_SIZE_NORMAL = Pt(12)

# Fonts
FONT_HEBREW = 'David'
FONT_FALLBACK = 'Arial'

# Default DPI for PDF to image conversion
DEFAULT_DPI = 150

# Hebrew letters for appendix numbering
HEBREW_LETTERS = [
    'א', 'ב', 'ג', 'ד', 'ה', 'ו', 'ז', 'ח', 'ט', 'י',
    'יא', 'יב', 'יג', 'יד', 'טו', 'טז', 'יז', 'יח', 'יט', 'כ',
    'כא', 'כב', 'כג', 'כד', 'כה', 'כו', 'כז', 'כח', 'כט', 'ל',
]

# Legal document categories with Hebrew keywords for OCR matching
# Each category: (appendix_title, [keywords_in_filename], [keywords_in_ocr_text])
LEGAL_CATEGORIES = [
    {
        'title': 'רשימת הפוליסה ורישיון רכב',
        'filename_keywords': ['פוליסה', 'רשימה', 'חידוש', 'רישיון_רכב', 'רשיון_רכב'],
        'ocr_keywords': ['פוליסה', 'רשימה', 'ביטוח רכב', 'רישיון רכב', 'משרד התחבורה'],
    },
    {
        'title': 'טופס דיווח על התאונה, אישור משטרה',
        'filename_keywords': ['הודעה', 'דיווח', 'תאונה', 'משטרה', 'הגשת_תביעה'],
        'ocr_keywords': ['הודעה ראשונית', 'תאונת דרכים', 'משטרת ישראל', 'דיווח', 'פרטי האירוע'],
    },
    {
        'title': 'חוו"ד שמאי, חשבונית מוסך, תמונות נזק',
        'filename_keywords': ['שמאי', 'הערכת', 'חשבונית', 'מוסך', 'תמונות', 'נזק'],
        'ocr_keywords': ['חוות דעת', 'שמאי', 'חשבונית', 'מוסך', 'תיקון'],
    },
    {
        'title': 'הוראות תשלום',
        'filename_keywords': ['תשלום', 'העברה_בנק', 'הור.תשלום', 'חשבון_בנק'],
        'ocr_keywords': ['הוראת תשלום', 'העברה בנקאית', 'אישור העברה', 'פרטי חשבון'],
    },
    {
        'title': 'תכתובות',
        'filename_keywords': ['מכתב', 'התכתבות', 'דוא_ל', 'פנימי', 'סוכן', 'קבלת_מסמכים', 'דחיה', 'כוונה', 'שיבוב'],
        'ocr_keywords': ['לכבוד', 'מכתב', 'נדון', 'הנדון', 'בכבוד רב'],
    },
    {
        'title': 'תצהיר',
        'filename_keywords': ['תצהיר'],
        'ocr_keywords': ['תצהיר', 'אני הח"מ', 'מצהיר'],
    },
    {
        'title': 'יפוי כח',
        'filename_keywords': ['יפוי_כוח', 'יפוי_כח', 'מינוי_עו_ד'],
        'ocr_keywords': ['יפוי כח', 'ייפוי כוח', 'מינוי עורך דין', 'מיופה כוח'],
    },
    {
        'title': 'פירוט הפסדים',
        'filename_keywords': ['הפסדים', 'פירוט', 'חישוב'],
        'ocr_keywords': ['פירוט הפסדים', 'חישוב', 'סה"כ'],
    },
]

# Text classification threshold (non-whitespace chars to consider a page as "text")
MIN_TEXT_CHARS = 10

# Supported file extensions
SUPPORTED_EXTENSIONS = {'.pdf', '.jpeg', '.jpg', '.png', '.tiff', '.tif', '.bmp',
                        '.eml', '.html', '.htm'}
