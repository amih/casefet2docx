"""Deskew and trim large white margins from a scanned PDF.

For each page:
  1. Render at target DPI (grayscale).
  2. Estimate skew via projection-variance search and rotate.
  3. Find content bbox ignoring speckle noise (dilate + per-row/col density
     threshold), pad, crop.
  4. Write the processed image as a PDF page sized to the crop.
Blank pages (no meaningful content) are kept as-is, not trimmed.

Usage:
    python deskew_trim_pdf.py INPUT.pdf OUTPUT.pdf [--dpi 250]
"""
from __future__ import annotations

import argparse
import io
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import rotate as nd_rotate
from scipy.ndimage import binary_dilation, binary_erosion


def otsu_threshold(gray: np.ndarray) -> int:
    hist, _ = np.histogram(gray, bins=256, range=(0, 256))
    total = gray.size
    sum_all = np.dot(np.arange(256), hist)
    s_b = 0.0
    w_b = 0
    max_var = 0.0
    thresh = 127
    for i in range(256):
        w_b += hist[i]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        s_b += i * hist[i]
        m_b = s_b / w_b
        m_f = (sum_all - s_b) / w_f
        var = w_b * w_f * (m_b - m_f) ** 2
        if var > max_var:
            max_var = var
            thresh = i
    return int(thresh)


def binarize_ink(gray: np.ndarray) -> np.ndarray:
    """Return bool array — True where the pixel is ink (dark)."""
    t = otsu_threshold(gray)
    return gray < t


def clean_noise(ink: np.ndarray) -> np.ndarray:
    """Morphological opening to kill 1-2px speckle while keeping text strokes."""
    eroded = binary_erosion(ink, iterations=1)
    return binary_dilation(eroded, iterations=1)


def estimate_skew(ink: np.ndarray, coarse_range=(-4.0, 4.0),
                  coarse_step=0.5, fine_step=0.1, max_width=500) -> float:
    """Find the angle (degrees) that, when rotated by -angle, makes the text
    lines horizontal. Coarse-then-fine projection-variance search."""
    h, w = ink.shape
    if w > max_width:
        scale = max_width / w
        ds = Image.fromarray((ink * 255).astype(np.uint8)).resize(
            (int(w * scale), int(h * scale)), Image.NEAREST
        )
        work = np.asarray(ds) > 127
    else:
        work = ink

    def score(angle: float) -> float:
        rot = nd_rotate(work.astype(np.float32), angle, order=0,
                        reshape=False, cval=0.0, mode='constant')
        row_sums = rot.sum(axis=1)
        # Variance of row sums peaks when text lines align with rows.
        return float(row_sums.var())

    best = 0.0
    best_s = score(0.0)
    a = coarse_range[0]
    while a <= coarse_range[1] + 1e-9:
        s = score(a)
        if s > best_s:
            best_s, best = s, a
        a += coarse_step

    # Fine search around best coarse
    fine_lo = best - coarse_step
    fine_hi = best + coarse_step
    a = fine_lo
    while a <= fine_hi + 1e-9:
        s = score(a)
        if s > best_s:
            best_s, best = s, a
        a += fine_step
    return best


def content_bbox(ink: np.ndarray, min_row_frac=0.005,
                 min_col_frac=0.005) -> tuple[int, int, int, int] | None:
    """Return (top, left, bottom, right) inclusive of the content region, or
    None if the page is effectively blank. Filters out rows/cols whose ink
    density is below the threshold (catches dust, scanner specks)."""
    h, w = ink.shape
    row_ink = ink.sum(axis=1)
    col_ink = ink.sum(axis=0)

    row_thr = max(3, int(w * min_row_frac))
    col_thr = max(3, int(h * min_col_frac))

    rows = np.where(row_ink >= row_thr)[0]
    cols = np.where(col_ink >= col_thr)[0]
    if rows.size == 0 or cols.size == 0:
        return None
    return int(rows.min()), int(cols.min()), int(rows.max()), int(cols.max())


def process_image(gray: np.ndarray, pad_px: int = 30
                  ) -> tuple[np.ndarray, float, tuple | None]:
    """Deskew + trim. Returns (processed_gray, angle_deg, bbox_in_rotated)."""
    ink = clean_noise(binarize_ink(gray))
    # Near-blank short-circuit: skew detection on a page with only a few
    # speckles is meaningless, and rotating expands the canvas unnecessarily.
    if ink.sum() < 0.001 * ink.size:
        return gray, 0.0, None

    angle = estimate_skew(ink)

    if abs(angle) > 0.15:
        gray = nd_rotate(
            gray.astype(np.float32), angle, order=1, reshape=True,
            cval=255.0, mode='constant',
        ).clip(0, 255).astype(np.uint8)
        ink = clean_noise(binarize_ink(gray))

    bbox = content_bbox(ink)
    if bbox is None:
        return gray, angle, None

    top, left, bottom, right = bbox
    h, w = gray.shape
    bbox_w = right - left + 1
    bbox_h = bottom - top + 1
    # Near-blank page safeguard: if content bbox is unusually small in EITHER
    # dimension, there's likely nothing meaningful here (just scanner specks).
    # Falling back to the untrimmed page avoids producing a narrow-strip page.
    if bbox_w < 0.25 * w or bbox_h < 0.25 * h:
        return gray, angle, None

    top = max(0, top - pad_px)
    left = max(0, left - pad_px)
    bottom = min(h - 1, bottom + pad_px)
    right = min(w - 1, right + pad_px)
    return gray[top:bottom + 1, left:right + 1], angle, (top, left, bottom, right)


def render_page(doc_page, dpi: int) -> np.ndarray:
    """Render a PyMuPDF page as a grayscale numpy array."""
    import fitz
    mat = fitz.Matrix(dpi / 72.0, dpi / 72.0)
    pix = doc_page.get_pixmap(matrix=mat, colorspace=fitz.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input', type=Path)
    ap.add_argument('output', type=Path)
    ap.add_argument('--dpi', type=int, default=250,
                    help='Render DPI for processing (default 250)')
    ap.add_argument('--pad', type=int, default=30,
                    help='White padding in pixels around cropped content (default 30)')
    ap.add_argument('--pages', type=str,
                    help='Comma-separated 1-based page numbers / ranges (e.g. "1,3,5-10"). '
                         'Default: all pages.')
    args = ap.parse_args()

    import fitz

    in_doc = fitz.open(str(args.input))
    total = in_doc.page_count
    if args.pages:
        selected: list[int] = []
        for tok in args.pages.split(','):
            tok = tok.strip()
            if '-' in tok:
                a, b = tok.split('-', 1)
                selected.extend(range(int(a) - 1, int(b)))
            else:
                selected.append(int(tok) - 1)
        selected = [p for p in selected if 0 <= p < total]
    else:
        selected = list(range(total))

    processed_pages: list[Image.Image] = []
    t0 = time.time()
    for out_i, p in enumerate(selected):
        gray = render_page(in_doc[p], args.dpi)
        cropped, angle, bbox = process_image(gray, pad_px=args.pad)
        img = Image.fromarray(cropped, mode='L')
        processed_pages.append(img)
        bbox_str = f'bbox={bbox}' if bbox else 'blank'
        h_in = img.height / args.dpi
        w_in = img.width / args.dpi
        print(f'[{out_i + 1}/{len(selected)}] p{p + 1}: angle={angle:+.2f}° '
              f'{bbox_str} size={img.width}x{img.height}px '
              f'({w_in:.2f}"x{h_in:.2f}")')

    in_doc.close()

    if not processed_pages:
        print('No pages processed', file=sys.stderr)
        sys.exit(1)

    # Save as multi-page PDF. PIL writes each page at its own size, which is
    # what we want — pages stay at their cropped dimensions.
    processed_pages[0].save(
        str(args.output), save_all=True, append_images=processed_pages[1:],
        format='PDF', resolution=float(args.dpi),
    )
    dt = time.time() - t0
    size_mb = args.output.stat().st_size / 1e6
    print(f'\nWrote {args.output} ({len(processed_pages)} pages, '
          f'{size_mb:.1f} MB) in {dt:.1f}s')


if __name__ == '__main__':
    main()
