"""The simple study flow, end to end, on a topic that is not CKD:
topic → documents (PDF, Word, text) → see what was extracted → generate → edit → one clinical review → publish →
participant link and a field worker (password login) collect answers → responses and export."""
import io
import os
import tempfile
import time

os.environ.setdefault("CKD_DATA_DIR", tempfile.mkdtemp())

import docx  # noqa: E402
import openpyxl  # noqa: E402
import pymupdf  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Study  # noqa: E402
from app.routers import studies as studies_router  # noqa: E402
from app.services import gemini, study_ai  # noqa: E402

REAL_GENERATE = gemini.generate  # before the fixture swaps in the stand-in
QUOTE = "Adults with high blood pressure should check their blood pressure at home at least twice a week."
QUOTE2 = "A home blood pressure machine costs between 1,500 and 3,000 rupees in most pharmacies."
seen = {}


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def fake(prompt, schema, *a, **k):
    seen.setdefault(schema.__name__, []).append(prompt)
    if schema is study_ai.TopicUnderstanding:
        return schema(summary="High blood pressure (hypertension) often has no symptoms and damages the heart.",
                      relationship="Measuring blood pressure at home helps people see whether treatment works.",
                      concepts=[study_ai.Concept(name="Home monitoring", explanation="Checking blood pressure at home.")],
                      variables=[study_ai.StudyVariable(name="HomeMonitoring", label="Checks BP at home",
                                                        description="Whether the person checks at home", theme="Practice")],
                      themes=["Awareness", "Practice", "Access and cost"],
                      search_words=["blood pressure", "hypertension", "BP", "monitor"])
    if schema is study_ai.DocumentInsight:
        return schema(summary="The guideline asks for home checks twice a week.",
                      concepts=[study_ai.DocConcept(name="Home checks", explanation="Twice a week", page=2)],
                      variables=[study_ai.DocVariable(name="CheckFrequency", label="How often", description="d", page=2)],
                      findings=[study_ai.DocFinding(finding="Check at home twice a week.", page=2, quote=QUOTE),
                                study_ai.DocFinding(finding="Made up.", page=2, quote="This sentence is not in the document at all.")],
                      sections=[study_ai.DocSection(page=2, title="Home monitoring", why="Main advice"),
                                study_ai.DocSection(page=99, title="Not sent", why="x")])
    if schema is study_ai.GenDraft:
        item = dict(options=[], theme="Practice", variable_name="HomeMonitoring", variable_label="Checks at home",
                    why="Shows practice.", document=0, page=0, quote="")
        return schema(title="Home blood pressure survey", consent_text="We are studying how people check their blood "
                      "pressure at home. Taking part is voluntary. Do you agree?", items=[
                          study_ai.GenItem(**{**item, "document": 1, "page": 2, "quote": QUOTE},
                                           text="Do you check your blood pressure at home?", response_type="yes_no"),
                          study_ai.GenItem(**item, text="Do you check your blood pressure at home?", response_type="yes_no"),
                          study_ai.GenItem(**item, text="Has a doctor told you that you have high blood pressure?",
                                           response_type="yes_no"),
                          study_ai.GenItem(**{**item, "theme": "Access and cost", "variable_name": "MachineCost",
                                              "options": ["Nothing", "A little", "A lot"]},
                                           text="How much would you pay for a machine?", response_type="scale"),
                          study_ai.GenItem(**{**item, "document": 1, "page": 2, "quote": "Words that are not there."},
                                           text="Do you know what a normal blood pressure reading is?", response_type="yes_no"),
                          study_ai.GenItem(**item, text="Ok?", response_type="yes_no"),
                      ])
    if schema is study_ai.Rewrite:
        return schema(text="Do you measure your blood pressure at home yourself?")
    raise AssertionError(schema)


@pytest.fixture(scope="module")
def c():
    original = config.gemini_settings
    config.gemini_settings = lambda: {"api_key": "k", "model": "m", "max_pages": 40, "base_url": ""}
    config.LOGIN_REQUIRED_OVERRIDE = False
    config.FIELD_LOGIN_OVERRIDE = True
    gemini_original = gemini.generate
    gemini.generate = fake
    with TestClient(app) as client:
        yield client
    gemini.generate = gemini_original
    config.gemini_settings = original
    config.LOGIN_REQUIRED_OVERRIDE = None
    config.FIELD_LOGIN_OVERRIDE = None


def wait_read(c, sid):
    for _ in range(100):
        docs = ok(c.get(f"/api/admin/studies/{sid}"))["document_list"]
        if docs and all(d["status"] in ("done", "error") for d in docs):
            return docs
        time.sleep(0.05)
    raise AssertionError(docs)


def test_full_workflow(c):
    # Step 1: topic, understood by Gemini (not CKD: any research area works)
    s = ok(c.post("/api/admin/studies", json={"topic": "Hypertension", "focus": "home blood pressure monitoring",
                                               "respondent_group": "patient"}))
    sid = s["id"]
    assert s["title"] == "Hypertension – home blood pressure monitoring" and not s["understood"]
    s = ok(c.post(f"/api/admin/studies/{sid}/understand"))
    assert s["understood"] and s["understanding"]["themes"] == ["Awareness", "Practice", "Access and cost"]
    assert "Research area: Hypertension" in seen["TopicUnderstanding"][-1]
    assert "kidney" not in seen["TopicUnderstanding"][-1].lower()

    # Step 2: documents of three kinds; a blank page is reported, not hidden
    pdf = pymupdf.open()
    for text in ["National guideline on hypertension. Contents.", "Chapter 2. Hypertension at home.\n" + QUOTE + "\n" + QUOTE2, ""]:
        page = pdf.new_page()
        if text:
            page.insert_textbox((50, 50, 550, 700), text)
    word = docx.Document()
    word.add_paragraph("Notes on hypertension clinics. Many patients do not own a blood pressure monitor.")
    buf = io.BytesIO()
    word.save(buf)
    r = ok(c.post(f"/api/admin/studies/{sid}/documents", files=[
        ("files", ("bp_guideline.pdf", pdf.tobytes(), "application/pdf")),
        ("files", ("clinic_notes.docx", buf.getvalue(), "application/octet-stream")),
        ("files", ("field_notes.txt", b"Blood pressure camps are held monthly in the village.", "text/plain")),
        ("files", ("photo.jpg", b"xx", "image/jpeg"))]))
    assert [x["outcome"] for x in r["results"]] == ["added", "added", "added", "failed"]
    docs = wait_read(c, sid)
    guide = next(d for d in docs if d["title"] == "bp guideline")
    assert guide["status"] == "done" and guide["unreadable"] == [3]
    assert any("1 of 3 pages had no readable text (page 3)" in p for p in guide["problems"])
    findings = guide["insight"]["findings"]
    assert [f["verified"] for f in findings] == [True, False]
    assert [x["page"] for x in guide["insight"]["sections"]] == [2]  # page 99 was never sent: dropped
    detail = ok(c.get(f"/api/admin/studies/{sid}/documents/{guide['id']}"))
    assert detail["relevant"][0]["page"] == 2 and "blood pressure" in detail["relevant"][0]["words"]
    assert len(detail["page_list"]) == 3
    assert QUOTE in ok(c.get(f"/api/admin/studies/{sid}/documents/{guide['id']}/pages/2"))["text"]
    word_doc = next(d for d in docs if d["kind"] == "Word")
    assert word_doc["pages"] == 1 and word_doc["status"] == "done"

    # Step 3: generate. Repeats and too-short questions are left out; answers are Yes/No by default.
    g = ok(c.post(f"/api/admin/studies/{sid}/generate", json={"count": 10}))
    prompt = seen["GenDraft"][-1]
    assert "Every question must be answerable Yes or No" in prompt and "DOCUMENT 1" in prompt and QUOTE in prompt
    assert g["added"] == 3 and g["rejected"] == 3  # repeat, too short, and a scale question in Yes/No mode
    qn = g["study"]["questionnaire"]
    texts = [q["text"] for q in qn["questions"]]
    assert texts[0] == "Do you check your blood pressure at home?" and "Ok?" not in texts
    assert all(q["response_type"] == "yes_no" for q in qn["questions"])
    assert "How much would you pay for a machine?" not in texts
    assert qn["questions"][0]["source"]["quote"] == QUOTE  # verified source kept (optional to check)
    assert qn["questions"][2]["source"] is None  # quote not found: no source, but the question is kept
    assert qn["consent_text"].startswith("We are studying")

    # Step 4: review: edit, add, reorder, delete, rewrite (suggestion only)
    q1, q2, q3 = [q["id"] for q in qn["questions"]]
    s = ok(c.put(f"/api/admin/studies/{sid}/questions/{q2}", json={"text": "Has a doctor ever said your blood pressure is high?"}))
    s = ok(c.post(f"/api/admin/studies/{sid}/questions", json={"text": "Do you own a blood pressure machine?", "after": q1}))
    ids = [q["id"] for q in s["questionnaire"]["questions"]]
    assert len(ids) == 4 and ids[0] == q1 and ids[2] == q2
    s = ok(c.put(f"/api/admin/studies/{sid}/order", json={"question_ids": list(reversed(ids))}))
    s = ok(c.delete(f"/api/admin/studies/{sid}/questions/{q3}"))
    assert len(s["questionnaire"]["questions"]) == 3
    suggestion = ok(c.post(f"/api/admin/studies/{sid}/questions/{q1}/rewrite", json={"note": "simpler"}))
    assert suggestion["text"].startswith("Do you measure") and "simpler" in seen["Rewrite"][-1]
    assert c.put(f"/api/admin/studies/{sid}/questions/{q1}", json={"text": "x"}).status_code == 422

    # Step 5: one clinical review, then publish: a participant link is made at once
    assert c.post(f"/api/admin/studies/{sid}/publish", json={"reviewer": "Dr Rao", "confirmed": False}).status_code == 400
    pub = ok(c.post(f"/api/admin/studies/{sid}/publish", json={"reviewer": "Dr Rao", "confirmed": True}))
    assert pub["version"] == 1 and pub["link"].startswith("/survey/")
    assert pub["study"]["questionnaire"]["changed_since_publish"] is False
    token = pub["link"].rsplit("/", 1)[1]
    form = ok(c.get(f"/api/public/forms/{token}"))
    first = form["questions"][0]["id"]
    ok(c.post(f"/api/public/forms/{token}/submit", json={"consent_given": True,
                                                          "answers": {q["id"]: "yes" for q in form["questions"]}}))

    # Field worker: needs a password, signs in, records an interview, can look back at it
    ok(c.post("/api/admin/field-workers", json={"username": "asha_study", "full_name": "Asha", "password": "secret-pass-1"}))
    worker = next(w for w in ok(c.get(f"/api/admin/studies/{sid}/collect"))["workers"] if w["username"] == "asha_study")
    assert worker["has_access"] is False
    assert c.get("/api/field/assignments").status_code in (400, 401, 403)  # no login, no access
    ok(c.post(f"/api/admin/studies/{sid}/access", json={"user_id": worker["id"], "has_access": True}))
    assert c.post("/api/auth/login", json={"username": "asha_study", "password": "wrong-password"}).status_code == 401
    login = ok(c.post("/api/auth/login", json={"username": "asha_study", "password": "secret-pass-1"}))
    h = {"Authorization": f"Bearer {login['token']}"}
    version_id = ok(c.get("/api/field/assignments", headers=h))[0]["version_id"]
    survey = ok(c.post("/api/field/surveys", headers=h, json={"version_id": version_id, "consent_given": True,
                                                              "consent_method": "verbal"}))
    ok(c.put(f"/api/field/surveys/{survey['survey_id']}", headers=h,
             json={"answers": {q["id"]: "no" for q in form["questions"]}, "submit": True}))
    assert ok(c.get(f"/api/field/surveys/{survey['survey_id']}", headers=h))["status"] == "submitted"

    col = ok(c.get(f"/api/admin/studies/{sid}/collect"))
    assert col["submitted"] == 2 and col["link"]["state"] == "active"
    assert {r["by"] for r in col["responses"]} == {"Participant link", "Asha"}
    sheet = openpyxl.load_workbook(io.BytesIO(c.get(f"/api/admin/studies/{sid}/export").content))["responses"]
    assert sheet.max_row - 1 == 2 * 3

    # Changing the answer type of a published question makes a new question (old answers keep their meaning);
    # publishing again moves the worker and the link to version 2.
    s = ok(c.put(f"/api/admin/studies/{sid}/questions/{first}", json={"text": "How many times a week do you check?",
                                                                     "response_type": "number"}))
    assert first not in [q["id"] for q in s["questionnaire"]["questions"]]
    assert s["questionnaire"]["changed_since_publish"] is True
    pub2 = ok(c.post(f"/api/admin/studies/{sid}/publish", json={"reviewer": "Dr Rao", "confirmed": True}))
    assert pub2["version"] == 2
    assert ok(c.get("/api/field/assignments", headers=h))[0]["version_id"] != version_id
    assert c.get(f"/api/public/forms/{token}").status_code in (404, 410)  # the old link stops; a new one was made


def test_other_language_and_first_study(c, monkeypatch):
    s = ok(c.post("/api/admin/studies", json={"topic": "Anaemia in pregnancy"}))
    ok(c.post(f"/api/admin/studies/{s['id']}/understand"))
    monkeypatch.setattr(gemini, "generate", lambda prompt, schema: (seen.setdefault("local", []).append(prompt) or
                        study_ai.GenDraftLocal(title="రక్తహీనత సర్వే", consent_text="", items=[study_ai.GenItemLocal(
                            text="గర్భధారణ సమయంలో మీకు రక్త పరీక్ష చేశారా?", response_type="yes_no", options=[],
                            theme="Testing", variable_name="BloodTest", variable_label="Blood test", why="w",
                            document=0, page=0, quote="", english_meaning="Did you have a blood test in pregnancy?")])))
    g = ok(c.post(f"/api/admin/studies/{s['id']}/generate", json={"count": 5, "language": "te"}))
    assert "LANGUAGE: write the title" in seen["local"][-1] and "No documents were uploaded" in seen["local"][-1]
    q = g["study"]["questionnaire"]
    assert q["language"] == "te" and q["questions"][0]["text_en"].startswith("Did you")
    assert "Anaemia in pregnancy" in q["consent_text"]  # Gemini gave none: a plain default for this topic

    # Existing work (made before studies) becomes the first study once.
    with SessionLocal() as db:
        for study in db.query(Study).all():
            db.delete(study)
        db.commit()
        studies_router.create_first_study(db)
        first = db.query(Study).one()
        assert first.title == "CKD and UACR" and first.respondent_group == "ckd_patient"
        studies_router.create_first_study(db)  # only once
        assert db.query(Study).count() == 1


def test_daily_limit_is_not_retried(monkeypatch):
    calls = []

    class Refused(gemini.errors.APIError):
        def __init__(self):
            Exception.__init__(self, "429 RESOURCE_EXHAUSTED quotaId GenerateRequestsPerDayPerProjectPerModel-FreeTier")
            self.code = 429

    class Models:
        def generate_content(self, **kw):
            calls.append(1)
            raise Refused()
    monkeypatch.setattr(config, "GEMINI_CACHE_DIR", __import__("pathlib").Path(tempfile.mkdtemp()))
    monkeypatch.setattr(gemini, "_client", lambda: (type("C", (), {"models": Models()})(), "m"))
    with pytest.raises(gemini.GeminiError, match="daily Gemini limit"):
        REAL_GENERATE("a prompt that is not cached", study_ai.Rewrite)
    assert len(calls) == 1  # no retries that would fail and still count


def test_answers_are_yes_no_even_if_mixed_is_asked(c):
    """v25: questions are always Yes/No. An old screen or script asking for "mixed" answers gets Yes/No too; the
    researcher adds other options by hand on the Questions page."""
    sid = ok(c.post("/api/admin/studies", json={"topic": "Hypertension", "focus": "yes/no only check",
                                                 "respondent_group": "patient"}))["id"]
    ok(c.post(f"/api/admin/studies/{sid}/understand"))
    g = ok(c.post(f"/api/admin/studies/{sid}/generate", json={"count": 10, "answer_format": "mixed"}))
    assert "Every question must be answerable Yes or No" in seen["GenDraft"][-1]
    questions = g["study"]["questionnaire"]["questions"]
    assert questions and all(q["response_type"] == "yes_no" for q in questions)
    assert "How much would you pay for a machine?" not in [q["text"] for q in questions]  # the scale question
