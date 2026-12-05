"""PDF helpers — slice a page range locally so we upload only a small file to the parser."""
import io

from pypdf import PdfReader, PdfWriter


def page_count(file_bytes: bytes) -> int | None:
    """Number of pages in a PDF, or None if it isn't a parseable PDF (e.g. an image upload)."""
    try:
        return len(PdfReader(io.BytesIO(file_bytes)).pages)
    except Exception:  # noqa: BLE001 — not a PDF / unreadable → caller treats as no page count
        return None


def slice_pdf(file_bytes: bytes, page_start: int, page_end: int) -> bytes:
    """Return a PDF containing only pages page_start..page_end (1-indexed, inclusive)."""
    reader = PdfReader(io.BytesIO(file_bytes))
    total = len(reader.pages)
    lo, hi = max(1, page_start), min(total, page_end)
    writer = PdfWriter()
    for i in range(lo - 1, hi):
        writer.add_page(reader.pages[i])
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
