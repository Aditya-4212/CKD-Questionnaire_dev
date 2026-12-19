"""Large uploads (over the old 60 MB cap) and repeatable question generation:
the same PDF must give the same questions, in the same number, every time it is run."""
import os
import tempfile

os.environ["CKD_DATA_DIR"] = tempfile.mkdtemp()

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.main import app  # noqa: E402
from app.services import gemini  # noqa: E402

REAL = "Patients with diabetes should have a urine albumin creatinine ratio test every year at the PHC."
PLACE = "The ACR test may be done at the PHC laboratory or the sample sent to the CHC or district hospital."
ITEM = dict(variable_definition="Had a UACR test in the last year", measurement="Yes / (Yes + No)",
            domain="Screening accessibility", purpose="Access to UACR testing", allow_dont_know=True, allow_na=False)


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def pdf_bytes(pages, padding_mb=0):
    doc = pymupdf.open()
    for text in pages:
        doc.new_page().insert_textbox((50, 50, 550, 700), text)
    if padding_mb:  # an incompressible attachment makes the file large, like a scanned-image manual
        doc.embfile_add("padding.bin", os.urandom(padding_mb * 1024 * 1024))
    return doc.tobytes(garbage=0, deflate=False)


def draft():
    q = gemini.PatientQuestionItem
    return gemini.PatientQuestionnaireDraft(title="Patient UACR survey", items=[
        q(**ITEM, variable_name="Repeat_UACR_Received", page=2, quote=REAL,
          text="In the last 12 months, did you get a urine test for kidney damage (UACR)?"),
        q(**ITEM, variable_name="Repeat_UACR_Place", page=3, quote=PLACE, response_type="single_choice",
          options=["PHC", "CHC", "District hospital", "Private laboratory"],
          text="At which place was your latest urine test for kidney damage (UACR) done?"),
    ])


@pytest.fixture(scope="module")
def c():
    original = config.gemini_settings
    config.gemini_settings = lambda: {"api_key": "k", "model": "m", "max_pages": 40, "base_url": ""}
    config.LOGIN_REQUIRED_OVERRIDE = False  # these tests are about uploads, not login (login is on by default)
    with TestClient(app) as client:
        yield client
    config.LOGIN_REQUIRED_OVERRIDE = None
    config.gemini_settings = original


def test_upload_larger_than_60_mb(c):
    data = pdf_bytes(["Cover.", "CKD chapter.\n" + REAL], padding_mb=75)
    assert len(data) > 70 * 1024 * 1024
    res = ok(c.post("/api/admin/documents", files={"files": ("big_manual.pdf", data, "application/pdf")}))[0]
    assert res["outcome"] == "added", res
    doc = next(d for d in ok(c.get("/api/admin/documents")) if d["title"] == "big manual")
    assert doc["page_count"] == 2
    assert (config.UPLOAD_DIR / f"{__import__('hashlib').sha256(data).hexdigest()}.pdf").stat().st_size == len(data)
    assert not list(config.UPLOAD_DIR.glob("*.part"))  # no temporary files left behind


def test_upload_over_limit_is_refused(c, monkeypatch):
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 1)
    res = ok(c.post("/api/admin/documents",
                    files={"files": ("too_big.pdf", pdf_bytes(["x"], padding_mb=2), "application/pdf")}))[0]
    assert res["outcome"] == "failed" and "larger than 1 MB" in res["note"]
    assert not list(config.UPLOAD_DIR.glob("*.part"))


def test_same_pdf_gives_same_questions_every_run(c, monkeypatch):
    monkeypatch.setattr(gemini, "generate", lambda prompt, schema: draft())
    ok(c.post("/api/admin/documents", files={"files": ("repeat.pdf", pdf_bytes(
        ["Cover: kidney care manual.", "2.9 CKD.\n" + REAL, "Testing.\n" + PLACE]), "application/pdf")}))
    doc = next(d for d in ok(c.get("/api/admin/documents")) if d["title"] == "repeat")
    url = f"/api/admin/documents/{doc['id']}/generate-patient-questionnaire"

    first = ok(c.post(url))
    second = ok(c.post(url))
    third = ok(c.post(url))
    assert first["added"] == second["added"] == third["added"] == 2
    assert first["question_ids"] == second["question_ids"] == third["question_ids"]
    assert second["existing_questionnaire"] and second["questionnaire_id"] == first["questionnaire_id"]
    assert (second["new_questions"], second["reused"], second["rejected"]) == (0, 2, 0)
    texts = [q["text"] for q in ok(c.get("/api/admin/questions")) if "UACR" in q["text"] and "kidney damage" in q["text"]]
    assert len(texts) == len(set(texts))  # no duplicate questions created
    evidence = ok(c.get(f"/api/admin/evidence?document_id={doc['id']}"))
    assert len(evidence) == 2  # no duplicate evidence either


class _FakeModels:
    def __init__(self):
        self.calls, self.configs = 0, []

    def generate_content(self, model, contents, config):
        self.calls += 1
        self.configs.append(config)
        # A real model may answer differently each time; the cache must hide that.
        text = '{"items": [' + ",".join(['{"page": 1, "quote": "q", "summary": "s", "domain": "d"}'] * self.calls) + "]}"
        return type("R", (), {"text": text})()


def test_gemini_answers_are_cached_and_seeded(monkeypatch, tmp_path):
    fake = _FakeModels()
    monkeypatch.setattr(config, "GEMINI_CACHE_DIR", tmp_path)
    monkeypatch.setattr(gemini, "_client", lambda: (type("C", (), {"models": fake})(), "m"))
    a = gemini.generate("same prompt", gemini.EvidenceList)
    b = gemini.generate("same prompt", gemini.EvidenceList)
    assert fake.calls == 1 and a == b and len(b.items) == 1
    assert fake.configs[0].seed == gemini.SEED and fake.configs[0].temperature == 0
    gemini.generate("a different prompt", gemini.EvidenceList)
    assert fake.calls == 2
    monkeypatch.setenv("GEMINI_CACHE", "0")
    gemini.generate("same prompt", gemini.EvidenceList)
    assert fake.calls == 3


def _doc(c, title):
    return next(d for d in ok(c.get("/api/admin/documents")) if d["title"] == title)


def test_delete_document_with_its_draft_questions(c, monkeypatch):
    monkeypatch.setattr(gemini, "generate", lambda prompt, schema: draft())
    ok(c.post("/api/admin/documents", files={"files": ("to_delete.pdf", pdf_bytes(
        ["Cover page for deletion.", "2.9 CKD to delete.\n" + REAL, "Testing to delete.\n" + PLACE]), "application/pdf")}))
    d = _doc(c, "to delete")
    other = draft()
    for item in other.items:
        item.text = item.text.replace("kidney damage", "kidney harm")  # different questions from the other test
    monkeypatch.setattr(gemini, "generate", lambda prompt, schema: other)
    res = ok(c.post(f"/api/admin/documents/{d['id']}/generate-patient-questionnaire"))
    usage = ok(c.get(f"/api/admin/documents/{d['id']}/usage"))
    assert usage["questions"] == res["added"] and usage["locked_questions"] == 0
    # without force the app explains why, instead of silently refusing
    r = c.delete(f"/api/admin/documents/{d['id']}")
    assert r.status_code == 409 and "Delete them together" in r.json()["detail"]
    out = ok(c.delete(f"/api/admin/documents/{d['id']}?force=true"))
    assert out["questions_deleted"] == res["added"]
    assert all(x["id"] != d["id"] for x in ok(c.get("/api/admin/documents")))
    remaining = {q["id"] for q in ok(c.get("/api/admin/questions"))}
    assert not set(res["question_ids"]) & remaining


def test_clear_evidence_and_stop(c):
    ok(c.post("/api/admin/documents", files={"files": ("clearme.pdf", pdf_bytes(["CKD.\n" + REAL]), "application/pdf")}))
    d = _doc(c, "clearme")
    from app.database import SessionLocal
    from app.models import Domain, Evidence
    with SessionLocal() as db:
        db.add(Evidence(document_id=d["id"], domain_id=db.query(Domain).first().id, page_number=1, quote=REAL))
        db.commit()
    assert ok(c.delete(f"/api/admin/documents/{d['id']}/evidence")) == {"deleted": 1, "kept": 0}
    # a document left "analysing" with nothing running is released by Stop
    with SessionLocal() as db:
        from app.models import Document
        db.get(Document, d["id"]).status = "analysing"
        db.commit()
    assert c.delete(f"/api/admin/documents/{d['id']}").status_code == 409
    ok(c.post(f"/api/admin/documents/{d['id']}/stop"))
    assert _doc(c, "clearme")["status"] == "error"
    ok(c.delete(f"/api/admin/documents/{d['id']}"))


def test_stop_ends_a_running_extraction(c, monkeypatch):
    from app.services import analysis
    monkeypatch.setattr(analysis, "CHUNK_CHARS", 120)  # one page per part
    pages = [f"Page {i}. Chronic kidney disease (CKD) and UACR screening." for i in range(4)]
    ok(c.post("/api/admin/documents", files={"files": ("long.pdf", pdf_bytes(pages), "application/pdf")}))
    d = _doc(c, "long")
    calls = []

    def fake(prompt, schema):
        calls.append(1)
        analysis.request_stop(d["id"])  # the user presses Stop while part 1 is being analysed
        return gemini.EvidenceList(items=[])
    monkeypatch.setattr(gemini, "generate", fake)
    ok(c.post(f"/api/admin/documents/{d['id']}/analyse"))
    after = _doc(c, "long")
    assert len(calls) == 1 and after["status"] != "analysing" and "Stopped by you after 1 of" in after["message"]
