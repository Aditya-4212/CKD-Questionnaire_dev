"""Checks added in the final review: sidebar/dashboard counts, public link states, the advanced
generator's success path and the duplicate-evidence message."""
import os
import tempfile

os.environ.setdefault("CKD_DATA_DIR", tempfile.mkdtemp())

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Document, Evidence, Page, Question, Variable  # noqa: E402
from app.services import analysis, gemini  # noqa: E402

QUOTE = "Patients with a raised UACR should be referred to a physician for confirmation of chronic kidney disease."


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
def seeded():
    """One document with a CKD page, one approved variable linked to one checked passage, one approved question."""
    with SessionLocal() as db:
        doc = Document(title="Final checks source", filename="final.pdf", sha256="f" * 64, page_count=1)
        db.add(doc)
        db.commit()
        db.add(Page(document_id=doc.id, number=1, printed_label="1", text=f"Intro. {QUOTE} End.", relevance=3))
        ev = Evidence(document_id=doc.id, domain_id=1, page_number=1, printed_page="1", page_confirmed=True, quote=QUOTE)
        db.add(ev)
        db.commit()
        var = Variable(name="Final_Referred", definition="d", measurement="m", domain_id=1, status="approved",
                       origin="manual", evidence_ids=[ev.id])
        db.add(var)
        db.commit()
        q = Question(text="Were you referred after a raised UACR (final check)?", variable_id=var.id, evidence_id=ev.id,
                     respondent_group="ckd_patient", status="approved", origin="manual", response_type="yes_no", options=[])
        db.add(q)
        db.commit()
        return {"doc": doc.id, "ev": ev.id, "var": var.id, "q": q.id}


def ready_count(c):
    return ok(c.get("/api/admin/dashboard"))["questionnaires_ready"]


def test_publish_badge_clears_after_publishing(c, seeded):
    before = ready_count(c)
    qn = ok(c.post("/api/admin/questionnaires", json={"title": "Final badge check", "respondent_group": "ckd_patient",
                                                       "consent_text": config.DEFAULT_CONSENT, "question_ids": [seeded["q"]]}))
    assert ready_count(c) == before + 1           # ready and never published
    ok(c.post(f"/api/admin/questionnaires/{qn['id']}/publish", json={"approved_by": "Dr Test"}))
    assert ready_count(c) == before               # published and unchanged: nothing to do
    ok(c.put(f"/api/admin/questionnaires/{qn['id']}", json={**qn, "title": "Final badge check (v2)"}))
    assert ready_count(c) == before + 1           # draft changed since the last version


def test_public_link_states(c, seeded):
    qn = ok(c.post("/api/admin/questionnaires", json={"title": "Final link check", "respondent_group": "ckd_patient",
                                                       "consent_text": config.DEFAULT_CONSENT, "question_ids": [seeded["q"]]}))
    published = ok(c.post(f"/api/admin/questionnaires/{qn['id']}/publish", json={"approved_by": "Dr Test"}))
    version = published["versions"][0]
    # v25: publishing makes a participant link at once, shown under the title (no expiry)
    auto = published["share_link"]
    assert auto["path"].startswith("/survey/") and auto["version"] == 1 and auto["expires_at"] is None
    assert ok(c.get(f"/api/public/forms/{auto['path'].rsplit('/', 1)[1]}"))["questions"]
    active_before = ok(c.get("/api/admin/dashboard"))["public_links"]
    link = ok(c.post(f"/api/admin/versions/{version['id']}/public-links", json={"expires_in_days": 7, "max_responses": 1}))
    token = link["path"].rsplit("/", 1)[1]
    assert ok(c.get("/api/admin/dashboard"))["public_links"] == active_before  # the new link replaces the automatic one
    listed = next(x for x in ok(c.get("/api/admin/questionnaires")) if x["id"] == qn["id"])
    assert listed["share_link"]["path"] == link["path"]  # the Publish page shows the newest link
    assert c.get(f"/api/public/forms/{auto['path'].rsplit('/', 1)[1]}").status_code == 404  # replaced: no longer works
    sent = ok(c.post(f"/api/public/forms/{token}/submit", json={"consent_given": True, "setting": "urban",
                                                               "answers": {str(seeded["q"]): "yes"}, "observation": ""}))
    row = [x for x in ok(c.get("/api/admin/public-links")) if x["id"] == link["id"]][0]
    assert row["state"] == "full" and row["active"] is False
    assert ok(c.get("/api/admin/dashboard"))["public_links"] == active_before - 1   # a full link is not counted as active
    assert next(x for x in ok(c.get("/api/admin/questionnaires")) if x["id"] == qn["id"])["share_link"] is None
    assert c.get(f"/api/public/forms/{token}").status_code == 410
    ok(c.delete(f"/api/admin/respondents/{sent['respondent_code']}"))  # the tests share one database


def test_advanced_generator_success_path(c, seeded, monkeypatch):
    def fake(prompt, schema, retries=3):
        assert f"EVIDENCE {seeded['ev']}" in prompt
        return gemini.QuestionList(items=[gemini.QuestionItem(
            variable_id=seeded["var"], evidence_id=seeded["ev"], text="Did a doctor explain why you were referred (final)?",
            purpose="Referral", favourable_answer="yes", allow_not_applicable=False)])
    monkeypatch.setattr(gemini, "generate", fake)
    out = ok(c.post("/api/admin/questions/generate", json={"variable_ids": [seeded["var"]], "respondent_group": "ckd_patient"}))
    assert out["added"] == 1 and out["rejected"] == 0


def test_extraction_reports_duplicates(seeded, monkeypatch):
    monkeypatch.setattr(gemini, "generate", lambda prompt, schema, retries=3: gemini.EvidenceList(
        items=[gemini.EvidenceItem(page=1, quote=QUOTE, summary="s", domain="placeholder")]))
    with SessionLocal() as db:
        from app.models import Domain
        name = db.get(Domain, 1).name
    monkeypatch.setattr(gemini, "generate", lambda prompt, schema, retries=3: gemini.EvidenceList(
        items=[gemini.EvidenceItem(page=1, quote=QUOTE, summary="s", domain=name)]))
    analysis.analyse_document(seeded["doc"])
    with SessionLocal() as db:
        doc = db.get(Document, seeded["doc"])
        assert doc.status == "analysed", doc.message
        assert "0 verified evidence items saved, 1 already saved before" in doc.message


def test_builtin_admin_exists_after_startup(c):
    """Created at startup, so the first burst of page requests on a new database cannot race to create it."""
    from app.models import User
    with SessionLocal() as db:
        assert db.query(User).filter(User.username == config.LOCAL_ADMIN).count() == 1
    # and a burst of simultaneous admin requests all succeed
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(lambda p: c.get(p).status_code, ["/api/admin/dashboard", "/api/admin/meta"] * 6))
    assert set(codes) == {200}
