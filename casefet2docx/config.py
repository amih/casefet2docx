"""Config JSON management — load, save, auto-generate."""

import json
import logging
from pathlib import Path

from .categorizer import auto_categorize_folder

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_NAME = 'casefet_config.json'


def load_config(config_path: str) -> dict:
    """Load config from JSON file."""
    with open(config_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_config(config: dict, config_path: str):
    """Save config to JSON file."""
    with open(config_path, 'w', encoding='utf-8') as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
    logger.info(f"Config saved to {config_path}")


def generate_config(folder_path: str, starting_page: int = 1, use_ocr: bool = True) -> dict:
    """Auto-generate config from folder contents using OCR categorization."""
    appendices = auto_categorize_folder(folder_path, use_ocr=use_ocr)

    config = {
        'starting_page': starting_page,
        'appendices': appendices,
    }
    return config


def get_or_create_config(folder_path: str, config_path: str = None,
                         starting_page: int = 1, use_ocr: bool = True) -> tuple[dict, str]:
    """Load existing config or generate a new one.

    Returns (config_dict, config_file_path).
    """
    if config_path and Path(config_path).exists():
        logger.info(f"Loading existing config: {config_path}")
        return load_config(config_path), config_path

    # Check for default config in folder
    default_path = str(Path(folder_path) / DEFAULT_CONFIG_NAME)
    if Path(default_path).exists():
        logger.info(f"Loading existing config: {default_path}")
        return load_config(default_path), default_path

    # Generate new config
    logger.info("No config found, auto-generating from folder contents...")
    config = generate_config(folder_path, starting_page, use_ocr)
    save_config(config, default_path)
    return config, default_path


def has_existing_output(folder_path: str) -> bool:
    """Check if the folder already has output DOCX and config."""
    folder = Path(folder_path)
    return ((folder / 'casefet_output.docx').exists()
            and (folder / DEFAULT_CONFIG_NAME).exists())


def normalize_file_entry(entry) -> tuple[str, list[int]]:
    """Normalize a file entry to (filename, exclude_pages).

    Entries can be plain strings or dicts with 'file' and optional 'exclude_pages'.
    """
    if isinstance(entry, str):
        return entry, []
    if isinstance(entry, dict):
        return entry['file'], entry.get('exclude_pages', [])
    return str(entry), []


def resolve_files(appendix: dict, folder_path: str) -> list[tuple[str, list[int]]]:
    """Resolve file entries in an appendix to actual file paths.

    Supports exact filenames, glob patterns, and dict entries with exclude_pages.
    Handles Unicode normalization mismatches (NFC vs NFD) for Hebrew filenames.
    Returns list of (file_path, exclude_pages) tuples.
    """
    import glob
    import unicodedata

    folder = Path(folder_path)
    resolved = []

    # Build a map of normalized-name → actual-name for fuzzy matching
    try:
        actual_files = {f.name: f for f in folder.iterdir() if f.is_file()}
        nfc_map = {unicodedata.normalize('NFC', name): f for name, f in actual_files.items()}
        nfd_map = {unicodedata.normalize('NFD', name): f for name, f in actual_files.items()}
    except Exception:
        actual_files, nfc_map, nfd_map = {}, {}, {}

    for entry in appendix['files']:
        pattern, exclude_pages = normalize_file_entry(entry)

        # Try exact match
        exact = folder / pattern
        if exact.exists():
            resolved.append((str(exact), exclude_pages))
            continue

        # Try Unicode-normalized match (NFC and NFD)
        nfc_name = unicodedata.normalize('NFC', pattern)
        nfd_name = unicodedata.normalize('NFD', pattern)
        match = nfc_map.get(nfc_name) or nfd_map.get(nfd_name) or \
                nfc_map.get(nfd_name) or nfd_map.get(nfc_name)
        if match:
            resolved.append((str(match), exclude_pages))
            continue

        # Try glob
        matches = sorted(glob.glob(str(folder / pattern)))
        if matches:
            for m in matches:
                resolved.append((m, exclude_pages))
        else:
            logger.warning(f"No files matched: {pattern}")
            logger.warning(f"  looked in: {folder}")
            logger.warning(f"  tried exact: {exact} (exists={exact.exists()})")
            from .report import get_report
            report = get_report()
            if report:
                report.add_skipped(pattern, "File not found or pattern matched nothing")

    return resolved
