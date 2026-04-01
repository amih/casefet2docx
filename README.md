# Casefet2Docx

Compile case document folders (PDFs + images) into a formatted Hebrew DOCX with appendix separator pages, table of contents, and page numbers — matching Israeli legal filing format.

## What It Does

Takes a folder of case documents:
```
folder/
  0_חידוש_19_12_2021...pdf
  3_א.על_הגשת_תביעה_01_09_2022...pdf
  16_רשיון_רכב_21_11_2022...jpeg
  ...
```

Produces a DOCX with:
1. **Table of contents** (תוכן עניינים) — RTL table with appendix names and page ranges
2. **Separator pages** for each appendix — "נספח א", "נספח ב", etc. with titles
3. **Document pages** — each PDF page / image embedded as a full-page image
4. **Page numbers** — bottom center on every page

## Install

### Linux (Ubuntu/Debian)

```bash
# System dependencies
sudo apt install tesseract-ocr tesseract-ocr-heb

# Python setup
cd casefet2docx
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### Windows

1. Install Python 3.10+ from [python.org](https://www.python.org/downloads/)
2. Install Tesseract OCR from [UB Mannheim builds](https://github.com/UB-Mannheim/tesseract/wiki) — select Hebrew language during install
3. Add Tesseract to your PATH (e.g. `C:\Program Files\Tesseract-OCR`)

```cmd
cd casefet2docx
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

## Usage

### Basic (interactive)

```bash
python -m casefet2docx /path/to/documents/folder
```

This will:
1. Scan all PDFs and images in the folder
2. OCR the first page of each to auto-categorize into appendix groups
3. Save a `casefet_config.json` in the folder and open it for review
4. Wait for you to edit and press Enter
5. Build the DOCX

### With page offset

If the appendix bundle starts at page 4 (after a 3-page lawsuit document):

```bash
python -m casefet2docx /path/to/folder --start-page 4
```

### Skip interactive review

```bash
python -m casefet2docx /path/to/folder --auto
```

### Use existing config

```bash
python -m casefet2docx /path/to/folder -c my_config.json
```

### Custom output path

```bash
python -m casefet2docx /path/to/folder -o /path/to/output.docx
```

### Skip OCR (faster, uses filename-only categorization)

```bash
python -m casefet2docx /path/to/folder --no-ocr
```

### GUI mode (folder picker dialog)

```bash
python -m casefet2docx --gui
```

### All options

```
python -m casefet2docx [-h] [-c CONFIG] [-o OUTPUT] [--start-page N]
                       [--dpi DPI] [--auto] [--no-ocr] [--gui] [folder]

Arguments:
  folder              Input folder containing PDFs and images

Options:
  -c, --config PATH   Path to existing config JSON
  -o, --output PATH   Output DOCX file path
  --start-page N      Starting page number (default: 1)
  --dpi DPI           Image render DPI (default: 150)
  --auto              Skip interactive config review
  --no-ocr            Disable OCR-based categorization
  --gui               Launch GUI folder picker
```

## Config JSON Format

The config file defines how documents are grouped into appendices:

```json
{
  "starting_page": 4,
  "appendices": [
    {
      "letter": "א",
      "title": "רשימת הפוליסה ורישיון רכב",
      "files": [
        "0_חידוש_19_12_20210900232a872e5281.pdf",
        "16_רשיון_רכב_21_11_20220900232a879e98e7.jpeg"
      ]
    },
    {
      "letter": "ב",
      "title": "טופס דיווח על התאונה, אישור משטרה",
      "files": [
        "3_א.על_הגשת_תביעה_01_09_20220900232a8785e483.pdf"
      ]
    }
  ]
}
```

### Fields

| Field | Description |
|-------|-------------|
| `starting_page` | Page number for the first page of the output (TOC page) |
| `appendices` | Array of appendix groups |
| `letter` | Hebrew letter for the appendix (א, ב, ג...) |
| `title` | Description shown on the separator page and in the TOC |
| `files` | List of filenames (exact) or glob patterns matching files in the folder |

### File patterns

Files can be specified as exact filenames or glob patterns:

```json
"files": [
  "0_חידוש_19_12_20210900232a872e5281.pdf",
  "16_רשיון*.jpeg",
  "*.png"
]
```

## Auto-Categorization

When no config exists, the program automatically categorizes documents using:

1. **Filename analysis** — extracts Hebrew description from the filename pattern `NUMBER_DESCRIPTION_DATE_HASH.ext`
2. **OCR** (optional) — reads the first page of each document to identify content type

Documents are grouped into standard Israeli legal categories:
- פוליסה / רשימה (policy)
- רישיון רכב (vehicle license)
- טופס הודעה / דיווח (accident report)
- אישור משטרה (police report)
- חוו"ד שמאי (appraiser opinion)
- חשבונית (invoice)
- הוראות תשלום (payment instructions)
- תכתובות (correspondence)
- תצהיר (affidavit)
- יפוי כח (power of attorney)

The auto-generated config is always saved for review before building.

## Supported File Types

- PDF (`.pdf`) — all pages converted to images
- JPEG (`.jpeg`, `.jpg`)
- PNG (`.png`)
- TIFF (`.tiff`, `.tif`)
- BMP (`.bmp`)

## Troubleshooting

### "tesseract is not installed or not in PATH"

Install Tesseract OCR with Hebrew language support:
- **Linux**: `sudo apt install tesseract-ocr tesseract-ocr-heb`
- **Windows**: Download from [UB Mannheim](https://github.com/UB-Mannheim/tesseract/wiki), ensure it's in PATH

Or skip OCR with `--no-ocr`.

### Hebrew text appears reversed or garbled

The DOCX uses RTL (right-to-left) formatting. Open in:
- Microsoft Word (best RTL support)
- LibreOffice Writer (good RTL support)
- Google Docs (upload the DOCX)

### Large output file

Reduce DPI: `--dpi 100` (default is 150). This reduces image quality but significantly shrinks file size.

### Corrupt or password-protected PDFs

The program logs warnings for unreadable files and inserts placeholder pages. Check the console output for errors.

### "David" font not available

The program uses the "David" Hebrew font. If unavailable, it falls back to "Arial". For best results on Linux, install Hebrew fonts:

```bash
sudo apt install fonts-culmus
```
