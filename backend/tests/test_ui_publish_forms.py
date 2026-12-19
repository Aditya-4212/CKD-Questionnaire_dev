"""Publish page: forms as PDF and Word for drafts and published versions, duplicate, delete, status fields."""
import io
import os
import tempfile

os.environ.setdefault("CKD_DATA_DIR", tempfile.mkdtemp())

import docx  # noqa: E402
import pymupdf  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.main import app  # noqa: E402


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def c():
    config.LOGIN_REQUIRED_OVERRIDE = False
    with TestClient(app) as client:
        yield client
    config.LOGIN_REQUIRED_OVERRIDE = None


@pytest.fixture(scope="module")
def qn(c):
    var = ok(c.post("/api/admin/variables", json={"name": "FormsVar", "definition": "A test variable",
                                                  "measurement": "Share of Yes", "domain_id": 1}))["id"]
    q1 = ok(c.post("/api/admin/questions", json={"text": "Do you know where to get a urine test?", "variable_id": var,
                                                 "respondent_group": "community_member"}))["id"]
    q2 = ok(c.post("/api/admin/questions", json={"text": "Which place is nearest?", "variable_id": var,
                                                 "respondent_group": "community_member", "response_type": "single_choice",
                                                 "options": ["Health centre", "Hospital"]}))["id"]
    return ok(c.post("/api/admin/questionnaires", json={"title": "Forms survey", "respondent_group": "community_member",
                                                        "consent_text": "Do you agree to answer a few questions?",
                                                        "question_ids": [q1, q2]}))


def docx_text(content: bytes) -> str:
    d = docx.Document(io.BytesIO(content))
    return "\n".join(p.text for p in d.paragraphs) + "\n" + d.sections[0].footer.paragraphs[0].text


def test_draft_forms(c, qn):
    assert qn["changed"] is True and qn["responses"] == 0 and qn["active_links"] == 0
    pdf = c.get(f"/api/admin/questionnaires/{qn['id']}/form.pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    text = "".join(page.get_text() for page in pymupdf.open("pdf", pdf.content))
    assert "Draft (not published yet)" in text and "Do you know where to get a urine test?" in text
    assert "Forms_survey_draft.pdf" in pdf.headers["content-disposition"]
    word = c.get(f"/api/admin/questionnaires/{qn['id']}/form.docx")
    assert word.status_code == 200 and "wordprocessingml" in word.headers["content-type"]
    text = docx_text(word.content)
    assert "Draft (not published yet)" in text and "☐ Health centre" in text and "☐ Yes" in text
    assert "Do you agree to answer a few questions?" in text and text.rstrip().endswith("Forms survey · draft")
    assert c.get(f"/api/admin/questionnaires/{qn['id']}/form.xls").status_code == 422


def test_published_forms_and_status(c, qn):
    out = ok(c.post(f"/api/admin/questionnaires/{qn['id']}/publish", json={"approved_by": "Dr Forms", "skip_review": True}))
    v = out["versions"][-1]
    assert out["changed"] is False
    text = docx_text(c.get(f"/api/admin/versions/{v['id']}/form.docx").content)
    assert "Version 1" in text and "Approved by Dr Forms" in text and "Draft" not in text
    pdf_text = "".join(p.get_text() for p in pymupdf.open("pdf", c.get(f"/api/admin/versions/{v['id']}/form.pdf").content))
    assert "Version 1" in pdf_text
    token = ok(c.post(f"/api/admin/versions/{v['id']}/public-links", json={}))["path"].rsplit("/", 1)[1]
    form = ok(c.get(f"/api/public/forms/{token}"))
    ok(c.post(f"/api/public/forms/{token}/submit", json={"consent_given": True,
                                                          "answers": {form["questions"][0]["id"]: "yes", form["questions"][1]["id"]: "1"}}))
    now = next(x for x in ok(c.get("/api/admin/questionnaires")) if x["id"] == qn["id"])
    assert now["responses"] == 1 and now["active_links"] == 1 and now["changed"] is False
    ok(c.put(f"/api/admin/questionnaires/{qn['id']}", json={**now, "title": "Forms survey 2"}))
    assert next(x for x in ok(c.get("/api/admin/questionnaires")) if x["id"] == qn["id"])["changed"] is True


def test_duplicate_and_delete(c, qn):
    copy = ok(c.post(f"/api/admin/questionnaires/{qn['id']}/duplicate"))
    assert copy["title"].endswith("(copy)") and copy["question_ids"] == qn["question_ids"] and copy["versions"] == []
    assert c.delete(f"/api/admin/questionnaires/{qn['id']}").status_code == 409  # published: kept with its answers
    ok(c.delete(f"/api/admin/questionnaires/{copy['id']}"))
    assert all(x["id"] != copy["id"] for x in ok(c.get("/api/admin/questionnaires")))
    empty = ok(c.post("/api/admin/questionnaires", json={"title": "Empty one", "respondent_group": "community_member",
                                                         "consent_text": "Do you agree to answer a few questions?"}))
    assert c.get(f"/api/admin/questionnaires/{empty['id']}/form.pdf").status_code == 400
