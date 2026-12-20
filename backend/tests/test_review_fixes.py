"""Tests for the patient-questionnaire generator, public links and the review fixes:
suggested AI variables, printed page numbers + confirmation, superseded editions, and
multiple-choice / rating-scale questions. Gemini is replaced by a Python stub (no key or quota)."""
import io
import os
import tempfile
import zipfile

os.environ["CKD_DATA_DIR"] = tempfile.mkdtemp()

import openpyxl  # noqa: E402
import pymupdf  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.main import app  # noqa: E402
from app.services import gemini  # noqa: E402

REAL = "Patients with diabetes should have a urine albumin creatinine ratio test every year at the PHC."
PLACE = "The ACR test may be done at the PHC laboratory or the sample sent to the CHC or district hospital."


def pdf_bytes(pages, footer_start=None):
    """Invented test pages. footer_start=5 prints '5', '6', ... at the bottom like a real manual."""
    doc = pymupdf.open()
    for i, text in enumerate(pages):
        page = doc.new_page()
        page.insert_textbox((50, 50, 550, 700), text)
        if footer_start is not None:
            page.insert_text((290, 800), str(footer_start + i))
    return doc.tobytes()


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


ITEM = dict(variable_definition="Had a UACR test in the last year", measurement="Yes / (Yes + No)",
            domain="Screening accessibility", purpose="Access to UACR testing", allow_dont_know=True, allow_na=False)


def draft():
    q = gemini.PatientQuestionItem
    return gemini.PatientQuestionnaireDraft(title="Patient UACR survey", items=[
        q(**ITEM, variable_name="UACR_Test_Received", page=2, quote=REAL,
          text="Have you had a urine test for kidney damage (UACR) in the last year?"),
        # The AI now writes Yes/No questions only; the researcher adds the place options by hand (below).
        q(**ITEM, variable_name="UACR_Test_Place", page=3, quote=PLACE,
          text="Where was your most recent urine test for kidney damage done?"),
        q(**ITEM, variable_name="Invented", page=2, quote="The government gives every patient free dialysis at home.",
          text="Did you receive free dialysis at home?"),                       # quote not in the document
        q(**ITEM, variable_name="WrongPage", page=1, quote=REAL, text="Wrong page question text?"),  # wrong page
        q(**ITEM, variable_name="BadChoice", page=3, quote=PLACE, response_type="single_choice", options=["Only one"],
          text="A choice question with a single option?"),                     # not Yes/No: rejected
    ])


@pytest.fixture(scope="module")
def c():
    config.LOGIN_REQUIRED_OVERRIDE = True  # these tests cover login mode
    original = config.gemini_settings
    config.gemini_settings = lambda: {"api_key": "k", "model": "m", "max_pages": 40, "base_url": ""}
    with TestClient(app) as client:
        client.post("/api/auth/setup", json={"username": "admin", "password": "admin-pass-1"})
        yield client
    config.gemini_settings = original


@pytest.fixture(scope="module")
def A(c):
    token = ok(c.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"}))["token"]
    return {"Authorization": f"Bearer {token}"}


def upload(c, A, name, data):
    return ok(c.post("/api/admin/documents", headers=A, files={"files": (name, data, "application/pdf")}))[0]


def test_patient_questionnaire_end_to_end(c, A, monkeypatch):
    monkeypatch.setattr(gemini, "generate", lambda prompt, schema: draft())
    upload(c, A, "manual.pdf", pdf_bytes(["Cover: kidney care manual.", "2.9 CKD.\n" + REAL, "Testing.\n" + PLACE],
                                         footer_start=5))
    doc = next(d for d in ok(c.get("/api/admin/documents", headers=A)) if d["title"] == "manual")

    res = ok(c.post(f"/api/admin/documents/{doc['id']}/generate-patient-questionnaire", headers=A))
    assert (res["added"], res["rejected"], res["new_variables"]) == (2, 3, 2)

    # fix 3: AI-created variables wait for review, and block question approval until approved
    # (filter by name: other test modules share this database)
    variables = [v for v in ok(c.get("/api/admin/variables", headers=A))
                 if v["name"] in ("UACR_Test_Received", "UACR_Test_Place")]
    assert len(variables) == 2
    assert {v["status"] for v in variables} == {"suggested"} and all(v["evidence_ids"] for v in variables)
    questions = {q["text"][:10]: q for q in ok(c.get("/api/admin/questions", headers=A))}
    yes_no, choice = questions["Have you h"], questions["Where was "]
    assert yes_no["variable_status"] == "suggested"
    assert yes_no["issues"] == ["variable_not_approved", "page_not_checked", "not_approved"]
    assert c.post("/api/admin/questions/status", headers=A, json={"ids": [yes_no["id"]], "status": "approved"}).status_code == 400
    # one click can approve the question together with its suggested variable
    r = ok(c.post("/api/admin/questions/status", headers=A,
                  json={"ids": [yes_no["id"], choice["id"]], "status": "approved", "approve_variables": True}))
    assert r["variables_approved"] == ["UACR_Test_Place", "UACR_Test_Received"]
    variables = [v for v in ok(c.get("/api/admin/variables", headers=A)) if v["name"] in ("UACR_Test_Received", "UACR_Test_Place")]
    assert {v["status"] for v in variables} == {"approved"}
    assert choice["response_type"] == "yes_no" and choice["options"] == []
    # the researcher adds answer options to the Yes/No question: it becomes multiple choice and needs approval again
    edit = {k: choice[k] for k in ("text", "variable_id", "respondent_group", "evidence_id", "purpose")}
    choice = ok(c.put(f"/api/admin/questions/{choice['id']}", headers=A, json={
        **edit, "response_type": "single_choice", "options": ["PHC", "CHC", "District hospital", "Private laboratory"]}))
    assert choice["status"] == "draft"
    ok(c.post("/api/admin/questions/status", headers=A, json={"ids": [choice["id"]], "status": "approved"}))
    choice = next(q for q in ok(c.get("/api/admin/questions", headers=A)) if q["id"] == choice["id"])

    # fix 4: printed page detected from the footer (PDF page 2 is printed page 6)
    assert yes_no["evidence"]["page"] == 2 and yes_no["evidence"]["printed_page"] == "6"
    assert choice["evidence"]["printed_page"] == "7" and not choice["evidence"]["page_confirmed"]
    assert choice["options"] == ["PHC", "CHC", "District hospital", "Private laboratory"]

    # fix 8: add a rating-scale question by hand; invalid option sets are refused
    var = variables[0]
    bad = {"text": "How easy was it to get the test?", "variable_id": var["id"], "respondent_group": "ckd_patient",
           "response_type": "scale", "options": ["Hard", "Easy"]}
    assert c.post("/api/admin/questions", headers=A, json=bad).status_code == 400
    scale = ok(c.post("/api/admin/questions", headers=A, json={**bad, "options": [
        "Very difficult", "Difficult", "Neither", "Easy", "Very easy"]}))
    ok(c.post("/api/admin/questions/status", headers=A, json={"ids": [scale["id"]], "status": "approved"}))

    # publishing: blocked until source pages are confirmed
    qn = res["questionnaire_id"]
    ids = [yes_no["id"], choice["id"], scale["id"]]
    qdata = next(x for x in ok(c.get("/api/admin/questionnaires", headers=A)) if x["id"] == qn)
    ok(c.put(f"/api/admin/questionnaires/{qn}", headers=A, json={**qdata, "question_ids": ids}))
    publish = f"/api/admin/questionnaires/{qn}/publish"
    qinfo = next(x for x in ok(c.get("/api/admin/questionnaires", headers=A)) if x["id"] == qn)
    assert not qinfo["ready"] and [r["issues"] for r in qinfo["readiness"]] == [["page_not_checked"], ["page_not_checked"], []]
    r = c.post(publish, headers=A, json={"approved_by": "Dr Reviewer"})
    assert r.status_code == 400 and "check the source page" in r.text
    for q in (yes_no, choice):
        ok(c.patch(f"/api/admin/evidence/{q['evidence']['id']}", headers=A,
                   json={"printed_page": q["evidence"]["printed_page"], "page_confirmed": True}))
    assert next(x for x in ok(c.get("/api/admin/questionnaires", headers=A)) if x["id"] == qn)["ready"]
    version = ok(c.post(publish, headers=A, json={"approved_by": "Dr Reviewer"}))["versions"][-1]
    frozen = {q["id"]: q for q in version["questions"]}
    assert frozen[choice["id"]]["options"][0] == "PHC" and frozen[yes_no["id"]]["evidence"]["page_confirmed"]

    # published options are frozen
    edit = {k: choice[k] for k in ("text", "variable_id", "respondent_group", "evidence_id", "purpose", "response_type")}
    assert c.put(f"/api/admin/questions/{choice['id']}", headers=A, json={**edit, "options": ["PHC", "CHC"]}).status_code == 409

    # public participant link with all three answer types
    link = ok(c.post(f"/api/admin/versions/{version['id']}/public-links", headers=A, json={"expires_in_days": 30}))
    token = link["path"].rsplit("/", 1)[-1]
    form = ok(c.get(f"/api/public/forms/{token}"))
    shown = {q["id"]: q for q in form["questions"]}
    assert "evidence" not in shown[yes_no["id"]] and shown[scale["id"]]["options"][4] == "Very easy"
    submit = f"/api/public/forms/{token}/submit"
    assert c.post(submit, json={"consent_given": True, "answers": {str(yes_no["id"]): "yes"}}).status_code == 400  # incomplete
    bad_answers = {str(yes_no["id"]): "yes", str(choice["id"]): "9", str(scale["id"]): "3"}
    assert c.post(submit, json={"consent_given": True, "answers": bad_answers}).status_code == 400   # option 9 does not exist
    for answers in ({choice["id"]: "1", scale["id"]: "4"}, {choice["id"]: "1", scale["id"]: "2"},
                    {choice["id"]: "3", scale["id"]: "dont_know"}):
        body = {"consent_given": True, "answers": {str(yes_no["id"]): "yes", **{str(k): v for k, v in answers.items()}}}
        ok(c.post(submit, json=body))
    assert ok(c.post(submit, json={"consent_given": False}))["consent_declined"]

    # analytics: choice distribution and average rating
    stats = ok(c.get("/api/admin/analytics", headers=A))
    assert stats["surveys"] == 3
    phc = next(r for r in stats["choice_summary"] if r["answer"] == "PHC")
    assert (phc["count"], phc["percent_of_answered"]) == (2, 66.7)
    assert any(r["answer"] == "Private laboratory" and r["count"] == 0 for r in stats["choice_summary"])
    rating = next(r for r in stats["numeric_summary"] if r["question"].startswith("How easy"))
    assert (rating["n"], rating["mean"]) == (2, 3.0)  # Don't know excluded
    book = openpyxl.load_workbook(io.BytesIO(c.get("/api/admin/export/excel", headers=A).content))
    assert "choice_summary" in book.sheetnames
    header = [cell.value for cell in book["responses"][1]]
    labels = {row[header.index("response_label")] for row in book["responses"].iter_rows(min_row=2, values_only=True)}
    assert {"PHC", "District hospital", "4 – Easy", "Don't know"} <= labels
    names = zipfile.ZipFile(io.BytesIO(c.get("/api/admin/export/csv", headers=A).content)).namelist()
    assert "choice_summary.csv" in names


def test_superseded_editions_are_blocked(c, A, monkeypatch):
    monkeypatch.setattr(gemini, "generate", lambda prompt, schema: draft())
    upload(c, A, "old_edition.pdf", pdf_bytes(["Old edition.", "CKD.\n" + REAL, "Tests.\n" + PLACE]))
    upload(c, A, "new_edition.pdf", pdf_bytes(["New edition 2026.", "CKD.\n" + REAL + " ", "Tests.\n" + PLACE + " "]))
    docs = {d["title"]: d for d in ok(c.get("/api/admin/documents", headers=A))}
    old, new = docs["old edition"], docs["new edition"]

    meta = {"title": old["title"], "source_url": "https://example.gov.in/old.pdf", "issuer": "ICMR",
            "publication_year": "2019", "edition": "1st", "jurisdiction": "India"}
    assert c.patch(f"/api/admin/documents/{old['id']}", headers=A,
                   json={**meta, "canonical_status": "superseded", "superseded_by": old["id"]}).status_code == 400
    saved = ok(c.patch(f"/api/admin/documents/{old['id']}", headers=A,
                       json={**meta, "canonical_status": "superseded", "superseded_by": new["id"]}))
    assert saved["superseded_by_title"] == "new edition" and saved["issuer"] == "ICMR"

    # no generation or analysis from a superseded edition
    assert c.post(f"/api/admin/documents/{old['id']}/generate-patient-questionnaire", headers=A).status_code == 409
    assert c.post(f"/api/admin/documents/{old['id']}/analyse", headers=A).status_code == 409

    # questions already citing it cannot be published
    ok(c.patch(f"/api/admin/documents/{old['id']}", headers=A, json={**meta, "canonical_status": "current"}))
    monkeypatch.setattr(gemini, "generate", lambda prompt, schema: gemini.PatientQuestionnaireDraft(
        title="Old", items=[gemini.PatientQuestionItem(**ITEM, variable_name="UACR_Test_Received", page=2, quote=REAL,
                                                       text="In the past year, did anyone test your urine for kidney damage?")]))
    res = ok(c.post(f"/api/admin/documents/{old['id']}/generate-patient-questionnaire", headers=A))
    q = next(x for x in ok(c.get("/api/admin/questions", headers=A)) if x["id"] == res["question_ids"][0])
    v = next(x for x in ok(c.get("/api/admin/variables", headers=A)) if x["id"] == q["variable_id"])
    ok(c.put(f"/api/admin/variables/{v['id']}", headers=A, json={**v, "status": "approved"}))
    ok(c.post("/api/admin/questions/status", headers=A, json={"ids": [q["id"]], "status": "approved"}))
    ok(c.patch(f"/api/admin/evidence/{q['evidence']['id']}", headers=A, json={"printed_page": "2", "page_confirmed": True}))
    ok(c.patch(f"/api/admin/documents/{old['id']}", headers=A,
               json={**meta, "canonical_status": "superseded", "superseded_by": new["id"]}))
    r = c.post(f"/api/admin/questionnaires/{res['questionnaire_id']}/publish", headers=A, json={"approved_by": "Dr Reviewer"})
    assert r.status_code == 400 and "superseded" in r.text
