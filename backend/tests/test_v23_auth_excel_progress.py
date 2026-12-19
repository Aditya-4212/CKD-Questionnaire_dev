"""Version 23: login on by default (first run, change password), Excel forms and filled forms, and work in progress
on documents reported by the server (so the Documents page shows it after switching pages or reloading)."""
import io
import os
import tempfile

os.environ.setdefault("CKD_DATA_DIR", tempfile.mkdtemp())

import openpyxl  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Document, Question, Run, Variable, now  # noqa: E402


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def c():
    config.LOGIN_REQUIRED_OVERRIDE = None  # the real default
    config.FIELD_LOGIN_OVERRIDE = None
    with TestClient(app) as client:
        yield client
    config.LOGIN_REQUIRED_OVERRIDE = None


@pytest.fixture(scope="module")
def admin(c):
    """Login is on by default: make (or reuse) an administrator and sign in."""
    assert config.login_required() is True
    if ok(c.get("/api/auth/status"))["needs_setup"]:
        ok(c.post("/api/auth/setup", json={"username": "v23-admin", "full_name": "Admin", "password": "admin-pass-23"}))
        name, password = "v23-admin", "admin-pass-23"
    else:  # an earlier test module made the first administrator; add ours from the command line tool
        from app import cli
        os.environ["CKD_NEW_PASSWORD"] = "admin-pass-23"
        try:
            cli.main(["create-admin", "v23-admin"])
        except SystemExit:
            pass
        finally:
            os.environ.pop("CKD_NEW_PASSWORD", None)
        name, password = "v23-admin", "admin-pass-23"
    token = ok(c.post("/api/auth/login", json={"username": name, "password": password}))["token"]
    return {"Authorization": f"Bearer {token}", "token": token}


def H(admin):
    return {"Authorization": admin["Authorization"]}


# ---------- authentication ----------
def test_login_is_required_by_default(c, admin):
    status = ok(c.get("/api/auth/status"))
    assert status["login_required"] is True and status["needs_setup"] is False
    assert c.get("/api/admin/dashboard").status_code == 401
    assert c.get("/api/admin/documents").status_code == 401
    ok(c.get("/api/admin/dashboard", headers=H(admin)))
    meta = ok(c.get("/api/admin/meta", headers=H(admin)))
    assert meta["field_login_required"] is True


def test_first_administrator_only_from_the_server_computer(c):
    # TestClient counts as the server computer; any other address is refused (see routers/auth.py)
    assert c.post("/api/auth/setup", json={"username": "second-admin", "password": "another-pass-1"}).status_code == 409


def test_change_own_password(c, admin):
    other = ok(c.post("/api/auth/login", json={"username": "v23-admin", "password": "admin-pass-23"}))["token"]
    bad = c.post("/api/auth/password", headers=H(admin), json={"current_password": "wrong", "new_password": "new-pass-2345"})
    assert bad.status_code == 400 and "current password" in bad.json()["detail"]
    same = c.post("/api/auth/password", headers=H(admin), json={"current_password": "admin-pass-23", "new_password": "admin-pass-23"})
    assert same.status_code == 400
    short = c.post("/api/auth/password", headers=H(admin), json={"current_password": "admin-pass-23", "new_password": "short"})
    assert short.status_code == 422
    ok(c.post("/api/auth/password", headers=H(admin), json={"current_password": "admin-pass-23", "new_password": "new-pass-2345"}))
    ok(c.get("/api/admin/dashboard", headers=H(admin)))  # this device stays signed in
    assert c.get("/api/admin/dashboard", headers={"Authorization": f"Bearer {other}"}).status_code == 401  # others end
    assert c.post("/api/auth/login", json={"username": "v23-admin", "password": "admin-pass-23"}).status_code == 401
    ok(c.post("/api/auth/login", json={"username": "v23-admin", "password": "new-pass-2345"}))
    # change it back so the rest of the module keeps working
    ok(c.post("/api/auth/password", headers=H(admin), json={"current_password": "new-pass-2345", "new_password": "admin-pass-23"}))
    assert c.post("/api/auth/password", json={"current_password": "x", "new_password": "yyyyyyyy"}).status_code == 401


def test_field_worker_needs_a_password_and_can_then_work(c, admin):
    r = c.post("/api/admin/field-workers", headers=H(admin), json={"username": "v23-nopass"})
    assert r.status_code == 400 and "password" in r.json()["detail"]
    ok(c.post("/api/admin/field-workers", headers=H(admin), json={"username": "v23-worker", "full_name": "Asha",
                                                                  "password": "mango-river-4827"}))
    token = ok(c.post("/api/auth/login", json={"username": "v23-worker", "password": "mango-river-4827"}))["token"]
    F = {"Authorization": f"Bearer {token}"}
    assert ok(c.get("/api/auth/me", headers=F))["role"] == "field"
    ok(c.get("/api/field/assignments", headers=F))
    assert c.get("/api/admin/dashboard", headers=F).status_code == 403  # a field worker never reaches admin pages
    # hand-over on a shared device = the researcher signs out there; the worker's own login is unaffected
    spare = ok(c.post("/api/auth/login", json={"username": "v23-admin", "password": "admin-pass-23"}))["token"]
    ok(c.post("/api/auth/logout", headers={"Authorization": f"Bearer {spare}"}))
    assert c.get("/api/admin/dashboard", headers={"Authorization": f"Bearer {spare}"}).status_code == 401
    ok(c.get("/api/field/assignments", headers=F))
    # a field worker can change their own password too
    ok(c.post("/api/auth/password", headers=F, json={"current_password": "mango-river-4827", "new_password": "lotus-pearl-1234"}))
    ok(c.post("/api/auth/login", json={"username": "v23-worker", "password": "lotus-pearl-1234"}))


# ---------- documents: work in progress is reported by the server ----------
def test_documents_report_a_generation_in_progress(c, admin):
    with SessionLocal() as db:
        d = Document(title="Guide in progress", filename="g.pdf", sha256="ab" * 32, page_count=3)
        db.add(d)
        db.commit()
        run = Run(kind="questionnaire", document_id=d.id, document_title=d.title, language="te", status="running",
                  steps=[{"title": "Waiting for Gemini", "status": "running"}])
        db.add(run)
        db.commit()
        doc_id, run_id = d.id, run.id
    docs = ok(c.get("/api/admin/documents", headers=H(admin)))
    mine = next(x for x in docs if x["id"] == doc_id)
    assert mine["generating"]["run_id"] == run_id and mine["generating"]["step"] == "Waiting for Gemini"
    assert ok(c.get("/api/admin/dashboard", headers=H(admin)))["documents_working"] >= 1
    with SessionLocal() as db:
        db.get(Run, run_id).status = "done"
        db.commit()
    mine = next(x for x in ok(c.get("/api/admin/documents", headers=H(admin))) if x["id"] == doc_id)
    assert mine["generating"] is None


def test_a_restart_marks_unfinished_generations_as_interrupted():
    from app.main import lifespan
    import asyncio
    with SessionLocal() as db:
        run = Run(kind="questionnaire", document_id=None, status="running", steps=[])
        db.add(run)
        db.commit()
        run_id = run.id

    async def start():
        async with lifespan(app):
            pass
    asyncio.run(start())
    with SessionLocal() as db:
        r = db.get(Run, run_id)
        assert r.status == "error" and "Interrupted by a restart" in r.summary


# ---------- Excel ----------
@pytest.fixture(scope="module")
def published(c, admin):
    with SessionLocal() as db:
        var = Variable(name="V23_Excel", definition="d", measurement="m", domain_id=1, status="approved", origin="manual")
        db.add(var)
        db.commit()
        specs = [("Have you had a urine UACR test?", "yes_no", [], True, False),
                 ("How many times did you see a doctor last year?", "number", [], True, True),
                 ("Where do you usually get tested?", "single_choice", ["Government hospital", "Private clinic"], False, False),
                 ("How worried are you about your kidneys?", "scale", ["Not at all", "A little", "Very"], False, False),
                 ("=SUM(1,2) formula-looking text?", "yes_no", [], False, False)]
        qs = [Question(text=t, variable_id=var.id, respondent_group="ckd_patient", status="approved", origin="manual",
                       response_type=r, options=o, allow_dont_know=dk, allow_na=na) for t, r, o, dk, na in specs]
        db.add_all(qs)
        db.commit()
        ids = [q.id for q in qs]
    qn = ok(c.post("/api/admin/questionnaires", headers=H(admin), json={
        "title": "Excel form test", "respondent_group": "ckd_patient", "consent_text": config.DEFAULT_CONSENT, "question_ids": ids}))
    v = ok(c.post(f"/api/admin/questionnaires/{qn['id']}/publish", headers=H(admin), json={"approved_by": "Dr X"}))["versions"][0]
    worker = next(w for w in ok(c.get("/api/admin/field-workers", headers=H(admin))) if w["username"] == "v23-worker")
    ok(c.post("/api/admin/assignments", headers=H(admin), json={"user_id": worker["id"], "version_id": v["id"]}))
    return {"qn": qn["id"], "version": v["id"], "ids": ids}


def book(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml")
    return openpyxl.load_workbook(io.BytesIO(response.content))


def test_blank_form_as_excel(c, admin, published):
    wb = book(c.get(f"/api/admin/versions/{published['version']}/form.xlsx", headers=H(admin)))
    assert "Form" in wb.sheetnames and "Filled forms" not in wb.sheetnames
    ws = wb["Form"]
    rows = [r for r in ws.iter_rows(min_row=11, values_only=True) if r[0]]
    assert [r[2] for r in rows][:4] == ["Have you had a urine UACR test?", "How many times did you see a doctor last year?",
                                        "Where do you usually get tested?", "How worried are you about your kidneys?"]
    assert rows[0][3] == "Yes / No" and rows[0][4] == "Yes | No | Don't know"  # English: no "English meaning" column
    assert rows[2][4] == "Government hospital | Private clinic" and rows[3][4] == "1 – Not at all | 2 – A little | 3 – Very"
    formula_cell = next(cell for row in ws.iter_rows() for cell in row if cell.value and "SUM(1,2)" in str(cell.value))
    assert formula_cell.data_type == "s"
    lists = [dv.formula1 for dv in ws.data_validations.dataValidation]
    assert any(f and f.startswith("=Lists!") for f in lists) and any(dv.type == "decimal" for dv in ws.data_validations.dataValidation)
    assert wb["Lists"]["A1"].value == "Yes" and wb["Lists"].sheet_state == "hidden"
    # the current draft too
    draft = book(c.get(f"/api/admin/questionnaires/{published['qn']}/form.xlsx", headers=H(admin)))
    assert "Draft" in draft["Form"]["A2"].value


def test_filled_forms_and_one_filled_form_as_excel(c, admin, published):
    token = ok(c.post("/api/auth/login", json={"username": "v23-worker", "password": "lotus-pearl-1234"}))["token"]
    F = {"Authorization": f"Bearer {token}"}
    ids = published["ids"]
    started = ok(c.post("/api/field/surveys", headers=F, json={"version_id": published["version"], "setting": "rural",
                                                               "consent_given": True, "consent_method": "verbal",
                                                               "location": {"latitude": 16.3, "longitude": 80.4}}))
    sid = started["survey_id"]
    ok(c.put(f"/api/field/surveys/{sid}", headers=F, json={"answers": {str(ids[0]): "yes", str(ids[1]): "dont_know",
                                                                         str(ids[2]): "2", str(ids[3]): "3", str(ids[4]): "no"},
                                                             "observation": "Met at PHC", "submit": True}))
    wb = book(c.get(f"/api/admin/versions/{published['version']}/responses.xlsx", headers=H(admin)))
    assert {"Form", "Filled forms", "Answer codes"} <= set(wb.sheetnames)
    rows = list(wb["Filled forms"].values)
    head, first = rows[0], rows[1]
    assert head[0] == "Respondent ID" and head[10].startswith("1. Have you had")
    assert first[0] == started["respondent_code"] and first[1] == "submitted" and first[2] == "v23-worker"
    assert first[7] == 16.3 and first[9] == "Met at PHC"
    assert first[10:15] == ("Yes", "Don't know", "Private clinic", "3 – Very", "No")
    codes = list(wb["Answer codes"].values)
    assert codes[1][2:7] == ("yes", "dont_know", "2", "3", "no")

    one = book(c.get(f"/api/admin/surveys/{sid}/record.xlsx", headers=H(admin)))
    values = [r for r in one["Filled form"].values]
    flat = [v for r in values for v in r if v is not None]
    assert f"Interview {started['respondent_code']}" in flat and "Private clinic" in flat and "16.30000, 80.40000" in flat
    assert c.get("/api/admin/surveys/999999/record.xlsx", headers=H(admin)).status_code == 404
    assert c.get(f"/api/admin/versions/{published['version']}/responses.xlsx").status_code == 401  # login needed


def test_filled_forms_excel_with_no_interviews_yet(c, admin, published):
    qn = ok(c.post(f"/api/admin/questionnaires/{published['qn']}/duplicate", headers=H(admin)))
    v = ok(c.post(f"/api/admin/questionnaires/{qn['id']}/publish", headers=H(admin), json={"approved_by": "Dr Y"}))["versions"][0]
    wb = book(c.get(f"/api/admin/versions/{v['id']}/responses.xlsx", headers=H(admin)))
    assert wb["Filled forms"]["A2"].value == "No forms filled yet."
