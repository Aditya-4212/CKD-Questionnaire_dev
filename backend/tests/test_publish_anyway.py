"""'Publish anyway': publishing after a warning when questions are not fully reviewed."""
import os
import tempfile

os.environ.setdefault("CKD_DATA_DIR", tempfile.mkdtemp())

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


def test_publish_without_full_review(c):
    with SessionLocal() as db:
        doc = Document(title="Anyway source", filename="anyway.pdf", sha256="a" * 64)
        db.add(doc)
        db.commit()
        ev = Evidence(document_id=doc.id, domain_id=1, page_number=3, quote="Check UACR every year")
        var = Variable(name="Anyway_UACR_Yearly", definition="d", measurement="m", domain_id=1,
                       status="suggested", origin="ai")
        db.add_all([ev, var])
        db.commit()
        qs = [Question(text=f"Was your UACR checked this year ({i})?", variable_id=var.id, evidence_id=ev.id,
                       respondent_group="ckd_patient", status="draft", origin="ai", response_type="yes_no", options=[])
              for i in range(2)]
        db.add_all(qs)
        db.commit()
        ids = [q.id for q in qs]

    qn = c.post("/api/admin/questionnaires", json={"title": "Anyway", "respondent_group": "ckd_patient",
                                                    "consent_text": config.DEFAULT_CONSENT, "question_ids": ids}).json()
    assert qn["ready"] is False and qn["can_force"] is True
    url = f"/api/admin/questionnaires/{qn['id']}/publish"

    # without the acknowledgement it is still refused
    assert c.post(url, json={"approved_by": "Dr Test"}).status_code == 400

    # with it, it publishes and the version is marked
    out = c.post(url, json={"approved_by": "Dr Test", "skip_review": True})
    assert out.status_code == 200, out.text
    v = out.json()["versions"][0]
    assert v["reviewed"] is False and v["unreviewed"] == 2 and len(v["questions"]) == 2
    assert v["approval_note"].startswith("[Published without full review")

    # a rejected question still blocks, even with skip_review
    c.post("/api/admin/questions/status", json={"ids": [ids[0]], "status": "rejected"})
    qn = [x for x in c.get("/api/admin/questionnaires").json() if x["id"] == qn["id"]][0]
    assert qn["can_force"] is False
    assert c.post(url, json={"approved_by": "Dr Test", "skip_review": True}).status_code == 400
