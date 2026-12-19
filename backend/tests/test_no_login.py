"""Login switched off (the default for now): admin pages open without a token, and the Field portal
works as whichever field worker the browser names in the X-Field-Worker header."""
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
    config.FIELD_LOGIN_OVERRIDE = False  # the older "pick your name" mode, still available
    with TestClient(app) as client:
        yield client
    config.LOGIN_REQUIRED_OVERRIDE = None
    config.FIELD_LOGIN_OVERRIDE = None


def test_admin_and_field_without_login(c):
    status = ok(c.get("/api/auth/status"))
    assert status["login_required"] is False
    ok(c.get("/api/admin/dashboard"))  # no token needed

    # field worker without a password
    ok(c.post("/api/admin/field-workers", json={"username": "nologin-worker", "full_name": "Asha K"}))
    worker = next(w for w in ok(c.get("/api/admin/field-workers")) if w["username"] == "nologin-worker")
    ok(c.patch(f"/api/admin/field-workers/{worker['id']}", json={"full_name": "Asha Kumari"}))
    assert any(w["full_name"] == "Asha Kumari" for w in ok(c.get("/api/admin/field-workers")))

    # a published one-question questionnaire to assign
    with SessionLocal() as db:
        var = Variable(name="NoLogin_UACR_Tested", definition="Had a UACR test", measurement="Yes/No answer",
                       domain_id=1, status="approved", origin="manual")
        db.add(var)
        db.commit()
        q = Question(text="Have you ever had a urine UACR test?", variable_id=var.id, respondent_group="ckd_patient",
                     status="approved", origin="manual", response_type="yes_no", options=[])
        db.add(q)
        db.commit()
        qid = q.id
    qn = ok(c.post("/api/admin/questionnaires", json={"title": "No-login check", "respondent_group": "ckd_patient",
                                                       "consent_text": config.DEFAULT_CONSENT, "question_ids": [qid]}))
    qn = ok(c.post(f"/api/admin/questionnaires/{qn['id']}/publish", json={"approved_by": "Dr Test"}))
    version_id = qn["versions"][0]["id"]
    ok(c.post("/api/admin/assignments", json={"user_id": worker["id"], "version_id": version_id}))

    # Field portal: refused until a worker is chosen, then works as that worker
    assert c.get("/api/field/assignments").status_code == 400
    H = {"X-Field-Worker": str(worker["id"])}
    assert [a["version_id"] for a in ok(c.get("/api/field/assignments", headers=H))] == [version_id]
    start = ok(c.post("/api/field/surveys", headers=H, json={"version_id": version_id, "setting": "rural",
                                                             "consent_given": True, "consent_method": "verbal"}))
    ok(c.put(f"/api/field/surveys/{start['survey_id']}", headers=H,
             json={"answers": {str(qid): "yes"}, "observation": "", "submit": True}))

    # admin can read the response question by question
    detail = ok(c.get(f"/api/admin/surveys/{start['survey_id']}"))
    assert detail["field_worker"] == "nologin-worker" and detail["setting"] == "rural"
    assert detail["answers"][0]["label"] == "Yes" and detail["consent_method"] == "verbal"
    ok(c.delete(f"/api/admin/respondents/{start['respondent_code']}"))  # the tests share one database

    # a deactivated worker cannot use the Field portal
    ok(c.patch(f"/api/admin/field-workers/{worker['id']}", json={"active": False}))
    assert c.get("/api/field/assignments", headers=H).status_code == 403

    # the built-in admin is never offered for login and its name is reserved
    assert c.post("/api/auth/setup", json={"username": config.LOCAL_ADMIN, "password": "whatever-123"}).status_code in (400, 409)


def test_login_mode_still_enforced(c):
    config.LOGIN_REQUIRED_OVERRIDE = True
    try:
        assert c.get("/api/admin/dashboard").status_code == 401
        assert c.post("/api/admin/field-workers", json={"username": "needs-pass"}).status_code == 401
    finally:
        config.LOGIN_REQUIRED_OVERRIDE = False


def test_env_cannot_turn_login_back_on(monkeypatch):
    # Version 23: login is on by default. When it is switched off (CKD_LOGIN_ENABLED=0), an old LOGIN_REQUIRED=1
    # left in backend/.env still cannot turn it back on.
    monkeypatch.setattr(config, "LOGIN_REQUIRED_OVERRIDE", None)
    monkeypatch.setattr(config, "LOGIN_ENABLED", False)
    monkeypatch.setenv("LOGIN_REQUIRED", "1")
    assert config.login_required() is False
