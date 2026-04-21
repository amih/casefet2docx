"""Email (.eml) and HTML parsing/rendering.

Renders an email's headers and body as one or more PIL Images (A4 pages)
and extracts attachments to a temporary directory. Attachments are
processed downstream as if they were regular input files.
"""

import atexit
import email
import hashlib
import html as html_lib
import io
import logging
import re
import shutil
import tempfile
from email import policy
from pathlib import Path

from PIL import Image

from .constants import DEFAULT_DPI

logger = logging.getLogger(__name__)

# Track temp dirs created for attachment extraction; cleaned up at process exit.
_TEMP_DIRS: list[Path] = []

# Cross-email attachment dedup: the same forwarded file often appears in many
# emails in a case folder. Keyed by SHA256 of the raw bytes → first extracted
# path. Subsequent appearances reuse the same Path so downstream rendering
# and page-count caches all share one result.
_ATTACHMENT_BY_HASH: dict[str, Path] = {}

# Extensions we know how to convert to images downstream.
_PROCESSABLE_ATTACHMENT_EXTS = {
    '.pdf', '.jpeg', '.jpg', '.png', '.tiff', '.tif', '.bmp',
    '.eml', '.html', '.htm',
}


def _new_tempdir() -> Path:
    d = Path(tempfile.mkdtemp(prefix="casefet_eml_"))
    _TEMP_DIRS.append(d)
    return d


@atexit.register
def _cleanup_tempdirs():
    for d in _TEMP_DIRS:
        shutil.rmtree(d, ignore_errors=True)


def _decode_field(value) -> str:
    """Return a header value as a plain string, handling bytes/None."""
    if value is None:
        return ''
    return str(value)


def parse_eml(eml_path: str) -> dict:
    """Parse an .eml file and extract headers, body, and attachments.

    Attachments are saved to a temp dir and returned as a list of Paths.
    """
    with open(eml_path, 'rb') as f:
        msg = email.message_from_binary_file(f, policy=policy.default)

    headers = {
        'from': _decode_field(msg.get('From', '')),
        'to': _decode_field(msg.get('To', '')),
        'cc': _decode_field(msg.get('Cc', '')),
        'subject': _decode_field(msg.get('Subject', '')),
        'date': _decode_field(msg.get('Date', '')),
    }

    body_html = None
    body_text = None
    try:
        html_part = msg.get_body(preferencelist=('html',))
        if html_part is not None:
            body_html = html_part.get_content()
    except Exception as e:
        logger.warning(f"Failed to extract HTML body from {eml_path}: {e}")
    try:
        text_part = msg.get_body(preferencelist=('plain',))
        if text_part is not None:
            body_text = text_part.get_content()
    except Exception as e:
        logger.warning(f"Failed to extract text body from {eml_path}: {e}")

    att_dir = _new_tempdir()
    attachments: list[Path] = []
    seen_hashes: set[str] = set()
    for i, part in enumerate(msg.iter_attachments()):
        try:
            filename = part.get_filename() or f"attachment_{i}"
            safe_name = _sanitize_filename(filename)
            data = part.get_content()
            if isinstance(data, str):
                data = data.encode('utf-8')
            elif not isinstance(data, (bytes, bytearray)):
                data = bytes(data)
            h = hashlib.sha256(data).hexdigest()
            if h in seen_hashes:
                continue
            seen_hashes.add(h)
            # Cross-email dedup: reuse the first-extracted path for identical
            # bytes so rendering/classification caches hit and the attachment
            # isn't rendered N times across forwarded mail threads.
            existing = _ATTACHMENT_BY_HASH.get(h)
            if existing is not None and existing.exists():
                attachments.append(existing)
                continue
            out = att_dir / safe_name
            n = 1
            while out.exists():
                stem = Path(safe_name).stem
                suf = Path(safe_name).suffix
                out = att_dir / f"{stem}_{n}{suf}"
                n += 1
            out.write_bytes(bytes(data))
            _ATTACHMENT_BY_HASH[h] = out
            attachments.append(out)
        except Exception as e:
            logger.warning(f"Failed to extract attachment #{i} from {eml_path}: {e}")

    return {
        **headers,
        'body_html': body_html,
        'body_text': body_text,
        'attachments': attachments,
    }


_UNSAFE_CHARS = re.compile(r'[\x00-\x1f/\\]+')


def _sanitize_filename(name: str) -> str:
    name = _UNSAFE_CHARS.sub('_', name).strip()
    if len(name) > 180:
        stem, dot, ext = name.rpartition('.')
        if dot:
            name = stem[:160] + dot + ext[:15]
        else:
            name = name[:180]
    return name or 'attachment'


def _strip_html_body(html: str) -> str:
    """Extract the inner contents of <body> from an HTML document; strip
    <script>/<style> and inline <img src="cid:..."> that fitz can't load."""
    # Remove comments
    html = re.sub(r'<!--.*?-->', '', html, flags=re.DOTALL)
    # Remove script and style blocks
    html = re.sub(r'<script\b[^>]*>.*?</script>', '', html,
                  flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r'<style\b[^>]*>.*?</style>', '', html,
                  flags=re.DOTALL | re.IGNORECASE)
    # Drop inline cid: images (Story can't resolve them)
    html = re.sub(r'<img\b[^>]*\bsrc\s*=\s*["\']cid:[^"\']*["\'][^>]*/?>',
                  '', html, flags=re.IGNORECASE)
    # Extract body inner if present
    m = re.search(r'<body\b[^>]*>(.*?)</body>', html,
                  flags=re.DOTALL | re.IGNORECASE)
    if m:
        return m.group(1)
    # No <body>, assume we got a fragment
    return html


def _build_email_html(parsed: dict) -> str:
    """Build an HTML representation of the email for rendering."""
    esc = html_lib.escape

    def row(label, value):
        if not value:
            return ''
        return (
            f'<p style="margin: 3px 0;"><b>{esc(label)}</b> {esc(value)}</p>'
        )

    att_list = ''
    if parsed['attachments']:
        items = ''.join(
            f'<li>{esc(p.name)}</li>' for p in parsed['attachments']
        )
        att_list = (
            f'<p style="margin-top:12px;"><b>קבצים מצורפים:</b></p>'
            f'<ul>{items}</ul>'
        )

    body_html = parsed.get('body_html')
    body_text = parsed.get('body_text')
    if body_html:
        body_block = f'<div>{_strip_html_body(body_html)}</div>'
    elif body_text:
        body_block = (
            '<pre style="white-space: pre-wrap; font-family: sans-serif;'
            ' font-size: 10pt; margin:0;">'
            f'{esc(body_text)}</pre>'
        )
    else:
        body_block = '<p><i>(ללא תוכן)</i></p>'

    return f"""<html dir="rtl"><body style="font-family: sans-serif; direction: rtl; font-size: 10pt;">
<h2 style="margin:0 0 8px 0;">דוא״ל</h2>
<div style="margin-bottom: 10px;">
{row('מאת:', parsed['from'])}
{row('אל:', parsed['to'])}
{row('עותק:', parsed['cc'])}
{row('תאריך:', parsed['date'])}
{row('נושא:', parsed['subject'])}
</div>
<hr>
{body_block}
{att_list}
</body></html>"""


def _plain_text_html(parsed: dict) -> str:
    """Fallback renderer — plain text only, no HTML body."""
    esc = html_lib.escape
    parts = []
    for label, key in (('מאת:', 'from'), ('אל:', 'to'), ('עותק:', 'cc'),
                       ('תאריך:', 'date'), ('נושא:', 'subject')):
        v = parsed.get(key, '')
        if v:
            parts.append(f'<p><b>{esc(label)}</b> {esc(v)}</p>')
    body = parsed.get('body_text') or ''
    if not body and parsed.get('body_html'):
        body = re.sub(r'<[^>]+>', '', parsed['body_html'])
        body = html_lib.unescape(body)
    if body:
        parts.append(
            '<pre style="white-space: pre-wrap; font-family: sans-serif;'
            ' font-size: 10pt;">'
            f'{esc(body)}</pre>'
        )
    if parsed['attachments']:
        items = ''.join(
            f'<li>{esc(p.name)}</li>' for p in parsed['attachments']
        )
        parts.append(f'<p><b>קבצים מצורפים:</b></p><ul>{items}</ul>')
    return (
        '<html dir="rtl"><body style="font-family: sans-serif;'
        ' direction: rtl; font-size: 10pt;">'
        '<h2>דוא״ל</h2>' + ''.join(parts) + '</body></html>'
    )


def render_html_to_images(html: str, dpi: int = DEFAULT_DPI) -> list:
    """Render HTML content to a list of PIL Images (one per A4 page)."""
    import fitz

    W, H = 595, 842  # A4 points
    MEDIABOX = fitz.Rect(0, 0, W, H)
    WHERE = MEDIABOX + (36, 36, -36, -36)

    buf = io.BytesIO()
    writer = fitz.DocumentWriter(buf)
    story = fitz.Story(html=html)
    more = 1
    pages = 0
    max_pages = 100
    while more and pages < max_pages:
        dev = writer.begin_page(MEDIABOX)
        more, _ = story.place(WHERE)
        story.draw(dev, None)
        writer.end_page()
        pages += 1
    writer.close()

    doc = fitz.open(stream=buf.getvalue(), filetype='pdf')
    images = []
    for p in doc:
        pix = p.get_pixmap(dpi=dpi)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        images.append(img)
    doc.close()
    return images


def render_email_body(parsed: dict, dpi: int = DEFAULT_DPI) -> list:
    """Render the email's header+body block as PIL Images (no attachments).
    Falls back to a plain-text layout if the full HTML body fails to render."""
    try:
        return render_html_to_images(_build_email_html(parsed), dpi=dpi)
    except Exception as e:
        logger.warning(f"HTML email render failed, falling back: {e}")
        try:
            return render_html_to_images(_plain_text_html(parsed), dpi=dpi)
        except Exception as e2:
            logger.error(f"Plain-text email render also failed: {e2}")
            return []


def processable_attachments(parsed: dict, source_path: str) -> list[Path]:
    """Filter attachments to those with an extension we can render."""
    ok = []
    for att in parsed['attachments']:
        ext = att.suffix.lower()
        if ext in _PROCESSABLE_ATTACHMENT_EXTS:
            ok.append(att)
        else:
            logger.info(f"Skipping unsupported attachment: {att.name}")
            from .report import get_report
            report = get_report()
            if report:
                report.add_skipped(
                    str(att),
                    f"Attachment from {Path(source_path).name}: "
                    f"unsupported type {ext}",
                )
    return ok


def eml_to_images(eml_path: str, dpi: int = DEFAULT_DPI) -> list:
    """Render a .eml file as PIL Images: email page(s) then attachment pages."""
    from .converter import file_to_images  # local import avoids circular

    try:
        parsed = parse_eml(eml_path)
    except Exception as e:
        logger.error(f"Failed to parse eml {eml_path}: {e}")
        from .report import get_report
        report = get_report()
        if report:
            report.add_skipped(eml_path, f"Failed to parse email: {e}")
        return []

    images = render_email_body(parsed, dpi=dpi)
    if not images:
        from .report import get_report
        report = get_report()
        if report:
            report.add_skipped(eml_path, "Email render failed")

    for att in processable_attachments(parsed, eml_path):
        try:
            images.extend(file_to_images(str(att), dpi=dpi))
        except Exception as e:
            logger.warning(f"Failed to render attachment {att.name}: {e}")

    return images


def html_to_images(html_path: str, dpi: int = DEFAULT_DPI) -> list:
    """Render a standalone .html file as PIL Images."""
    with open(html_path, 'rb') as f:
        data = f.read()
    for enc in ('utf-8', 'cp1255', 'iso-8859-8'):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = data.decode('utf-8', errors='replace')
    try:
        return render_html_to_images(text, dpi=dpi)
    except Exception as e:
        logger.warning(f"HTML render failed for {html_path}: {e}")
        # Strip tags and re-render as plain text
        stripped = html_lib.unescape(re.sub(r'<[^>]+>', '', text))
        safe = (
            '<html dir="rtl"><body style="font-family: sans-serif;'
            ' direction: rtl; font-size: 10pt;">'
            f'<pre style="white-space: pre-wrap;">{html_lib.escape(stripped)}</pre>'
            '</body></html>'
        )
        return render_html_to_images(safe, dpi=dpi)


def eml_body_text_for_ocr(eml_path: str) -> str:
    """Extract email subject + body (plain text) for keyword categorization."""
    try:
        parsed = parse_eml(eml_path)
    except Exception:
        return ''
    parts = [parsed.get('subject', '')]
    txt = parsed.get('body_text') or ''
    if not txt and parsed.get('body_html'):
        txt = re.sub(r'<[^>]+>', ' ', parsed['body_html'])
        txt = html_lib.unescape(txt)
    parts.append(txt)
    return '\n'.join(p for p in parts if p)
