"""Download a published questionnaire version as a blank PDF form."""
import os
import tempfile

os.environ.setdefault("CKD_DATA_DIR", tempfile.mkdtemp())

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Document, Evidence, Question, Variable  # noqa: E402


@pytest.fixture(scope="module")
def c():
    config.LOGIN_REQUIRED_OVERRIDE = False
    with TestClient(app) as client:
        yield client
    config.LOGIN_REQUIRED_OVERRIDE = None


def test_download_published_form(c):
    with SessionLocal() as db:
        doc = Document(title="Form source", filename="form.pdf", sha256="9e" * 32)
        db.add(doc)
        db.commit()
        ev = Evidence(document_id=doc.id, domain_id=1, page_number=2, quote="Test UACR yearly")
        var = Variable(name="Form_Download_UACR", definition="d", measurement="m", domain_id=1, status="suggested", origin="ai")
        db.add_all([ev, var])
        db.commit()
        specs = [("Was your urine tested for albumin this year?", "yes_no", []),
                 ("How many times did you see a doctor last year?", "number", []),
                 ("Where do you usually get tested?", "single_choice", ["Government hospital", "Private clinic"]),
                 ("How worried are you about your kidneys?", "scale", ["Not at all", "A little", "Very"])]
        qs = [Question(text=t, variable_id=var.id, evidence_id=ev.id, respondent_group="ckd_patient", status="draft",
                       origin="ai", response_type=r, options=o, allow_dont_know=True) for t, r, o in specs]
        db.add_all(qs)
        db.commit()
        ids = [q.id for q in qs]
    qn = c.post("/api/admin/questionnaires", json={"title": "Patient form & test", "respondent_group": "ckd_patient",
                                                    "consent_text": config.DEFAULT_CONSENT, "question_ids": ids}).json()
    v = c.post(f"/api/admin/questionnaires/{qn['id']}/publish",
               json={"approved_by": "Dr Test", "skip_review": True}).json()["versions"][0]

    r = c.get(f"/api/admin/versions/{v['id']}/form.pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert 'filename="Patient_form___test_v1.pdf"' in r.headers["content-disposition"]
    doc = pymupdf.open("pdf", r.content)
    text = "".join(p.get_text() for p in doc)
    for t, _, opts in specs:
        assert t in text
        assert all(o in text for o in opts)
    assert "Don't know" in text and "Page 1 of" in text
    assert c.get("/api/admin/versions/999999/form.pdf").status_code == 404
