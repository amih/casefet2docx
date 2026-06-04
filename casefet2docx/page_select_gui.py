"""One-page-at-a-time review GUI with k/d keyboard shortcuts.

k = keep the page, d = delete it. Always advances to the next page.
Returns page_assignments: {(file_path, page_idx): 'keep'|'delete'}.
"""

import logging
import tkinter as tk
from pathlib import Path

from PIL import Image, ImageTk

logger = logging.getLogger(__name__)


class PageSelectWindow:
    def __init__(self, pages: list):
        """pages: list of (file_path, page_idx, PIL.Image, appendix_letter, appendix_title)."""
        self.pages = pages
        self.idx = 0
        self.assignments: dict = {}
        self.confirmed = False
        self.root = None
        self._photo_ref = None

    def run(self) -> tuple[dict, bool]:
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

        self.root.title('Casefet2Docx — Page select (k=keep, d=delete)')
        try:
            self.root.state('zoomed')
        except tk.TclError:
            try:
                self.root.attributes('-zoomed', True)
            except tk.TclError:
                self.root.geometry('1000x1200')

        # Status bar at top
        self.status_label = tk.Label(
            self.root, text='', font=('Arial', 14, 'bold'),
            bg='#2c3e50', fg='white', pady=8,
        )
        self.status_label.pack(fill=tk.X)

        # Instructions
        tk.Label(
            self.root,
            text='k = keep  |  d = delete this + all trailing pages of same PDF  |  ←/→ or n/p = navigate (no change)  |  Esc = cancel',
            font=('Arial', 11), bg='#34495e', fg='#ecf0f1', pady=4,
        ).pack(fill=tk.X)

        # Image canvas
        self.canvas = tk.Label(self.root, bg='#fafafa', anchor='center')
        self.canvas.pack(fill=tk.BOTH, expand=True)

        # Key bindings
        self.root.bind('<Key-k>', self._keep)
        self.root.bind('<Key-K>', self._keep)
        self.root.bind('<Key-d>', self._delete)
        self.root.bind('<Key-D>', self._delete)
        self.root.bind('<Left>', self._prev)
        self.root.bind('<Right>', self._next)
        self.root.bind('<Key-n>', self._next)
        self.root.bind('<Key-p>', self._prev)
        self.root.bind('<Escape>', self._cancel)
        self.root.protocol('WM_DELETE_WINDOW', self._cancel)

        # Re-render on resize
        self.root.bind('<Configure>', self._on_resize)
        self._last_size = (0, 0)

        self.root.update_idletasks()
        self._show_current()
        if self._owns_mainloop:
            self.root.mainloop()
        else:
            self.root.focus_force()
            self.root.grab_set()
            self.root.wait_window()
        return self.assignments, self.confirmed

    def _show_current(self):
        if not (0 <= self.idx < len(self.pages)):
            return
        file_path, page_idx, img, letter, title = self.pages[self.idx]

        # Fit image to canvas
        self.root.update_idletasks()
        cw = max(self.canvas.winfo_width(), 400)
        ch = max(self.canvas.winfo_height(), 400)
        scaled = self._fit(img, cw - 20, ch - 20)
        self._photo_ref = ImageTk.PhotoImage(scaled)
        self.canvas.configure(image=self._photo_ref)

        current_mark = self.assignments.get((file_path, page_idx), '—')
        kept = sum(1 for v in self.assignments.values() if v == 'keep')
        deleted = sum(1 for v in self.assignments.values() if v == 'delete')
        total = len(self.pages)
        self.status_label.configure(
            text=(f'Page {self.idx + 1}/{total}   |   '
                  f'{Path(file_path).name}  p.{page_idx + 1}   |   '
                  f'appx {letter} — {title}   |   '
                  f'mark: {current_mark}   |   kept: {kept}  deleted: {deleted}')
        )

    @staticmethod
    def _fit(img: Image.Image, max_w: int, max_h: int) -> Image.Image:
        if img.width == 0 or img.height == 0:
            return img
        ratio = min(max_w / img.width, max_h / img.height, 1.0)
        if ratio >= 1.0:
            return img
        w = max(int(img.width * ratio), 1)
        h = max(int(img.height * ratio), 1)
        return img.resize((w, h), Image.LANCZOS)

    def _on_resize(self, event):
        if event.widget is not self.root:
            return
        size = (self.root.winfo_width(), self.root.winfo_height())
        if size == self._last_size:
            return
        self._last_size = size
        self._show_current()

    def _keep(self, _event=None):
        if self.idx >= len(self.pages):
            return
        fp, pi, *_ = self.pages[self.idx]
        self.assignments[(fp, pi)] = 'keep'
        self._advance()

    def _delete(self, _event=None):
        """Delete the current page AND every trailing page of the SAME PDF.

        For many case PDFs only the first page matters and the rest are
        irrelevant trailing pages, so one 'd' on the first unwanted page
        skips the entire remainder of that file."""
        if self.idx >= len(self.pages):
            return
        fp, pi, *_ = self.pages[self.idx]
        # Mark this page and all later pages of the same file as delete.
        n = 0
        for ofp, opi, *_ in self.pages:
            if ofp == fp and opi >= pi:
                self.assignments[(ofp, opi)] = 'delete'
                n += 1
        if n > 1:
            logger.info(f'deleted {n} pages of {Path(fp).name} (p.{pi + 1}+)')
        # Advance past every page we just deleted for this file.
        self.idx += 1
        while self.idx < len(self.pages):
            ofp, opi, *_ = self.pages[self.idx]
            if ofp == fp and opi >= pi:
                self.idx += 1
            else:
                break
        if self.idx >= len(self.pages):
            for fp2, pi2, *_ in self.pages:
                self.assignments.setdefault((fp2, pi2), 'keep')
            self.confirmed = True
            self.root.destroy()
            return
        self._show_current()

    def _advance(self):
        self.idx += 1
        if self.idx >= len(self.pages):
            # Fill in any unmarked pages as 'keep' by default
            for fp, pi, *_ in self.pages:
                self.assignments.setdefault((fp, pi), 'keep')
            self.confirmed = True
            self.root.destroy()
            return
        self._show_current()

    def _next(self, _event=None):
        if self.idx + 1 < len(self.pages):
            self.idx += 1
            self._show_current()

    def _prev(self, _event=None):
        if self.idx > 0:
            self.idx -= 1
            self._show_current()

    def _cancel(self, _event=None):
        self.confirmed = False
        self.root.destroy()


def collect_surviving_pages(config: dict, folder_path: str, dpi: int,
                            page_classifications: dict = None) -> list:
    """Return ordered list of (file_path, page_idx, PIL.Image, letter, title)
    for every page that would appear in the MAIN output given the current
    config. Skips pages already excluded and (when page_classifications is
    provided) any page classified as image-only — those are routed to the
    images document and should not appear in the k/d review."""
    from .config import normalize_file_entry, resolve_files
    from .converter import file_to_images

    out = []
    for appendix in config['appendices']:
        letter = appendix['letter']
        title = appendix['title']
        for entry in appendix['files']:
            filename, excl = normalize_file_entry(entry)
            excl_set = set(excl or [])
            resolved = resolve_files({'files': [entry]}, folder_path)
            if len(resolved) != 1:
                continue
            file_path, _ = resolved[0]
            try:
                images = file_to_images(file_path, dpi)
            except Exception as e:
                logger.warning(f'render failed for {file_path}: {e}')
                continue
            for idx, img in enumerate(images):
                if idx in excl_set:
                    continue
                if page_classifications is not None:
                    has_text = page_classifications.get((file_path, idx), True)
                    if not has_text:
                        continue
                out.append((file_path, idx, img, letter, title))
    return out
