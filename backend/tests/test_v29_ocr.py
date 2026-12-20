"""v29: scanned PDFs are read with OCR (Tesseract) while uploading, unless switched off; a scan uploaded without
OCR can be read later with "Read scanned pages with OCR". Skipped where Tesseract is not installed."""
import os
import tempfile

os.environ.setdefault("CKD_DATA_DIR", tempfile.mkdtemp())

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.main import app  # noqa: E402
from app.services import pdf  # noqa: E402

QUOTE = "Patients with a raised UACR should be referred to a physician for confirmation of chronic kidney disease."
needs_tesseract = pytest.mark.skipif(not pdf.ocr_available(), reason="Tesseract OCR is not installed here")


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def scanned_pdf(text: str, pages: int = 2) -> bytes:
    """A PDF whose pages are only pictures of text (no selectable text), like a scan."""
    src = pymupdf.open()
    page = src.new_page()
    page.insert_textbox((50, 80, 550, 700), text, fontsize=13)
    picture = page.get_pixmap(dpi=150)
    scan = pymupdf.open()
    for _ in range(pages):
        p = scan.new_page()
        p.insert_image(p.rect, pixmap=picture)
    return scan.tobytes()


@pytest.fixture(scope="module")
def c():
    config.LOGIN_REQUIRED_OVERRIDE = False
    with TestClient(app) as client:
        yield client
    config.LOGIN_REQUIRED_OVERRIDE = None


def upload(c, name, data, ocr=True):
    url = "/api/admin/documents" + ("" if ocr else "?ocr=false")
    return ok(c.post(url, files={"files": (name, data, "application/pdf")}))[0]


def doc_named(c, title):
    return next(d for d in ok(c.get("/api/admin/documents")) if d["title"] == title)


def test_meta_says_whether_ocr_is_installed(c):
    info = ok(c.get("/api/admin/meta"))["ocr"]
    assert info["available"] == pdf.ocr_available()
    if info["available"]:
        assert "eng" in info["languages"]


@needs_tesseract
def test_scanned_pdf_is_read_with_ocr_while_uploading(c):
    res = upload(c, "scanned_guideline.pdf", scanned_pdf("Chapter 4. Kidney screening\n\n" + QUOTE))
    assert res["outcome"] == "added" and res["note"] != "needs_ocr", res
    doc = doc_named(c, "scanned guideline")
    page = ok(c.get(f"/api/admin/documents/{doc['id']}/pages/1"))
    assert pdf.quote_on_page(QUOTE, page["text"])  # good enough for the word-for-word quote check
    run_id = next(r["id"] for r in ok(c.get("/api/admin/runs")) if r["document_title"] == "scanned guideline")
    step = next(s for s in ok(c.get(f"/api/admin/runs/{run_id}"))["steps"] if s["title"] == "Read scanned pages with OCR")
    assert "2 of 2" in step["summary"]


@needs_tesseract
def test_ocr_can_be_switched_off_and_run_later(c):
    res = upload(c, "scan_without_ocr.pdf", scanned_pdf("Repeat the urine albumin test after three months. " + QUOTE), ocr=False)
    assert res["note"] == "needs_ocr"
    doc = doc_named(c, "scan without ocr")
    assert doc["status"] == "needs_ocr"
    r = ok(c.post(f"/api/admin/documents/{doc['id']}/ocr"))
    assert r == {"read": 2, "scanned": 2, "status": "extracted"}
    assert doc_named(c, "scan without ocr")["status"] == "extracted"


def test_without_tesseract_a_scan_still_uploads_as_before(c, monkeypatch):
    monkeypatch.setattr(pdf, "ocr_available", lambda: False)
    res = upload(c, "scan_no_tesseract.pdf", scanned_pdf("Kidney screening page without selectable text. " + QUOTE))
    assert res["outcome"] == "added" and res["note"] == "needs_ocr"
    doc = doc_named(c, "scan no tesseract")
    assert "OCR" in doc["message"]
    assert c.post(f"/api/admin/documents/{doc['id']}/ocr").status_code == 400


def test_normal_pdf_is_not_touched_by_ocr(c, monkeypatch):
    called = []
    monkeypatch.setattr(pdf, "ocr_pages", lambda *a, **k: called.append(a) or {})
    text_pdf = pymupdf.open()
    text_pdf.new_page().insert_textbox((50, 50, 550, 700), "Chronic kidney disease screening.\n" + QUOTE * 2)
    assert upload(c, "searchable_guideline.pdf", text_pdf.tobytes())["note"] != "needs_ocr"
    assert called == []  # pages with selectable text are never sent to OCR
