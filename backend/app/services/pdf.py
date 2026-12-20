"""PDF text extraction, keyword relevance and quote verification."""
import functools
import re
import shutil
import subprocess
import unicodedata

import pymupdf

# Simple keyword retrieval. Weights favour UACR-specific pages.
KEYWORDS = {
    r"\buacr\b": 10, r"albumin[\s\-]*(to|/|:)?[\s\-]*creatinine": 10, r"albuminuria": 8,
    r"\bacr\b": 8, r"urin(e|ary) albumin|microalbumin": 8, r"urine (dip)?stick|dipstick": 3,
    r"chronic kidney disease": 6, r"\bckd\b": 5, r"proteinuria": 4, r"\begfr\b": 4,
    r"kidney": 2, r"\brenal\b": 2, r"nephro": 2, r"dialysis": 2, r"creatinine": 2,
    r"\besrd\b|\beskd\b": 2,
}


from pathlib import Path


def _open(source: "bytes | Path"):
    if isinstance(source, (str, Path)):
        return pymupdf.open(str(source), filetype="pdf")
    return pymupdf.open(stream=source, filetype="pdf")


def extract_pages(data: bytes) -> list[str]:
    return [text for text, _ in extract_pages_with_labels(data)]


def extract_pages_with_labels(data: "bytes | Path") -> list[tuple[str, str]]:
    """Text of each page plus the page number printed on it.

    The printed number comes from the PDF's own page labels when it defines them, otherwise from a
    bare number at the top or bottom of the page text. It is a best guess: reviewers confirm it.
    """
    with _open(data) as doc:
        if doc.needs_pass:
            raise ValueError("The PDF is password protected")
        out = []
        for page in doc:
            text = page.get_text("text", sort=True)
            try:
                label = (page.get_label() or "").strip()
            except Exception:
                label = ""
            out.append((text, label[:20] or guess_printed_page(text)))
        return out


# ---------- OCR for scanned pages (Tesseract, if installed) ----------
# English plus the seven Indian languages the app writes questionnaires in. Tesseract reads them all at once.
OCR_LANGUAGES = ["eng", "tel", "hin", "kan", "ori", "tam", "ben", "nep"]
OCR_MIN_CHARS = 50  # a page with less selectable text than this is treated as scanned


@functools.lru_cache(maxsize=1)
def _tesseract() -> tuple[str, tuple[str, ...]]:
    """(tessdata folder, installed languages we use), or ("", ()) when Tesseract is not installed."""
    if not shutil.which("tesseract"):
        return "", ()
    try:
        out = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return "", ()
    text = out.stdout + out.stderr
    folder = re.search(r'"(.+?)"', text)
    have = {line.strip() for line in text.splitlines()[1:]}
    langs = tuple(code for code in OCR_LANGUAGES if code in have)
    return (folder.group(1) if folder else ""), langs


def ocr_available() -> bool:
    return bool(_tesseract()[1])


def ocr_language_names() -> list[str]:
    return list(_tesseract()[1])


def ocr_pages(source: "bytes | Path", numbers: list[int]) -> dict[int, str]:
    """Read the given pages (numbered from 1) with OCR. Pages that fail are left out."""
    tessdata, langs = _tesseract()
    out: dict[int, str] = {}
    if not langs:
        return out
    with _open(source) as doc:
        for n in numbers:
            page = doc[n - 1]  # keep a reference: the OCR text page belongs to it
            try:
                textpage = page.get_textpage_ocr(language="+".join(langs), dpi=200, full=True, tessdata=tessdata or None)
                out[n] = page.get_text("text", textpage=textpage, sort=True)
            except Exception:  # noqa: BLE001 - one unreadable page must not stop the others
                continue
    return out


_PAGE_NO = re.compile(r"(?:page\s*)?(\d{1,4}|[ivxlc]{1,7})(?:\s*(?:of|/)\s*\d{1,4})?", re.IGNORECASE)


def guess_printed_page(text: str) -> str:
    """Return a bare page number found on the first or last two lines of the page, or ''."""
    lines = [line.strip(" -–—|·") for line in text.strip().splitlines() if line.strip()]
    for line in lines[-2:][::-1] + lines[:2]:
        m = _PAGE_NO.fullmatch(line.strip())
        if m:
            return m.group(1)
    return ""


# Readable names for KEYWORDS, shown on the Processing steps page.
KEYWORD_NAMES = {
    r"\buacr\b": "UACR", r"albumin[\s\-]*(to|/|:)?[\s\-]*creatinine": "albumin-creatinine", r"albuminuria": "albuminuria",
    r"\bacr\b": "ACR", r"urin(e|ary) albumin|microalbumin": "urine albumin", r"urine (dip)?stick|dipstick": "dipstick",
    r"chronic kidney disease": "chronic kidney disease", r"\bckd\b": "CKD", r"proteinuria": "proteinuria",
    r"\begfr\b": "eGFR", r"kidney": "kidney", r"\brenal\b": "renal", r"nephro": "nephro", r"dialysis": "dialysis",
    r"creatinine": "creatinine", r"\besrd\b|\beskd\b": "ESRD/ESKD",
}


def keyword_hits(text: str) -> dict[str, int]:
    """How often each CKD/UACR term occurs on a page (the inputs of relevance()), by readable name."""
    low = text.lower()
    hits = {KEYWORD_NAMES.get(p, p): len(re.findall(p, low)) for p in KEYWORDS}
    return {k: v for k, v in hits.items() if v}


def relevance(text: str) -> int:
    low = text.lower()
    return sum(w * min(len(re.findall(p, low)), 5) for p, w in KEYWORDS.items())


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("­", "")
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)  # words split across lines
    text = text.translate(str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"',
                                         "–": "-", "—": "-"}))
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_on_page(quote: str, page_text: str) -> bool:
    """True only if the quoted words really appear, in order, on that page."""
    q = normalise(quote).strip(' ."\'')
    return len(q) >= 20 and q in normalise(page_text)
