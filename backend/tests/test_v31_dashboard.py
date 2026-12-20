"""v31: the Dashboard's overview numbers (responses, consent, channels, area types, field workers, activity)."""
import os
import tempfile

os.environ.setdefault("CKD_DATA_DIR", tempfile.mkdtemp())

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Question, Variable  # noqa: E402


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def c():
    config.LOGIN_REQUIRED_OVERRIDE = False
    config.FIELD_LOGIN_OVERRIDE = True
    with TestClient(app) as client:
        yield client
    config.LOGIN_REQUIRED_OVERRIDE = None
    config.FIELD_LOGIN_OVERRIDE = None


def test_overview_counts_what_was_collected(c):
    before = ok(c.get("/api/admin/dashboard/overview"))  # other test modules share this database
    with SessionLocal() as db:
        var = Variable(name="Dash_Var", definition="d", measurement="m", domain_id=1, status="approved", origin="manual")
        db.add(var)
        db.commit()
        q = Question(text="Have you had a urine test for kidney damage (dashboard)?", variable_id=var.id,
                     respondent_group="ckd_patient", status="approved", origin="manual", response_type="yes_no", options=[])
        db.add(q)
        db.commit()
        qid = q.id
    qn = ok(c.post("/api/admin/questionnaires", json={"title": "Dashboard survey", "respondent_group": "ckd_patient",
                                                       "consent_text": config.DEFAULT_CONSENT, "question_ids": [qid]}))
    published = ok(c.post(f"/api/admin/questionnaires/{qn['id']}/publish", json={"approved_by": "Dr Test"}))
    version, link = published["versions"][0]["id"], published["share_link"]["path"]
    ok(c.post("/api/admin/field-workers", json={"username": "dash-worker", "full_name": "Kavya", "password": "field-pass-1"}))
    worker = next(w for w in ok(c.get("/api/admin/field-workers")) if w["username"] == "dash-worker")
    ok(c.post("/api/admin/assignments", json={"user_id": worker["id"], "version_id": version}))
    F = {"Authorization": f"Bearer {ok(c.post('/api/auth/login', json={'username': 'dash-worker', 'password': 'field-pass-1'}))['token']}"}

    # two submitted field interviews (rural), one still in progress, one refusal; one participant via the link (urban)
    for _ in range(2):
        sid = ok(c.post("/api/field/surveys", headers=F, json={"version_id": version, "setting": "rural",
                                                               "consent_given": True, "consent_method": "verbal"}))["survey_id"]
        ok(c.put(f"/api/field/surveys/{sid}", headers=F, json={"answers": {str(qid): "yes"}, "submit": True}))
    ok(c.post("/api/field/surveys", headers=F, json={"version_id": version, "setting": "rural", "consent_given": True,
                                                     "consent_method": "verbal"}))
    ok(c.post("/api/field/surveys", headers=F, json={"version_id": version, "setting": "rural", "consent_given": False,
                                                     "consent_method": "verbal"}))
    ok(c.post(f"/api/public/forms/{link.rsplit('/', 1)[1]}/submit",
              json={"consent_given": True, "setting": "urban", "answers": {str(qid): "no"}}))

    o = ok(c.get("/api/admin/dashboard/overview"))
    assert o["submitted"] == before["submitted"] + 3 and o["submitted_last_7_days"] == before["submitted_last_7_days"] + 3
    assert o["in_progress"] == before["in_progress"] + 1
    assert o["consent_declined"] == before["consent_declined"] + 1 and o["consent_given"] == before["consent_given"] + 4
    assert len(o["recent_submissions"]) == len(before["recent_submissions"]) + 3
    assert o["questionnaires_live"] == before["questionnaires_live"] + 1
    channels = dict(o["by_channel"])
    assert channels["Field workers"] >= 2 and channels["Participant link"] >= 1
    assert dict(o["by_area"])["Rural"] >= 2 and dict(o["by_area"])["Urban"] >= 1
    assert dict(o["by_questionnaire"])["Dashboard survey"] == 3
    kavya = next(w for w in o["workers"] if w["username"] == "dash-worker")
    assert (kavya["name"], kavya["submitted"], kavya["last_7_days"], kavya["in_progress"], kavya["declined"]) == ("Kavya", 2, 2, 1, 1)
    assert kavya["last_submission"].endswith("Z") and o["field_workers_active_7_days"] >= 1
    kinds = [e["kind"] for e in o["activity"]]
    assert len(o["activity"]) <= 8 and "response" in kinds
    assert o["activity"][0]["at"] >= o["activity"][-1]["at"]  # newest first
