"""Intermediate page review GUI — reorder, remove, transfer pages between documents."""

import logging
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from PIL import Image, ImageTk

from .constants import DEFAULT_DPI, FONT_HEBREW, FONT_FALLBACK
from .converter import file_to_images
from .gui import _enable_hidpi, _bidi

logger = logging.getLogger(__name__)

THUMB_DPI = 72
THUMB_WIDTH = 800
THUMB_CROP_RATIO = 0.33  # top 33% of page
THUMBS_PER_ROW = 1


def _get_font():
    """Return best available Hebrew font."""
    import tkinter.font as tkfont
    families = tkfont.families()
    if FONT_HEBREW in families:
        return FONT_HEBREW
    return FONT_FALLBACK


def _render_thumbnail(img: Image.Image) -> Image.Image:
    """Crop to top 15% and scale to thumbnail width."""
    crop_h = max(int(img.height * THUMB_CROP_RATIO), 1)
    cropped = img.crop((0, 0, img.width, crop_h))
    aspect = cropped.width / max(cropped.height, 1)
    thumb_h = max(int(THUMB_WIDTH / aspect), 1)
    return cropped.resize((THUMB_WIDTH, thumb_h), Image.LANCZOS)


class PageItem:
    """A single page with its metadata and thumbnail."""

    def __init__(self, file_path: str, page_idx: int, appendix_letter: str,
                 appendix_title: str, has_text: bool, thumb: Image.Image):
        self.file_path = file_path
        self.page_idx = page_idx
        self.appendix_letter = appendix_letter
        self.appendix_title = appendix_title
        self.has_text = has_text
        self.thumb = thumb
        self.tk_thumb = None  # set when displayed

    @property
    def key(self):
        return (self.file_path, self.page_idx)

    def label(self):
        name = Path(self.file_path).name
        if self.page_idx > 0:
            return f"{name} p.{self.page_idx + 1}"
        return name


class PagePanel(tk.Frame):
    """A scrollable panel showing page thumbnails with reorder support."""

    def __init__(self, parent, title: str, pages: list,
                 on_transfer=None, grouped=True):
        super().__init__(parent)
        self.pages = list(pages)
        self.on_transfer = on_transfer
        self.grouped = grouped
        self._photo_refs = []  # prevent GC of PhotoImage objects

        # Title bar with count
        font = _get_font()
        title_frame = tk.Frame(self, bg='#2c3e50')
        title_frame.pack(fill=tk.X, padx=0, pady=(0, 5))

        self.title_label = tk.Label(title_frame, text=title, font=(font, 13, 'bold'),
                                     anchor='e', bg='#2c3e50', fg='white',
                                     padx=10, pady=6)
        self.title_label.pack(side=tk.RIGHT)

        self.count_label = tk.Label(title_frame, text=_bidi(f'{len(pages)} עמודים'),
                                     font=(font, 11), anchor='w',
                                     bg='#2c3e50', fg='#bdc3c7', padx=10)
        self.count_label.pack(side=tk.LEFT)

        # Scrollable area using a Text widget (more reliable than Canvas for embedding)
        scroll_frame = tk.Frame(self)
        scroll_frame.pack(fill=tk.BOTH, expand=True)

        self.scrollbar = ttk.Scrollbar(scroll_frame, orient=tk.VERTICAL)
        self.scrollbar.pack(side=tk.LEFT, fill=tk.Y)

        self.text_area = tk.Text(scroll_frame, wrap=tk.WORD, state='disabled',
                                  bg='white', cursor='arrow',
                                  yscrollcommand=self.scrollbar.set)
        self.text_area.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.scrollbar.config(command=self.text_area.yview)

        # Mousewheel scrolling
        self.text_area.bind('<Enter>', self._bind_mousewheel)
        self.text_area.bind('<Leave>', self._unbind_mousewheel)

        self._render_pages()

    def _bind_mousewheel(self, event):
        self.text_area.bind_all('<MouseWheel>', self._on_mousewheel)
        self.text_area.bind_all('<Button-4>', self._on_mousewheel)
        self.text_area.bind_all('<Button-5>', self._on_mousewheel)
        # Small arrow-key steps (fraction of a page)
        self.text_area.bind_all('<Up>', lambda e: self.text_area.yview_moveto(
            max(0.0, self.text_area.yview()[0] - 0.0125)))
        self.text_area.bind_all('<Down>', lambda e: self.text_area.yview_moveto(
            min(1.0, self.text_area.yview()[0] + 0.0125)))
        # Page up/down = exactly one page
        self.text_area.bind_all('<Prior>', lambda e: self.text_area.yview_scroll(-1, 'pages'))
        self.text_area.bind_all('<Next>', lambda e: self.text_area.yview_scroll(1, 'pages'))
        self.text_area.focus_set()

    def _unbind_mousewheel(self, event):
        self.text_area.unbind_all('<MouseWheel>')
        self.text_area.unbind_all('<Button-4>')
        self.text_area.unbind_all('<Button-5>')
        self.text_area.unbind_all('<Up>')
        self.text_area.unbind_all('<Down>')
        self.text_area.unbind_all('<Prior>')
        self.text_area.unbind_all('<Next>')

    def _on_mousewheel(self, event):
        if event.num == 4:
            self.text_area.yview_scroll(-1, 'units')
        elif event.num == 5:
            self.text_area.yview_scroll(1, 'units')
        else:
            self.text_area.yview_scroll(max(-1, min(1, int(-1 * (event.delta / 120)))), 'units')

    def _render_pages(self):
        self._photo_refs.clear()
        self.text_area.configure(state='normal')
        self.text_area.delete('1.0', tk.END)

        if self.grouped:
            self._render_grouped()
        else:
            self._render_flat()

        self.text_area.configure(state='disabled')
        self.count_label.configure(text=_bidi(f'{len(self.pages)} עמודים'))

    # Palette: (header_fg, header_bg, page_tint)
    SECTION_COLORS = [
        ('#ffffff', '#1a5276', '#d6eaf8'),  # blue
        ('#ffffff', '#6c3483', '#e8daef'),  # purple
        ('#ffffff', '#117a65', '#d1f2eb'),  # teal
        ('#ffffff', '#b9770e', '#fdebd0'),  # amber
        ('#ffffff', '#922b21', '#fadbd8'),  # crimson
        ('#ffffff', '#1e8449', '#d4efdf'),  # green
        ('#ffffff', '#7e5109', '#f6ddcc'),  # brown
    ]

    def _render_grouped(self):
        """Render pages grouped by appendix."""
        font = _get_font()
        current_appendix = None
        col = 0

        # Pre-count pages per appendix
        appendix_counts: dict[tuple, int] = {}
        for page in self.pages:
            key = (page.appendix_letter, page.appendix_title)
            appendix_counts[key] = appendix_counts.get(key, 0) + 1

        section_idx = -1
        page_tint = self.SECTION_COLORS[0][2]
        for i, page in enumerate(self.pages):
            appendix_key = (page.appendix_letter, page.appendix_title)
            if appendix_key != current_appendix:
                current_appendix = appendix_key
                section_idx += 1
                if i > 0:
                    self.text_area.insert(tk.END, '\n')
                count = appendix_counts[appendix_key]
                header_text = _bidi(f'נספח {page.appendix_letter} — {page.appendix_title}  ({count} עמודים)') + '\n'
                tag = f'header_{i}'
                self.text_area.insert(tk.END, header_text, tag)
                fg, hdr_bg, page_tint = self.SECTION_COLORS[section_idx % len(self.SECTION_COLORS)]
                self.text_area.tag_configure(tag, font=(font, 14, 'bold'),
                                              foreground=fg, background=hdr_bg,
                                              spacing1=10, spacing3=6,
                                              lmargin1=12, lmargin2=12)
                col = 0

            if col >= THUMBS_PER_ROW:
                self.text_area.insert(tk.END, '\n')
                col = 0

            self._insert_thumb(page, i, section_bg=page_tint)
            col += 1

    def _render_flat(self):
        """Render pages in a flat list."""
        col = 0
        for i, page in enumerate(self.pages):
            if col >= THUMBS_PER_ROW:
                self.text_area.insert(tk.END, '\n')
                col = 0
            self._insert_thumb(page, i)
            col += 1

    def _insert_thumb(self, page, idx, section_bg=None):
        """Insert a thumbnail with buttons into the text widget."""
        bg = section_bg if section_bg else ('#d4edda' if page.has_text else '#f8d7da')
        border_color = '#28a745' if page.has_text else '#dc3545'

        # Outer frame for colored border effect
        frame = tk.Frame(self.text_area, bd=0, bg=border_color, padx=2, pady=2)
        inner = tk.Frame(frame, bg=bg)
        inner.pack(fill=tk.BOTH, expand=True)

        # Render PhotoImage and keep reference
        photo = ImageTk.PhotoImage(page.thumb)
        self._photo_refs.append(photo)
        page.tk_thumb = photo

        img_label = tk.Label(inner, image=photo, bg=bg, cursor='hand2')
        img_label.pack(padx=4, pady=(4, 2))

        text_label = tk.Label(inner, text=page.label(),
                               font=('Arial', 8), wraplength=THUMB_WIDTH,
                               bg=bg, fg='#333')
        text_label.pack(pady=(0, 2))

        # Buttons — clearer labels
        btn_frame = tk.Frame(inner, bg=bg)
        btn_frame.pack(pady=(0, 4))

        btn_style = {'font': ('Arial', 8), 'relief': tk.FLAT, 'cursor': 'hand2'}

        if idx > 0:
            tk.Button(btn_frame, text='\u25c0', width=3, bg='#e8e8e8',
                      command=lambda: self._move_page_and_refresh(idx, idx - 1),
                      **btn_style).pack(side=tk.LEFT, padx=1)
        if idx < len(self.pages) - 1:
            tk.Button(btn_frame, text='\u25b6', width=3, bg='#e8e8e8',
                      command=lambda: self._move_page_and_refresh(idx, idx + 1),
                      **btn_style).pack(side=tk.LEFT, padx=1)
        tk.Button(btn_frame, text='\u2716', width=3, bg='#f5c6cb', fg='#721c24',
                  command=lambda: self._remove_page_and_refresh(idx),
                  **btn_style).pack(side=tk.LEFT, padx=1)

        if self.on_transfer:
            if self.grouped:
                tk.Button(btn_frame, text='\u21e8', width=3, bg='#cce5ff', fg='#004085',
                          command=lambda: self._transfer_page(idx),
                          **btn_style).pack(side=tk.LEFT, padx=1)
            else:
                tk.Button(btn_frame, text='\u21e6', width=3, bg='#cce5ff', fg='#004085',
                          command=lambda: self._transfer_page(idx),
                          **btn_style).pack(side=tk.LEFT, padx=1)

        # Right-click menu
        for widget in (inner, img_label, text_label):
            widget.bind('<Button-3>', lambda e, p=idx: self._show_context_menu(e, p))

        # Insert frame into text widget
        self.text_area.window_create(tk.END, window=frame, padx=4, pady=4)

    def _move_page_and_refresh(self, from_idx, to_idx):
        if 0 <= to_idx < len(self.pages):
            self.pages[from_idx], self.pages[to_idx] = self.pages[to_idx], self.pages[from_idx]
            self._render_pages()

    def _remove_page_and_refresh(self, idx):
        self.pages.pop(idx)
        self._render_pages()

    def _show_context_menu(self, event, idx):
        if self.on_transfer is None:
            return
        menu = tk.Menu(self, tearoff=0)
        if self.grouped:
            menu.add_command(label=_bidi('העבר למסמך תמונות'),
                             command=lambda: self._transfer_page(idx))
        else:
            menu.add_command(label=_bidi('העבר למסמך ראשי'),
                             command=lambda: self._transfer_page(idx))
        menu.add_command(label=_bidi('הסר עמוד'),
                         command=lambda: self._remove_page_and_refresh(idx))
        menu.tk_popup(event.x_root, event.y_root)

    def _transfer_page(self, idx):
        page = self.pages.pop(idx)
        if self.on_transfer:
            self.on_transfer(page)
        self._render_pages()

    def add_page(self, page: PageItem):
        self.pages.append(page)
        self._render_pages()


class PageReviewWindow:
    """Main review window — single or two-panel layout."""

    def __init__(self, config: dict, folder_path: str,
                 page_classifications: dict = None, split_mode: bool = False):
        self.config = config
        self.folder_path = folder_path
        self.split_mode = split_mode
        self.confirmed = False

        # Load all pages as PageItems with thumbnails
        all_pages = self._load_all_pages(page_classifications)

        if split_mode and page_classifications:
            self.text_pages = [p for p in all_pages if p.has_text]
            self.image_pages = [p for p in all_pages if not p.has_text]
        else:
            self.text_pages = all_pages
            self.image_pages = []

        self.root = None

    def _load_all_pages(self, classifications: dict = None) -> list:
        """Load all pages from config as PageItems with thumbnails."""
        from .config import resolve_files

        pages = []
        for appendix in self.config['appendices']:
            file_entries = resolve_files(appendix, self.folder_path)
            logger.info(f"Loading appendix {appendix['letter']}: {len(file_entries)} files")
            for file_path, exclude_pages in file_entries:
                try:
                    ext = Path(file_path).suffix.lower()
                    exclude_set = set(exclude_pages) if ext == '.pdf' else set()
                    imgs = file_to_images(file_path, THUMB_DPI,
                                          exclude_pages if ext == '.pdf' else None)
                    for idx, img in enumerate(imgs):
                        if ext == '.pdf' and idx in exclude_set:
                            continue
                        has_text = True
                        if classifications:
                            has_text = classifications.get((file_path, idx), True)
                        thumb = _render_thumbnail(img)
                        pages.append(PageItem(
                            file_path=file_path,
                            page_idx=idx,
                            appendix_letter=appendix['letter'],
                            appendix_title=appendix['title'],
                            has_text=has_text,
                            thumb=thumb,
                        ))
                except Exception as e:
                    logger.error(f"Failed to load page from {file_path}: {e}")

        logger.info(f"Loaded {len(pages)} pages total")
        return pages

    def run(self) -> bool:
        """Show the review window. Returns True if user confirmed."""
        # Use Toplevel if a Tk root already exists, otherwise create one
        try:
            existing = tk._default_root
        except AttributeError:
            existing = None

        if existing:
            self.root = tk.Toplevel(existing)
            self._owns_mainloop = False
        else:
            self.root = tk.Tk()
            self._owns_mainloop = True

        _enable_hidpi(self.root)
        font = _get_font()
        self.root.title(_bidi('סקירת עמודים — Casefet2Docx'))
        self.root.geometry('1400x900' if self.split_mode else '900x900')
        # Open maximized
        try:
            self.root.state('zoomed')  # Windows / most Linux
        except tk.TclError:
            try:
                self.root.attributes('-zoomed', True)  # fallback
            except tk.TclError:
                pass

        if self.split_mode:
            self._build_two_panel()
        else:
            self._build_single_panel()

        # Bottom bar
        bottom = tk.Frame(self.root)
        bottom.pack(fill=tk.X, padx=10, pady=10, side=tk.BOTTOM)

        # Status bar
        total = len(self.text_pages) + len(self.image_pages)
        status_text = _bidi(f'סה"כ: {total} עמודים')
        if self.split_mode:
            status_text = _bidi(f'טקסט: {len(self.text_pages)}  |  תמונות: {len(self.image_pages)}  |  סה"כ: {total}')
        self.status_label = tk.Label(bottom, text=status_text, font=(font, 10),
                                      fg='#555', anchor='w')
        self.status_label.pack(side=tk.LEFT, padx=5)

        # Buttons
        tk.Button(bottom, text=_bidi('אישור'), font=(font, 12, 'bold'),
                  command=self._on_confirm, width=10,
                  bg='#28a745', fg='white', relief=tk.FLAT,
                  cursor='hand2').pack(side=tk.RIGHT, padx=5)
        tk.Button(bottom, text=_bidi('ביטול'), font=(font, 12),
                  command=self._on_cancel, width=10,
                  relief=tk.FLAT, cursor='hand2').pack(side=tk.RIGHT, padx=5)

        self.root.protocol('WM_DELETE_WINDOW', self._on_cancel)

        if self._owns_mainloop:
            self.root.mainloop()
        else:
            self.root.grab_set()
            self.root.wait_window()

        return self.confirmed

    def _build_single_panel(self):
        self.text_panel = PagePanel(self.root, _bidi('סקירת עמודים'),
                                     self.text_pages, grouped=True)
        self.text_panel.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

    def _build_two_panel(self):
        paned = tk.PanedWindow(self.root, orient=tk.HORIZONTAL, sashwidth=6)
        paned.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        self.text_panel = PagePanel(paned, _bidi('מסמך ראשי (טקסט)'),
                                     self.text_pages,
                                     on_transfer=self._transfer_to_images,
                                     grouped=True)
        self.images_panel = PagePanel(paned, _bidi('מסמך תמונות (ללא טקסט)'),
                                       self.image_pages,
                                       on_transfer=self._transfer_to_text,
                                       grouped=False)

        paned.add(self.images_panel, stretch='always')
        paned.add(self.text_panel, stretch='always')

    def _transfer_to_images(self, page: PageItem):
        page.has_text = False
        self.images_panel.add_page(page)

    def _transfer_to_text(self, page: PageItem):
        page.has_text = True
        self.text_panel.add_page(page)

    def _on_confirm(self):
        self.confirmed = True
        logger.info('מכין קבצי DOCX, אנא המתן...')
        self.root.destroy()

    def _on_cancel(self):
        self.confirmed = False
        self.root.destroy()

    def get_results(self) -> dict:
        assignments = {}
        for page in self.text_panel.pages:
            assignments[page.key] = 'text'
        if self.split_mode and hasattr(self, 'images_panel'):
            for page in self.images_panel.pages:
                assignments[page.key] = 'images'

        images_order = []
        if self.split_mode and hasattr(self, 'images_panel'):
            images_order = [p.key for p in self.images_panel.pages]

        return {
            'page_assignments': assignments,
            'images_order': images_order,
            'text_pages': self.text_panel.pages,
        }
