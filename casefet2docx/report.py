"""Run report — collects errors, warnings, and skipped files during a pipeline run."""

import logging
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)


class RunReport:
    """Collects events during a run and writes a text report."""

    def __init__(self):
        self.errors: list[str] = []
        self.skipped: list[tuple[str, str]] = []  # (file, reason)
        self.duplicates: list[tuple[str, str]] = []  # (duplicate, original)
        self.warnings: list[str] = []
        self.stats: dict = {}
        self._log_handler = None

    def start(self):
        """Attach to the root logger to capture errors and warnings."""
        self._log_handler = _ReportLogHandler(self)
        self._log_handler.setLevel(logging.WARNING)
        logging.getLogger().addHandler(self._log_handler)

    def stop(self):
        """Detach from the root logger."""
        if self._log_handler:
            logging.getLogger().removeHandler(self._log_handler)
            self._log_handler = None

    def add_error(self, message: str):
        self.errors.append(message)

    def add_warning(self, message: str):
        self.warnings.append(message)

    def add_skipped(self, file_path: str, reason: str):
        name = Path(file_path).name
        self.skipped.append((name, reason))
        logger.warning(f"Skipped: {name} — {reason}")

    def add_duplicate(self, duplicate: str, original: str):
        self.duplicates.append((duplicate, original))
        logger.info(f"Duplicate removed: {duplicate} (same as {original})")

    def set_stat(self, key: str, value):
        self.stats[key] = value

    def has_issues(self) -> bool:
        return bool(self.errors or self.skipped or self.duplicates or self.warnings)

    def write(self, folder_path: str):
        """Write report to casefet_report.txt in the folder."""
        report_path = Path(folder_path) / 'casefet_report.txt'
        lines = []

        lines.append('=' * 60)
        lines.append('Casefet2Docx — Run Report')
        lines.append(f'Date: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}')
        lines.append(f'Folder: {folder_path}')
        lines.append('=' * 60)

        # Stats
        if self.stats:
            lines.append('')
            lines.append('--- Settings & Stats ---')
            for k, v in self.stats.items():
                lines.append(f'  {k}: {v}')

        # Errors
        lines.append('')
        if self.errors:
            lines.append(f'--- Errors ({len(self.errors)}) ---')
            for i, err in enumerate(self.errors, 1):
                lines.append(f'  {i}. {err}')
        else:
            lines.append('--- Errors: None ---')

        # Duplicates
        lines.append('')
        if self.duplicates:
            lines.append(f'--- Duplicate Files Removed ({len(self.duplicates)}) ---')
            for dup, orig in self.duplicates:
                lines.append(f'  {dup}')
                lines.append(f'    Same as: {orig}')
        else:
            lines.append('--- Duplicate Files: None ---')

        # Skipped files
        lines.append('')
        if self.skipped:
            lines.append(f'--- Skipped Files ({len(self.skipped)}) ---')
            for name, reason in self.skipped:
                lines.append(f'  {name}')
                lines.append(f'    Reason: {reason}')
        else:
            lines.append('--- Skipped Files: None ---')

        # Warnings
        lines.append('')
        if self.warnings:
            lines.append(f'--- Warnings ({len(self.warnings)}) ---')
            for i, w in enumerate(self.warnings, 1):
                lines.append(f'  {i}. {w}')
        else:
            lines.append('--- Warnings: None ---')

        lines.append('')
        lines.append('=' * 60)

        report_path.write_text('\n'.join(lines), encoding='utf-8')
        logger.info(f"Report saved: {report_path}")

        return str(report_path)


class _ReportLogHandler(logging.Handler):
    """Captures WARNING and ERROR log messages into the report."""

    def __init__(self, report: RunReport):
        super().__init__()
        self.report = report

    def emit(self, record):
        msg = self.format(record)
        if record.levelno >= logging.ERROR:
            self.report.add_error(msg)
        elif record.levelno >= logging.WARNING:
            self.report.add_warning(msg)


# Module-level singleton for the current run
_current_report: RunReport | None = None


def get_report() -> RunReport | None:
    return _current_report


def start_report() -> RunReport:
    global _current_report
    _current_report = RunReport()
    _current_report.start()
    return _current_report


def finish_report(folder_path: str) -> str | None:
    """Stop collecting events and write the report. Returns report path."""
    global _current_report
    if _current_report is None:
        return None
    _current_report.stop()
    path = _current_report.write(folder_path)
    _current_report = None
    return path
