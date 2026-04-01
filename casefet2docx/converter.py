"""PDF to image conversion and image normalization."""

import io
import logging
from pathlib import Path
from PIL import Image

from .constants import DEFAULT_DPI, IMAGE_MAX_WIDTH_MM, IMAGE_MAX_HEIGHT_MM

logger = logging.getLogger(__name__)


def pdf_to_images(pdf_path: str, dpi: int = DEFAULT_DPI) -> list[Image.Image]:
    """Convert all pages of a PDF to PIL Images."""
    import fitz

    images = []
    try:
        doc = fitz.open(pdf_path)
        for page_num in range(doc.page_count):
            try:
                page = doc[page_num]
                mat = fitz.Matrix(dpi / 72, dpi / 72)
                pix = page.get_pixmap(matrix=mat)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                images.append(img)
            except Exception as e:
                logger.error(f"Failed to convert page {page_num + 1} of {pdf_path}: {e}")
                images.append(_error_placeholder(f"שגיאה בעמוד {page_num + 1}"))
        doc.close()
    except Exception as e:
        logger.error(f"Failed to open PDF {pdf_path}: {e}")
        images.append(_error_placeholder(f"שגיאה בפתיחת קובץ"))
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
        return _error_placeholder(f"שגיאה בטעינת תמונה")


def get_file_page_count(file_path: str) -> int:
    """Get the number of pages in a file (1 for images)."""
    ext = Path(file_path).suffix.lower()
    if ext == '.pdf':
        import fitz
        try:
            doc = fitz.open(file_path)
            count = doc.page_count
            doc.close()
            return count
        except Exception:
            return 1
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
