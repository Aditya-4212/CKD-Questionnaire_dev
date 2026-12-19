"""Word (.docx) and plain-text (.txt, .md) documents: their text, cut into numbered parts that act as pages.

PDFs keep their real pages (services/pdf.py). Other documents have no pages, so their text is cut into parts of
about PART_CHARS characters at paragraph breaks; "page 3" of a Word file means its third part.
"""
import io
from pathlib import Path

PART_CHARS = 3000
SUPPORTED = {".pdf": "PDF", ".docx": "Word", ".txt": "Text", ".md": "Text"}


def kind(filename: str) -> str | None:
    return SUPPORTED.get(Path(filename).suffix.lower())


def extract(data: bytes, filename: str) -> list[str]:
    suffix = Path(filename).suffix.lower()
    if suffix == ".docx":
        import docx  # python-docx
        document = docx.Document(io.BytesIO(data))
        paragraphs = [p.text for p in document.paragraphs]
        for table in document.tables:  # table cells, row by row
            for row in table.rows:
                paragraphs.append(" | ".join(cell.text.strip() for cell in row.cells))
    else:
        text = data.decode("utf-8", errors="replace")
        paragraphs = text.splitlines()
    return split_parts([p.strip() for p in paragraphs])


def split_parts(paragraphs: list[str]) -> list[str]:
    parts, current = [], ""
    for p in paragraphs:
        if not p:
            continue
        if current and len(current) + len(p) + 1 > PART_CHARS:
            parts.append(current)
            current = ""
        while len(p) > PART_CHARS:  # one huge paragraph
            parts.append(p[:PART_CHARS])
            p = p[PART_CHARS:]
        current = f"{current}\n{p}" if current else p
    if current:
        parts.append(current)
    return parts
