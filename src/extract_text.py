"""Turn the PDFs in data/raw/docs/ into plain text files that Claude can read.

Usage:  python src/extract_text.py

What it does:
  1. Finds every PDF in data/raw/docs/.
  2. Reads the text of each page, keeping table columns lined up.
  3. Saves one .txt file per PDF in data/clean/text/, with a marker before each page.
It prints a small report, so you can spot a PDF that came out empty.
"""
import logging
from pathlib import Path

import pdfplumber

# Some PDFs have slightly broken fonts. The text still comes out fine, so hide those warnings.
logging.getLogger("pdfminer").setLevel(logging.ERROR)

# ---------- Settings ----------

PDF_DIR = Path("data/raw/docs")
TEXT_DIR = Path("data/clean/text")

# A page with fewer characters than this is probably a photo, a map or a blank page.
MIN_PAGE_CHARS = 50


# ---------- Small helper functions ----------

def tidy(text):
    """Remove spaces at the end of each line, and drop empty lines."""
    lines = [line.rstrip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def is_nearly_empty(text):
    """True if a page has too little text to be useful."""
    # (1 line): return True if `text` is shorter than MIN_PAGE_CHARS.
    return len(text) < MIN_PAGE_CHARS


# ---------- The main steps ----------

def read_pages(pdf_path):
    """Return a list with the text of each page: item 0 is page 1, item 1 is page 2, and so on."""
    pages = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            # (2 lines): get this page's text, then add the tidied text to `pages`.
            page_text = page.extract_text(layout=True) or ""
            pages.append(tidy(page_text))
    return pages


def join_pages(pages):
    """Join the pages into one string, with a marker like '=== PAGE 3 ===' before each one."""
    parts = []
    for number, text in enumerate(pages, start=1):
        # (2 lines): add the page marker to `parts`, then add the page's text.
        parts.append(f"=== PAGE {number} ===")
        parts.append(text)
    return "\n".join(parts)


def main():
    pdf_paths = sorted(PDF_DIR.glob("*.pdf"))
    if not pdf_paths:
        print(f"No PDFs found in {PDF_DIR}. Check the folder.")
        return

    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"{'file':<34} {'pages':>5} {'empty':>5} {'characters':>10}")

    for pdf_path in pdf_paths:
        pages = read_pages(pdf_path)
        empty = sum(is_nearly_empty(text) for text in pages)
        full_text = join_pages(pages)

        text_path = TEXT_DIR / f"{pdf_path.stem}.txt"
        # (1 line): save full_text to text_path, using utf-8.
        text_path.write_text(full_text, encoding="utf-8")

        print(f"{pdf_path.name:<34} {len(pages):>5} {empty:>5} {len(full_text):>10,}")

    print(f"\nSaved {len(pdf_paths)} text files to {TEXT_DIR}")


if __name__ == "__main__":
    main()
