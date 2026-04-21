"""PDF to image conversion and image normalization."""

import io
import logging
from pathlib import Path
from PIL import Image

from .constants import DEFAULT_DPI, IMAGE_MAX_WIDTH_MM, IMAGE_MAX_HEIGHT_MM

logger = logging.getLogger(__name__)


def pdf_to_images(pdf_path: str, dpi: int = DEFAULT_DPI,
                   exclude_pages: list[int] = None) -> list[Image.Image]:
    """Convert pages of a PDF to PIL Images.

    Args:
        exclude_pages: 0-based page indices to skip.
    """
    import fitz

    exclude = set(exclude_pages or [])
    images = []
    try:
        doc = fitz.open(pdf_path)
        for page_num in range(doc.page_count):
            if page_num in exclude:
                continue
            try:
                page = doc[page_num]
                mat = fitz.Matrix(dpi / 72, dpi / 72)
                pix = page.get_pixmap(matrix=mat)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                images.append(img)
            except Exception as e:
                logger.error(f"Failed to convert page {page_num + 1} of {pdf_path}: {e}")
                images.append(_error_placeholder(f"שגיאה בעמוד {page_num + 1}"))
                from .report import get_report
                report = get_report()
                if report:
                    report.add_skipped(pdf_path, f"Page {page_num + 1} failed to render: {e}")
        doc.close()
    except Exception as e:
        logger.error(f"Failed to open PDF {pdf_path}: {e}")
        images.append(_error_placeholder(f"שגיאה בפתיחת קובץ"))
        from .report import get_report
        report = get_report()
        if report:
            report.add_skipped(pdf_path, f"Failed to open PDF: {e}")
    return images


def load_image(image_path: str) -> Image.Image:
    """Load an image file as PIL Image."""
    try:
        img = Image.open(image_path)
        if img.mode != 'RGB':
            img = img.convert('RGB')
        return img
    except Exception as e:
        logger.error(f"Failed to load image {image_path}: {e}")
        from .report import get_report
        report = get_report()
        if report:
            report.add_skipped(image_path, f"Failed to load image: {e}")
        return _error_placeholder(f"שגיאה בטעינת תמונה")


# Cache for file_to_images keyed on (resolved_path, mtime, dpi, exclude_tuple).
# Keeps the expensive render pass from running twice (page-count + content).
_IMAGE_CACHE: dict = {}
_CACHE_MAX = 32


def _cache_key(file_path: str, dpi: int, exclude_pages):
    try:
        mtime = Path(file_path).stat().st_mtime_ns
    except OSError:
        mtime = 0
    excl = tuple(sorted(exclude_pages)) if exclude_pages else ()
    return (str(Path(file_path).resolve()), mtime, dpi, excl)


def _cache_put(key, value):
    if len(_IMAGE_CACHE) >= _CACHE_MAX:
        # Drop oldest entry
        _IMAGE_CACHE.pop(next(iter(_IMAGE_CACHE)))
    _IMAGE_CACHE[key] = value


def file_to_images(file_path: str, dpi: int = DEFAULT_DPI,
                   exclude_pages: list[int] = None) -> list[Image.Image]:
    """Convert any supported file to a list of PIL Images.

    Dispatches by extension: PDF → pages; image → single page; .eml → email
    header/body pages followed by each attachment's pages; .html → rendered
    pages. Results are cached by (path, mtime, dpi, exclude_pages).
    """
    key = _cache_key(file_path, dpi, exclude_pages)
    cached = _IMAGE_CACHE.get(key)
    if cached is not None:
        return cached

    ext = Path(file_path).suffix.lower()
    excl = set(exclude_pages or ())
    if ext == '.pdf':
        images = pdf_to_images(file_path, dpi, exclude_pages)
    elif ext == '.eml':
        from .email_converter import eml_to_images
        images = eml_to_images(file_path, dpi=dpi)
        if excl:
            images = [im for i, im in enumerate(images) if i not in excl]
    elif ext in ('.html', '.htm'):
        from .email_converter import html_to_images
        images = html_to_images(file_path, dpi=dpi)
        if excl:
            images = [im for i, im in enumerate(images) if i not in excl]
    else:
        images = [] if 0 in excl else [load_image(file_path)]

    _cache_put(key, images)
    return images


def get_file_page_count(file_path: str, exclude_pages: list[int] = None) -> int:
    """Get the number of pages in a file."""
    ext = Path(file_path).suffix.lower()
    if ext == '.pdf':
        import fitz
        try:
            doc = fitz.open(file_path)
            count = doc.page_count
            doc.close()
            if exclude_pages:
                count -= len([p for p in exclude_pages if p < count])
            return max(count, 0)
        except Exception:
            return 1
    if ext in ('.eml', '.html', '.htm'):
        # No cheap way to count without rendering — use the cached render.
        return len(file_to_images(file_path, exclude_pages=exclude_pages))
    return 1


def image_to_docx_bytes(img: Image.Image, quality: int = 85) -> io.BytesIO:
    """Convert PIL Image to bytes suitable for python-docx insertion."""
    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=quality)
    buf.seek(0)
    return buf


def fit_image_dimensions(img_width_px: int, img_height_px: int):
    """Calculate DOCX image dimensions (in mm) maintaining aspect ratio to fit A4."""
    from docx.shared import Mm

    aspect = img_width_px / img_height_px

    # Try fitting to width first
    width_mm = IMAGE_MAX_WIDTH_MM
    height_mm = width_mm / aspect

    if height_mm > IMAGE_MAX_HEIGHT_MM:
        height_mm = IMAGE_MAX_HEIGHT_MM
        width_mm = height_mm * aspect

    return Mm(width_mm), Mm(height_mm)


def _error_placeholder(text: str) -> Image.Image:
    """Create a simple error placeholder image."""
    img = Image.new('RGB', (800, 1100), color=(255, 255, 255))
    return img
