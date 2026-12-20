"""The Processing steps page: every upload, questionnaire generation and evidence extraction is recorded step by step."""
import os
import tempfile

os.environ.setdefault("CKD_DATA_DIR", tempfile.mkdtemp())

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Document  # noqa: E402
from app.services import analysis, gemini, pdf  # noqa: E402
from tests.test_large_and_repeat import _FakeModels  # noqa: E402
from tests import test_languages as L  # noqa: E402


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def c():
    original = config.gemini_settings
    config.gemini_settings = lambda: {"api_key": "k", "model": "m", "max_pages": 40, "base_url": ""}
    config.LOGIN_REQUIRED_OVERRIDE = False
    with TestClient(app) as client:
        yield client
    config.gemini_settings = original
    config.LOGIN_REQUIRED_OVERRIDE = None


@pytest.fixture(scope="module")
def doc_id(c):
    pdf = pymupdf.open()
    for text in ["Cover page. Contents.", "Chronic kidney disease screening.\n" + L.QUOTE + "\n" + L.PLACE,
                 "Annex on malaria control."]:
        pdf.new_page().insert_textbox((50, 50, 550, 700), text)
    ok(c.post("/api/admin/documents", files={"files": ("steps_guide.pdf", pdf.tobytes(), "application/pdf")}))
    return next(d["id"] for d in ok(c.get("/api/admin/documents")) if d["title"] == "steps guide")


PREFIX = "దయచేసి చెప్పండి: "  # "please tell us": keeps these questions apart from test_languages.py's


def draft():
    d = L.telugu_draft()
    for item in d.items:
        if item.text != "Did a doctor advise you to get a UACR test?":
            item.text = PREFIX + item.text
    return d


def titles(run):
    return [s["title"] for s in run["steps"]]


def test_upload_is_recorded(c, doc_id):
    run = next(r for r in ok(c.get("/api/admin/runs?kind=upload")) if r["document_id"] == doc_id)
    run = ok(c.get(f"/api/admin/runs/{run['id']}"))
    assert run["status"] == "done" and run["document_title"] == "steps guide"
    expected = ["Receive the file", "Open the PDF and extract the text of every page",
                "Score each page for CKD/UACR content", "Check for scanned pages"]
    if pdf.ocr_available():  # v29: its nearly empty page is read with OCR too
        expected.insert(2, "Read scanned pages with OCR")
    assert titles(run) == expected
    scores = next(s for s in run["steps"] if s["title"] == "Score each page for CKD/UACR content")["table"]["rows"]
    assert [r[0] for r in scores] == [1, 2, 3] and scores[1][3] > 0 and scores[2][3] == 0
    assert "UACR" in scores[1][4]


def test_duplicate_upload_is_recorded(c, doc_id):
    with SessionLocal() as db:
        digest = db.get(Document, doc_id).sha256
    data = (config.UPLOAD_DIR / f"{digest}.pdf").read_bytes()
    ok(c.post("/api/admin/documents", files={"files": ("again.pdf", data, "application/pdf")}))
    run = ok(c.get(f"/api/admin/runs/{ok(c.get('/api/admin/runs?kind=upload'))[0]['id']}"))
    assert run["status"] == "stopped" and run["steps"][-1]["title"] == "Check it is new"


def test_questionnaire_generation_is_recorded(c, doc_id, monkeypatch):
    monkeypatch.setattr(gemini, "generate", lambda prompt, schema: draft())
    res = ok(c.post(f"/api/admin/documents/{doc_id}/generate-patient-questionnaire", json={"language": "te"}))
    run = ok(c.get(f"/api/admin/runs/{res['run_id']}"))
    assert run["kind"] == "questionnaire" and run["status"] == "done" and run["language"] == "te"
    assert titles(run) == ["Read the document's text", "Choose the pages to send", "Prepare the page text",
                           "Build the prompt", "Ask Gemini", "Check every suggestion", "Save"]
    steps = {s["title"]: s for s in run["steps"]}
    choose = steps["Choose the pages to send"]["table"]["rows"]
    assert choose[0][:3] == [2, choose[0][1], "send"] and {r[3] for r in choose[1:]} == {"no CKD/UACR terms"}
    assert "[PAGE 2]" in steps["Prepare the page text"]["texts"][0]["text"]
    full_prompt = steps["Build the prompt"]["texts"][1]["text"]
    assert "OUTPUT LANGUAGE: Telugu" in full_prompt and L.QUOTE in full_prompt
    assert "[… the page text" in steps["Build the prompt"]["texts"][0]["text"]
    assert steps["Ask Gemini"]["status"] == "done"
    checks = steps["Check every suggestion"]["table"]["rows"]
    why = {row[1]: (row[4], row[5]) for row in checks}
    assert why[PREFIX + L.TE_Q][0] == "kept"
    assert why["Did a doctor advise you to get a UACR test?"] == ("rejected", "not written in Telugu")
    assert why[PREFIX + "UACR పరీక్ష చేయించుకోమని డాక్టర్ మీకు చెప్పారా?"] == ("rejected", "no English meaning")
    assert run["result"]["questionnaire_id"] == res["questionnaire_id"]


def test_failed_generation_is_recorded(c, doc_id, monkeypatch):
    def broken(prompt, schema):
        raise gemini.GeminiError("Gemini error 429: Quota or rate limit reached.")
    monkeypatch.setattr(gemini, "generate", broken)
    r = c.post(f"/api/admin/documents/{doc_id}/generate-patient-questionnaire")
    assert r.status_code == 502
    run = ok(c.get(f"/api/admin/runs/{ok(c.get('/api/admin/runs?kind=questionnaire'))[0]['id']}"))
    assert run["status"] == "error" and "429" in run["summary"]
    assert run["steps"][-1]["title"] == "Ask Gemini" and run["steps"][-1]["status"] == "error"


def test_evidence_extraction_is_recorded(c, doc_id, monkeypatch):
    item = gemini.EvidenceItem
    monkeypatch.setattr(gemini, "generate", lambda prompt, schema: gemini.EvidenceList(items=[
        item(page=2, quote=L.QUOTE, summary="Yearly UACR", domain="Early detection"),
        item(page=2, quote="A sentence that is not on the page at all, made up.", summary="x", domain="Early detection"),
    ]))
    analysis._analyse_document(doc_id)
    run = ok(c.get(f"/api/admin/runs/{ok(c.get('/api/admin/runs?kind=evidence'))[0]['id']}"))
    assert run["status"] == "done"
    assert titles(run)[:3] == ["Read the document's text", "Choose the pages to send", "Cut the pages into parts"]
    part = run["steps"][3]
    assert part["title"] == "Part 1 of 1: ask Gemini for passages"
    results = [row[3] for row in part["table"]["rows"]]
    assert "rejected" in results and ("kept" in results or "skipped" in results)
    assert any("Full prompt" in t["label"] for t in part["texts"])


def test_gemini_call_details(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "GEMINI_CACHE_DIR", tmp_path)
    monkeypatch.setattr(gemini, "_client", lambda: (type("C", (), {"models": _FakeModels()})(), "m"))
    gemini.generate("a prompt for the steps page", gemini.EvidenceList)
    first = gemini.last_call()
    assert first["cached"] is False and first["attempts"] == 1 and first["response_text"]
    gemini.generate("a prompt for the steps page", gemini.EvidenceList)
    assert gemini.last_call()["cached"] is True


def test_clear_history(c):
    assert ok(c.delete("/api/admin/runs"))["deleted"] >= 1
    assert ok(c.get("/api/admin/runs")) == []
