"""Full startup GUI for Casefet2Docx."""

import json
import logging
import platform
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
from pathlib import Path

from .constants import FONT_HEBREW, FONT_FALLBACK


def _bidi(text: str) -> str:
    """Apply BiDi algorithm for correct Hebrew display on Linux.

    Tkinter on Windows handles RTL natively; on Linux/X11 it doesn't,
    so Hebrew characters render in storage order (reversed). This function
    reorders them into visual order for correct LTR rendering.
    """
    if platform.system() != 'Windows':
        try:
            from bidi.algorithm import get_display
            return get_display(text)
        except ImportError:
            pass
    return text

SETTINGS_FILE = 'casefet2docx_settings.json'


def _settings_path() -> Path:
    """Return path to the settings file — next to exe or in home dir."""
    if getattr(sys, 'frozen', False):
        # Next to the exe
        return Path(sys.executable).parent / SETTINGS_FILE
    # Dev mode — in user home
    return Path.home() / '.casefet2docx' / SETTINGS_FILE


def _load_settings() -> dict:
    path = _settings_path()
    if path.exists():
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except Exception:
            pass
    return {}


def _save_settings(settings: dict):
    path = _settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding='utf-8')

logger = logging.getLogger(__name__)


def _get_font():
    """Return best available Hebrew font."""
    import tkinter.font as tkfont
    families = tkfont.families()
    if FONT_HEBREW in families:
        return FONT_HEBREW
    return FONT_FALLBACK


class LogHandler(logging.Handler):
    """Route log messages to a tkinter ScrolledText widget."""

    def __init__(self, text_widget):
        super().__init__()
        self.text_widget = text_widget

    def emit(self, record):
        msg = _bidi(self.format(record)) + '\n'
        self.text_widget.after(0, self._append, msg)

    def _append(self, msg):
        self.text_widget.configure(state='normal')
        self.text_widget.insert(tk.END, msg)
        self.text_widget.see(tk.END)
        self.text_widget.configure(state='disabled')


def _enable_hidpi(root):
    """Enable HiDPI scaling on Windows. On Linux, the desktop handles it."""
    if platform.system() == 'Windows':
        screen_w = root.winfo_screenwidth()
        if screen_w >= 3840:
            scale = 2.5
        elif screen_w >= 2560:
            scale = 1.8
        else:
            return

        root.tk.call('tk', 'scaling', scale)

        import tkinter.font as tkfont
        for name in tkfont.names(root):
            font = tkfont.nametofont(name)
            orig_size = font.cget('size')
            font.configure(size=int(orig_size * scale))


class CasefetApp:
    """Main application window."""

    def __init__(self):
        self.root = tk.Tk()
        _enable_hidpi(self.root)
        self.font = _get_font()
        self.root.title(_bidi('Casefet2Docx - כלי הרכבת נספחים'))
        self.root.geometry('700x600')
        self.root.resizable(True, True)

        self._build_ui()
        self._setup_logging()
        self._restore_settings()

    def _build_ui(self):
        font = self.font
        main = tk.Frame(self.root, padx=15, pady=10)
        main.pack(fill=tk.BOTH, expand=True)

        # Folder selection
        tk.Label(main, text=_bidi(':תיקיית מסמכים'), font=(font, 11),
                 anchor='e').pack(fill=tk.X)
        folder_frame = tk.Frame(main)
        folder_frame.pack(fill=tk.X, pady=(0, 10))

        tk.Button(folder_frame, text=_bidi('...עיון'), font=(font, 9),
                  command=self._browse_folder).pack(side=tk.LEFT)
        self.folder_var = tk.StringVar()
        self.folder_entry = tk.Entry(folder_frame, textvariable=self.folder_var,
                                      font=('Arial', 10), justify='right')
        self.folder_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(5, 0))

        # Collapsible settings
        self._settings_visible = False
        self.settings_toggle = tk.Button(
            main, text=_bidi('\u25b6 הגדרות מתקדמות'), font=(font, 10),
            anchor='e', relief=tk.FLAT, cursor='hand2',
            command=self._toggle_settings)
        self.settings_toggle.pack(fill=tk.X, pady=(5, 0))

        self.settings_container = tk.Frame(main)
        # Hidden by default — not packed

        settings = tk.Frame(self.settings_container)
        settings.pack(fill=tk.X, pady=5)

        # DPI
        tk.Label(settings, text='DPI:', font=(font, 10)).pack(side=tk.LEFT, padx=(10, 2))
        self.dpi_var = tk.IntVar(value=150)
        tk.Spinbox(settings, from_=72, to=600, textvariable=self.dpi_var,
                   width=5, font=('Arial', 10)).pack(side=tk.LEFT)

        # Starting page
        tk.Label(settings, text=_bidi(':עמוד התחלה'), font=(font, 10)).pack(side=tk.LEFT, padx=(20, 2))
        self.start_page_var = tk.IntVar(value=4)
        tk.Spinbox(settings, from_=1, to=999, textvariable=self.start_page_var,
                   width=5, font=('Arial', 10)).pack(side=tk.LEFT)

        # Checkboxes
        checks = tk.Frame(self.settings_container)
        checks.pack(fill=tk.X, pady=5)

        self.ocr_var = tk.BooleanVar(value=True)
        tk.Checkbutton(checks, text=_bidi('השתמש ב-OCR לסיווג'),
                       variable=self.ocr_var, font=(font, 10),
                       anchor='e').pack(side=tk.RIGHT, padx=5)

        self.split_var = tk.BooleanVar(value=True)
        tk.Checkbutton(checks, text=_bidi('פצל טקסט/תמונות'),
                       variable=self.split_var, font=(font, 10),
                       anchor='e').pack(side=tk.RIGHT, padx=5)

        self.debug_var = tk.BooleanVar(value=True)
        tk.Checkbutton(checks, text=_bidi('הצג לוג'),
                       variable=self.debug_var, font=(font, 10),
                       anchor='e', command=self._toggle_log).pack(side=tk.RIGHT, padx=5)

        self.console_var = tk.BooleanVar(value=False)
        tk.Checkbutton(checks, text=_bidi('הצג חלון קונסול'),
                       variable=self.console_var, font=(font, 10),
                       anchor='e', command=self._toggle_console).pack(side=tk.RIGHT, padx=5)

        # Progress log (visible by default, toggled via checkbox)
        self.log_text = scrolledtext.ScrolledText(main, height=10, state='disabled',
                                                    font=('Courier', 9), wrap=tk.WORD)
        self.log_text.pack(fill=tk.BOTH, expand=True, pady=(10, 5))

        # Buttons frame
        self.btn_frame = tk.Frame(main)
        self.btn_frame.pack(fill=tk.X, pady=5)

        self.run_btn = tk.Button(self.btn_frame, text=_bidi('הפעל'), font=(font, 13, 'bold'),
                                  command=self._on_run, width=10)
        self.run_btn.pack(side=tk.RIGHT, padx=5)

        # Rebuild-mode buttons (hidden initially)
        self.rearrange_btn = tk.Button(self.btn_frame, text=_bidi('סדר עמודים'),
                                        font=(font, 10), command=self._on_rearrange, width=10)
        self.delete_btn = tk.Button(self.btn_frame, text=_bidi('מחק והתחל מחדש'),
                                     font=(font, 10), fg='red',
                                     command=self._on_delete_output, width=14)
        # Initially hidden
        self.rebuild_mode = False

    def _toggle_settings(self):
        """Show/hide the advanced settings section."""
        if self._settings_visible:
            self.settings_container.pack_forget()
            self.settings_toggle.configure(text=_bidi('\u25b6 הגדרות מתקדמות'))
            self._settings_visible = False
        else:
            # Insert settings right after the toggle button
            self.settings_container.pack(fill=tk.X, after=self.settings_toggle)
            self.settings_toggle.configure(text=_bidi('\u25bc הגדרות מתקדמות'))
            self._settings_visible = True

    def _toggle_log(self):
        """Show/hide the debug log panel."""
        if self.debug_var.get():
            self.log_text.pack(fill=tk.BOTH, expand=True, pady=(10, 5),
                               before=self.btn_frame)
        else:
            self.log_text.pack_forget()

    def _toggle_console(self):
        """Show/hide a Windows console window (Windows only)."""
        if platform.system() != 'Windows':
            return
        import ctypes
        if self.console_var.get():
            ctypes.windll.kernel32.AllocConsole()
            # Redirect stdout/stderr to the new console
            import sys
            sys.stdout = open('CONOUT$', 'w')
            sys.stderr = open('CONOUT$', 'w')
        else:
            ctypes.windll.kernel32.FreeConsole()

    def _setup_logging(self):
        handler = LogHandler(self.log_text)
        handler.setFormatter(logging.Formatter('%(levelname)s: %(message)s'))
        logging.getLogger().addHandler(handler)

    def _restore_settings(self):
        """Load last-used settings from disk."""
        s = _load_settings()
        if s.get('folder') and Path(s['folder']).is_dir():
            self.folder_var.set(s['folder'])
            self._check_existing_output(s['folder'])
        if 'dpi' in s:
            self.dpi_var.set(s['dpi'])
        if 'start_page' in s:
            self.start_page_var.set(s['start_page'])
        if 'ocr' in s:
            self.ocr_var.set(s['ocr'])
        if 'split' in s:
            self.split_var.set(s['split'])

    def _save_current_settings(self):
        """Save current settings to disk."""
        _save_settings({
            'folder': self.folder_var.get(),
            'dpi': self.dpi_var.get(),
            'start_page': self.start_page_var.get(),
            'ocr': self.ocr_var.get(),
            'split': self.split_var.get(),
        })

    def _browse_folder(self):
        # Start from last-used folder if available
        initial = self.folder_var.get().strip()
        if initial and Path(initial).is_dir():
            initial = str(initial)
        elif initial and Path(initial).parent.is_dir():
            initial = str(Path(initial).parent)
        else:
            initial = None
        chosen = self._pick_folder(initial)
        if chosen:
            folder = chosen
            self.folder_var.set(folder)
            self._save_current_settings()
            self._check_existing_output(folder)

    def _pick_folder(self, initial: str = None) -> str | None:
        """Pick a folder. Uses native GTK dialog on Linux, Tk dialog on Windows."""
        if platform.system() != 'Windows':
            import shutil
            import subprocess
            if shutil.which('zenity'):
                cmd = ['zenity', '--file-selection', '--directory',
                       '--title=בחר תיקיית מסמכים']
                if initial:
                    cmd.append(f'--filename={initial}/')
                try:
                    result = subprocess.run(cmd, capture_output=True, text=True)
                    if result.returncode == 0 and result.stdout.strip():
                        return result.stdout.strip()
                    return None
                except Exception:
                    pass
        # Windows: askdirectory works well with native dialog
        chosen = filedialog.askdirectory(
            title='בחר תיקיית מסמכים',
            initialdir=initial,
            parent=self.root,
        )
        return chosen if chosen else None

    def _check_existing_output(self, folder: str):
        """Detect existing output and switch to rebuild mode if found."""
        from .config import has_existing_output, load_config, DEFAULT_CONFIG_NAME

        if has_existing_output(folder):
            config = load_config(str(Path(folder) / DEFAULT_CONFIG_NAME))
            self.start_page_var.set(config.get('starting_page', 4))
            self.rebuild_mode = True
            self.run_btn.configure(text=_bidi('עדכן'))
            self.rearrange_btn.pack(side=tk.RIGHT, padx=5)
            self.delete_btn.pack(side=tk.RIGHT, padx=5)
            self._log_message('נמצאו קבצי DOCX קיימים — שנה הגדרות ולחץ "עדכן" לבנייה מחדש')
        else:
            self.rebuild_mode = False
            self.run_btn.configure(text=_bidi('הפעל'))
            self.rearrange_btn.pack_forget()
            self.delete_btn.pack_forget()

    def _log_message(self, msg: str):
        self.log_text.configure(state='normal')
        self.log_text.insert(tk.END, _bidi(msg) + '\n')
        self.log_text.see(tk.END)
        self.log_text.configure(state='disabled')

    def _on_delete_output(self):
        """Delete existing DOCX output and config, switch back to fresh mode."""
        folder = self.folder_var.get().strip()
        if not folder:
            return

        confirm = messagebox.askyesno(_bidi('אישור מחיקה'),
                                       _bidi('למחוק את קבצי ה-DOCX והתצורה ולהתחיל מחדש?'))
        if not confirm:
            return

        from .config import DEFAULT_CONFIG_NAME

        for name in ['casefet_output.docx', 'casefet_output_images.docx', DEFAULT_CONFIG_NAME]:
            path = Path(folder) / name
            if path.exists():
                path.unlink()
                self._log_message(f'נמחק: {name}')

        self.rebuild_mode = False
        self.run_btn.configure(text=_bidi('הפעל'))
        self.rearrange_btn.pack_forget()
        self.delete_btn.pack_forget()
        self._log_message('מוכן להתחלה מחדש')

    def _on_rearrange(self):
        """Open page review GUI for existing config, then rebuild."""
        folder = self.folder_var.get().strip()
        if not folder or not Path(folder).is_dir():
            messagebox.showerror(_bidi('שגיאה'), _bidi('יש לבחור תיקייה תקינה'))
            return

        self._save_current_settings()
        self.run_btn.configure(state='disabled')
        self.rearrange_btn.configure(state='disabled')
        self.delete_btn.configure(state='disabled')

        thread = threading.Thread(target=self._run_rearrange, args=(folder,), daemon=True)
        thread.start()

    def _run_rearrange(self, folder: str):
        """Load existing config, classify, show k/d review, rebuild."""
        try:
            from .config import load_config, save_config, DEFAULT_CONFIG_NAME, resolve_files
            from .text_classifier import classify_file_pages
            from .page_select_gui import PageSelectWindow, collect_surviving_pages
            from .docx_builder import add_phash_exclusions_in_place
            from .report import start_report

            report = start_report()
            dpi = self.dpi_var.get()
            start_page = self.start_page_var.get()
            split_mode = self.split_var.get()
            report.set_stat('mode', 'rearrange')
            report.set_stat('starting_page', start_page)
            report.set_stat('dpi', dpi)
            report.set_stat('split_images', split_mode)

            config_path = str(Path(folder) / DEFAULT_CONFIG_NAME)
            config = load_config(config_path)
            config['starting_page'] = start_page
            save_config(config, config_path)

            page_classifications = None
            if split_mode:
                logger.info('מסווג עמודים (טקסט/תמונה)...')
                page_classifications = {}
                for appendix in config['appendices']:
                    file_entries = resolve_files(appendix, folder)
                    for file_path, exclude_pages in file_entries:
                        page_results = classify_file_pages(file_path, dpi)
                        for idx, has_text in enumerate(page_results):
                            if idx not in set(exclude_pages):
                                page_classifications[(file_path, idx)] = has_text

            logger.info('מסנן כפילויות ועמודים ריקים...')
            add_phash_exclusions_in_place(config, folder, dpi)

            logger.info('אוסף עמודים לסקירה...')
            pages_for_review = collect_surviving_pages(
                config, folder, dpi, page_classifications
            )
            logger.info(f'מציג {len(pages_for_review)} עמודים לסקירה')

            def show_review():
                win = PageSelectWindow(pages_for_review)
                assignments, confirmed = win.run()
                if not confirmed:
                    logger.info('בוטל על ידי המשתמש')
                    self._enable_buttons()
                    return
                build_thread = threading.Thread(
                    target=self._do_build_three,
                    args=(config, folder, dpi, split_mode, assignments,
                          page_classifications),
                    daemon=True
                )
                build_thread.start()

            self.root.after(0, show_review)

        except Exception as e:
            logger.error(f'שגיאה: {e}')
            self.root.after(0, lambda: messagebox.showerror(_bidi('שגיאה'), str(e)))
            self.root.after(0, self._enable_buttons)

    def _enable_buttons(self):
        self.run_btn.configure(state='normal')
        self.rearrange_btn.configure(state='normal')
        self.delete_btn.configure(state='normal')

    def _on_run(self):
        folder = self.folder_var.get().strip()
        if not folder or not Path(folder).is_dir():
            messagebox.showerror(_bidi('שגיאה'), _bidi('יש לבחור תיקייה תקינה'))
            return

        self._save_current_settings()
        self.run_btn.configure(state='disabled')
        if getattr(self, 'rebuild_mode', False):
            thread = threading.Thread(target=self._run_rebuild, args=(folder,), daemon=True)
        else:
            thread = threading.Thread(target=self._run_pipeline, args=(folder,), daemon=True)
        thread.start()

    def _run_rebuild(self, folder: str):
        """Rebuild existing DOCX with updated start page and DPI."""
        try:
            from .config import load_config, save_config, DEFAULT_CONFIG_NAME, resolve_files
            from .docx_builder import build_docx, build_split_docx
            from .report import start_report, finish_report

            report = start_report()
            dpi = self.dpi_var.get()
            start_page = self.start_page_var.get()
            split_mode = self.split_var.get()
            report.set_stat('mode', 'rebuild')
            report.set_stat('starting_page', start_page)
            report.set_stat('dpi', dpi)
            report.set_stat('split_images', split_mode)

            config_path = str(Path(folder) / DEFAULT_CONFIG_NAME)
            config = load_config(config_path)
            config['starting_page'] = start_page
            save_config(config, config_path)

            output_path = str(Path(folder) / 'casefet_output.docx')

            if split_mode:
                from .text_classifier import classify_file_pages

                logger.info('מסווג עמודים (טקסט/תמונה)...')
                page_classifications = {}
                for appendix in config['appendices']:
                    file_entries = resolve_files(appendix, folder)
                    for file_path, exclude_pages in file_entries:
                        page_results = classify_file_pages(file_path, dpi)
                        for idx, has_text in enumerate(page_results):
                            if idx not in set(exclude_pages):
                                page_classifications[(file_path, idx)] = has_text

                page_assignments = {k: ('text' if v else 'images')
                                    for k, v in page_classifications.items()}
                images_order = [k for k, v in page_classifications.items() if not v]

                logger.info('בונה שני מסמכי DOCX...')
                build_split_docx(config, folder, output_path,
                                 page_assignments=page_assignments,
                                 images_order=images_order, dpi=dpi)
            else:
                logger.info('בונה מסמך DOCX...')
                build_docx(config, folder, output_path, dpi)

            report_path = finish_report(folder)
            logger.info(f'הושלם: {output_path}')
            msg = f'הקובץ עודכן בהצלחה!\n{output_path}'
            if report_path:
                msg += f'\n\nדוח: {report_path}'
            self.root.after(0, lambda: messagebox.showinfo(_bidi('הושלם'), _bidi(msg)))

        except Exception as e:
            logger.error(f'שגיאה: {e}')
            finish_report(folder)
            self.root.after(0, lambda: messagebox.showerror(_bidi('שגיאה'), str(e)))
        finally:
            self.root.after(0, self._enable_buttons)

    def _run_pipeline(self, folder: str):
        """Run the full pipeline in a background thread."""
        try:
            from .config import get_or_create_config, load_config
            from .text_classifier import classify_file_pages
            from .page_select_gui import PageSelectWindow, collect_surviving_pages
            from .docx_builder import add_phash_exclusions_in_place
            from .report import start_report

            report = start_report()
            dpi = self.dpi_var.get()
            start_page = self.start_page_var.get()
            use_ocr = self.ocr_var.get()
            split_mode = self.split_var.get()
            report.set_stat('starting_page', start_page)
            report.set_stat('dpi', dpi)
            report.set_stat('ocr', use_ocr)
            report.set_stat('split_images', split_mode)

            # Step 1: Generate config
            logger.info('יוצר תצורה מתוכן התיקייה...')
            config, config_path = get_or_create_config(
                folder, starting_page=start_page, use_ocr=use_ocr
            )

            if not config.get('appendices'):
                self.root.after(0, lambda: messagebox.showerror(_bidi('שגיאה'), _bidi('לא נמצאו נספחים')))
                return

            # Step 2: Classify pages for text/image split
            page_classifications = None
            if split_mode:
                logger.info('מסווג עמודים (טקסט/תמונה)...')
                page_classifications = {}
                from .config import resolve_files
                for appendix in config['appendices']:
                    file_entries = resolve_files(appendix, folder)
                    for file_path, exclude_pages in file_entries:
                        page_results = classify_file_pages(file_path, dpi)
                        for idx, has_text in enumerate(page_results):
                            if idx not in set(exclude_pages):
                                page_classifications[(file_path, idx)] = has_text

            # Step 3: Dedup pre-pass (blank / phash / OCR) mutates config in place
            logger.info('מסנן כפילויות ועמודים ריקים...')
            add_phash_exclusions_in_place(config, folder, dpi)

            # Step 4: Collect main-output pages (excluding image-only pages
            # that will go to the images document) for k/d review.
            logger.info('אוסף עמודים לסקירה...')
            pages_for_review = collect_surviving_pages(
                config, folder, dpi, page_classifications
            )
            logger.info(f'מציג {len(pages_for_review)} עמודים לסקירה')

            def show_review():
                win = PageSelectWindow(pages_for_review)
                assignments, confirmed = win.run()
                if not confirmed:
                    logger.info('בוטל על ידי המשתמש')
                    self._enable_buttons()
                    return
                build_thread = threading.Thread(
                    target=self._do_build_three,
                    args=(config, folder, dpi, split_mode, assignments,
                          page_classifications),
                    daemon=True
                )
                build_thread.start()

            self.root.after(0, show_review)

        except Exception as e:
            logger.error(f'שגיאה: {e}')
            self.root.after(0, lambda: messagebox.showerror(_bidi('שגיאה'), str(e)))
            self.root.after(0, lambda: self.run_btn.configure(state='normal'))

    def _do_build_three(self, config, folder, dpi, split_mode,
                        assignments, page_classifications):
        """Build main + images + deleted DOCX files from k/d review results."""
        try:
            from .docx_builder import build_three_docs
            from .report import finish_report

            main_output = str(Path(folder) / 'casefet_output.docx')
            images_output = str(Path(folder) / 'casefet_output_images.docx')
            deleted_output = str(Path(folder) / 'casefet_deleted_pages.docx')

            # Compose the full page_assignments map. Start from image-only
            # classifications ('images'), then overlay user keep/delete for
            # text pages. Anything unmapped defaults to 'keep'.
            full_assignments: dict = {}
            if split_mode and page_classifications:
                for key, has_text in page_classifications.items():
                    if not has_text:
                        full_assignments[key] = 'images'
            for key, v in assignments.items():
                full_assignments[key] = v  # 'keep' or 'delete'

            logger.info('בונה מסמכי DOCX...')
            build_three_docs(
                config, folder,
                main_output, images_output, deleted_output,
                page_assignments=full_assignments, dpi=dpi,
            )

            report_path = finish_report(folder)
            kept = sum(1 for v in full_assignments.values() if v == 'keep')
            deleted = sum(1 for v in full_assignments.values() if v == 'delete')
            imgs = sum(1 for v in full_assignments.values() if v == 'images')
            logger.info(f'הושלם. נשמרו: {kept}, נמחקו: {deleted}, תמונות: {imgs}')
            msg = (f'הקובץ נוצר בהצלחה!\n\n'
                   f'ראשי: {main_output}\n')
            if imgs:
                msg += f'תמונות: {images_output}\n'
            if deleted:
                msg += f'נמחקו: {deleted_output}\n'
            if report_path:
                msg += f'\nדוח: {report_path}'
            self.root.after(0, lambda: messagebox.showinfo(_bidi('הושלם'), _bidi(msg)))

        except Exception as e:
            logger.error(f'שגיאה בבניית DOCX: {e}')
            from .report import finish_report
            finish_report(folder)
            self.root.after(0, lambda: messagebox.showerror(_bidi('שגיאה'), str(e)))
        finally:
            self.root.after(0, self._enable_buttons)

    def run(self):
        self.root.mainloop()
