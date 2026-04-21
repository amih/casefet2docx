"""Casefet2Docx — Compile case documents into formatted DOCX."""

import argparse
import logging
import os
import platform
import subprocess
import sys
from pathlib import Path

from .tesseract_setup import configure_tesseract
from .config import get_or_create_config, save_config, load_config
from .docx_builder import build_docx, build_split_docx
from .report import start_report, finish_report

logging.basicConfig(
    level=logging.INFO,
    format='%(levelname)s: %(message)s',
)
logger = logging.getLogger(__name__)


def open_file_in_editor(file_path: str):
    """Open a file in the system default text editor."""
    system = platform.system()
    try:
        if system == 'Windows':
            os.startfile(file_path)
        elif system == 'Darwin':
            subprocess.run(['open', file_path])
        else:
            subprocess.run(['xdg-open', file_path])
    except Exception as e:
        logger.warning(f"Could not open editor: {e}")
        print(f"Please edit manually: {file_path}")


def run_gui():
    """Launch full GUI mode."""
    try:
        from .gui import CasefetApp
    except ImportError:
        print("tkinter not available. Install python3-tk and try again.")
        sys.exit(1)

    CasefetApp().run()


def run_pipeline(folder_path: str, config_path: str = None,
                 starting_page: int = 4, dpi: int = 150,
                 output_path: str = None, auto: bool = False,
                 use_ocr: bool = True, split_images: bool = False,
                 no_gui_review: bool = False):
    """Main pipeline: config -> [classify] -> [review] -> build DOCX."""
    folder = Path(folder_path)
    if not folder.is_dir():
        raise FileNotFoundError(f"Not a directory: {folder_path}")

    report = start_report()
    report.set_stat('starting_page', starting_page)
    report.set_stat('dpi', dpi)
    report.set_stat('ocr', use_ocr)
    report.set_stat('split_images', split_images)

    # Get or create config
    config, actual_config_path = get_or_create_config(
        folder_path, config_path, starting_page, use_ocr
    )

    if not auto and no_gui_review:
        # Old-style interactive JSON editing
        print(f"\nConfig saved: {actual_config_path}")
        print("Review and edit the config file, then press Enter to continue...")
        open_file_in_editor(actual_config_path)
        input("\nPress Enter when ready to build DOCX...")
        config = load_config(actual_config_path)

    if not config.get('appendices'):
        raise ValueError("No appendices defined in config")

    # Set output path
    if not output_path:
        output_path = str(folder / 'casefet_output.docx')

    # Classify pages if split mode
    page_classifications = None
    if split_images:
        from .text_classifier import classify_file_pages
        from .config import resolve_files

        logger.info("Classifying pages (text vs image-only)...")
        page_classifications = {}
        for appendix in config['appendices']:
            file_entries = resolve_files(appendix, folder_path)
            for file_path, exclude_pages in file_entries:
                page_results = classify_file_pages(file_path, dpi)
                for idx, has_text in enumerate(page_results):
                    if idx not in set(exclude_pages):
                        page_classifications[(file_path, idx)] = has_text

    # Page review GUI (unless auto or no-gui-review)
    review_results = None
    if not auto and not no_gui_review:
        try:
            from .page_review_gui import PageReviewWindow
            review = PageReviewWindow(config, folder_path, page_classifications, split_images)
            confirmed = review.run()
            if not confirmed:
                logger.info("Cancelled by user")
                return
            review_results = review.get_results()
        except ImportError:
            logger.warning("tkinter not available, skipping page review")

    # Build DOCX
    if split_images and review_results:
        logger.info("Building split DOCX files...")
        build_split_docx(
            config, folder_path, output_path,
            page_assignments=review_results['page_assignments'],
            images_order=review_results['images_order'],
            dpi=dpi,
        )
    elif split_images and page_classifications:
        # Auto mode with split — use classification directly
        page_assignments = {k: ('text' if v else 'images')
                            for k, v in page_classifications.items()}
        images_order = [k for k, v in page_classifications.items() if not v]
        logger.info("Building split DOCX files...")
        build_split_docx(config, folder_path, output_path,
                         page_assignments=page_assignments,
                         images_order=images_order, dpi=dpi)
    else:
        logger.info("Building DOCX...")
        build_docx(config, folder_path, output_path, dpi)

    report_path = finish_report(folder_path)
    print(f"\nDone: {output_path}")
    if report_path:
        print(f"Report: {report_path}")


def run_rebuild(folder_path: str, starting_page: int = 4, dpi: int = 150,
                split_images: bool = False):
    """Rebuild existing DOCX with updated start page and DPI."""
    from .config import load_config, save_config, has_existing_output, DEFAULT_CONFIG_NAME, resolve_files

    folder = Path(folder_path)
    if not has_existing_output(folder_path):
        raise FileNotFoundError(f"No existing output found in {folder_path}. Run without --rebuild first.")

    report = start_report()
    report.set_stat('mode', 'rebuild')
    report.set_stat('starting_page', starting_page)
    report.set_stat('dpi', dpi)
    report.set_stat('split_images', split_images)

    config_path = str(folder / DEFAULT_CONFIG_NAME)
    config = load_config(config_path)
    config['starting_page'] = starting_page
    save_config(config, config_path)

    output_path = str(folder / 'casefet_output.docx')

    if split_images:
        from .text_classifier import classify_file_pages

        logger.info("Classifying pages (text vs image-only)...")
        page_classifications = {}
        for appendix in config['appendices']:
            file_entries = resolve_files(appendix, folder_path)
            for file_path, exclude_pages in file_entries:
                page_results = classify_file_pages(file_path, dpi)
                for idx, has_text in enumerate(page_results):
                    if idx not in set(exclude_pages):
                        page_classifications[(file_path, idx)] = has_text

        page_assignments = {k: ('text' if v else 'images')
                            for k, v in page_classifications.items()}
        images_order = [k for k, v in page_classifications.items() if not v]
        logger.info("Building split DOCX files...")
        build_split_docx(config, folder_path, output_path,
                         page_assignments=page_assignments,
                         images_order=images_order, dpi=dpi)
    else:
        logger.info("Building DOCX...")
        build_docx(config, folder_path, output_path, dpi)

    report_path = finish_report(folder_path)
    print(f"\nDone (rebuild): {output_path}")
    if report_path:
        print(f"Report: {report_path}")


def main():
    configure_tesseract()

    parser = argparse.ArgumentParser(
        prog='casefet2docx',
        description='Compile case documents (PDFs/images) into a formatted Hebrew DOCX with appendices',
    )
    parser.add_argument('folder', nargs='?', help='Input folder containing PDFs and images')
    parser.add_argument('-c', '--config', help='Path to existing config JSON')
    parser.add_argument('-o', '--output', help='Output DOCX file path')
    parser.add_argument('--start-page', type=int, default=4, help='Starting page number (default: 4)')
    parser.add_argument('--dpi', type=int, default=150, help='Image render DPI (default: 150)')
    parser.add_argument('--auto', action='store_true', help='Skip interactive review')
    parser.add_argument('--no-ocr', action='store_true', help='Disable OCR-based categorization')
    parser.add_argument('--split-images', action='store_true', help='Produce separate DOCX for text-free pages')
    parser.add_argument('--no-gui-review', action='store_true', help='Use JSON editor instead of page review GUI')
    parser.add_argument('--rebuild', action='store_true', help='Rebuild existing DOCX with new start-page/DPI')
    parser.add_argument('--no-gui', action='store_true', help='Run in CLI mode without the GUI')

    args = parser.parse_args()

    if not args.no_gui:
        run_gui()
    elif args.rebuild:
        run_rebuild(
            folder_path=args.folder,
            starting_page=args.start_page,
            dpi=args.dpi,
            split_images=args.split_images,
        )
    else:
        run_pipeline(
            folder_path=args.folder,
            config_path=args.config,
            starting_page=args.start_page,
            dpi=args.dpi,
            output_path=args.output,
            auto=args.auto,
            use_ocr=not args.no_ocr,
            split_images=args.split_images,
            no_gui_review=args.no_gui_review,
        )


if __name__ == '__main__':
    main()
