"""Casefet2Docx — Compile case documents into formatted DOCX."""

import argparse
import logging
import os
import platform
import subprocess
import sys
from pathlib import Path

from .config import get_or_create_config, save_config, load_config
from .docx_builder import build_docx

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
    """Launch GUI mode with folder picker."""
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox
    except ImportError:
        print("tkinter not available. Use CLI mode instead.")
        sys.exit(1)

    root = tk.Tk()
    root.withdraw()

    folder = filedialog.askdirectory(title='בחר תיקיית מסמכים — Select Document Folder')
    if not folder:
        sys.exit(0)

    run_pipeline(folder)

    messagebox.showinfo('הושלם', 'הקובץ נוצר בהצלחה!')


def run_pipeline(folder_path: str, config_path: str = None,
                 starting_page: int = 1, dpi: int = 150,
                 output_path: str = None, auto: bool = False, use_ocr: bool = True):
    """Main pipeline: config → build DOCX."""
    folder = Path(folder_path)
    if not folder.is_dir():
        logger.error(f"Not a directory: {folder_path}")
        sys.exit(1)

    # Get or create config
    config, actual_config_path = get_or_create_config(
        folder_path, config_path, starting_page, use_ocr
    )

    if not auto:
        print(f"\nConfig saved: {actual_config_path}")
        print("Review and edit the config file, then press Enter to continue...")
        print("(Edit appendix groupings, titles, and file assignments)")
        open_file_in_editor(actual_config_path)
        input("\nPress Enter when ready to build DOCX...")

        # Reload config after user edits
        config = load_config(actual_config_path)

    if not config.get('appendices'):
        logger.error("No appendices defined in config")
        sys.exit(1)

    # Set output path
    if not output_path:
        output_path = str(folder / 'casefet_output.docx')

    # Build DOCX
    print(f"\nBuilding DOCX...")
    build_docx(config, folder_path, output_path, dpi)
    print(f"\nDone: {output_path}")


def main():
    parser = argparse.ArgumentParser(
        prog='casefet2docx',
        description='Compile case documents (PDFs/images) into a formatted Hebrew DOCX with appendices',
    )
    parser.add_argument('folder', nargs='?', help='Input folder containing PDFs and images')
    parser.add_argument('-c', '--config', help='Path to existing config JSON')
    parser.add_argument('-o', '--output', help='Output DOCX file path')
    parser.add_argument('--start-page', type=int, default=1, help='Starting page number (default: 1)')
    parser.add_argument('--dpi', type=int, default=150, help='Image render DPI (default: 150)')
    parser.add_argument('--auto', action='store_true', help='Skip interactive config review')
    parser.add_argument('--no-ocr', action='store_true', help='Disable OCR-based categorization')
    parser.add_argument('--gui', action='store_true', help='Launch GUI folder picker')

    args = parser.parse_args()

    if args.gui or not args.folder:
        run_gui()
    else:
        run_pipeline(
            folder_path=args.folder,
            config_path=args.config,
            starting_page=args.start_page,
            dpi=args.dpi,
            output_path=args.output,
            auto=args.auto,
            use_ocr=not args.no_ocr,
        )


if __name__ == '__main__':
    main()
