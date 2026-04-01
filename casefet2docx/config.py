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


def resolve_files(appendix: dict, folder_path: str) -> list[str]:
    """Resolve file entries in an appendix to actual file paths.

    Supports exact filenames and glob patterns.
    """
    import glob

    folder = Path(folder_path)
    resolved = []

    for pattern in appendix['files']:
        # Try exact match first
        exact = folder / pattern
        if exact.exists():
            resolved.append(str(exact))
            continue

        # Try glob
        matches = sorted(glob.glob(str(folder / pattern)))
        if matches:
            resolved.extend(matches)
        else:
            logger.warning(f"No files matched: {pattern}")

    return resolved
