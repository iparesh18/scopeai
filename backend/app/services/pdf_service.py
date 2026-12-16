"""Reads text out of uploaded PDF files with pypdf (like using the pdf-parse package in Node)."""

import io

from pypdf import PdfReader


# ---------------------------------------------------------------------------
# extract_text_from_pdf
# How it works:
#   1. Wraps the uploaded bytes so pypdf can read them like a file.
#   2. Goes page by page and pulls out the text.
#   3. Joins all pages together. Returns "" if nothing readable was found
#      (for example, a scanned image with no real text in it).
#   If the bytes aren't a real PDF, pypdf raises an error — the controller catches it.
# ---------------------------------------------------------------------------
def extract_text_from_pdf(file_bytes):
    # io.BytesIO wraps raw bytes so they act like an open file — like Buffer.from(...) in Node
    reader = PdfReader(io.BytesIO(file_bytes))

    page_texts = []
    for page in reader.pages:
        page_text = page.extract_text() or ""  # Scanned/image pages return None, so fall back to ""
        page_texts.append(page_text)

    return "\n".join(page_texts).strip()
