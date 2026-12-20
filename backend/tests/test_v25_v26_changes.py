"""Versions 25 and 26: Yes/No questions with the researcher's own options, and the participant link shown under the
questionnaire's name on the Publish page. (The AI generators' Yes/No rule is covered in test_topic, test_studies and
test_review_fixes; the database migration in test_v22_jwt_and_migrations.)"""
import os
import tempfile

os.environ.setdefault("CKD_DATA_DIR", tempfile.mkdtemp())

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config, i18n  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import PublicFormLink, Variable  # noqa: E402

PLACES = ["PHC", "District hospital", "Private laboratory", "Other"]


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
def var_id():
    with SessionLocal() as db:
        var = Variable(name="V26_Test_Place", definition="Where the test was done", measurement="One answer",
                       domain_id=1, status="approved", origin="manual", evidence_ids=[])
        db.add(var)
        db.commit()
        return var.id


def question(c, var_id, text, **extra):
    q = ok(c.post("/api/admin/questions", json={"text": text, "variable_id": var_id, "respondent_group": "ckd_patient", **extra}))
    ok(c.post("/api/admin/questions/status", json={"ids": [q["id"]], "status": "approved"}))
    return q


def edit(c, q, **changes):
    keep = {k: q[k] for k in ("text", "text_en", "language", "variable_id", "respondent_group", "evidence_id", "purpose",
                              "response_type", "options", "allow_dont_know", "allow_na")}
    return ok(c.put(f"/api/admin/questions/{q['id']}", json={**keep, **changes}))


def publish(c, q_ids, title):
    qn = ok(c.post("/api/admin/questionnaires", json={"title": title, "respondent_group": "ckd_patient",
                                                       "consent_text": config.DEFAULT_CONSENT, "question_ids": q_ids}))
    return ok(c.post(f"/api/admin/questionnaires/{qn['id']}/publish", json={"approved_by": "Dr Test"}))


# --- Yes/No questions with the researcher's own options (v25) -------------------------------------------------

def test_new_question_is_yes_no_by_default(c, var_id):
    q = question(c, var_id, "Was your last urine test for kidney damage done at a PHC?")
    assert q["response_type"] == "yes_no" and q["options"] == []


def test_adding_options_makes_multiple_choice_and_back(c, var_id):
    q = question(c, var_id, "Where was your last urine test for kidney damage done?")
    # "+ Add option": Yes, No and a third option are saved as multiple choice (one answer), and need approval again
    more = edit(c, q, response_type="single_choice", options=["Yes", "No", "Applied, waiting"])
    assert more["response_type"] == "single_choice" and more["options"] == ["Yes", "No", "Applied, waiting"]
    assert more["status"] == "draft"
    # "Back to just Yes / No"
    back = edit(c, more, response_type="yes_no", options=[])
    assert back["response_type"] == "yes_no" and back["options"] == []


def test_option_limits(c, var_id):
    q = question(c, var_id, "Which place did you go to for the urine test?")
    assert c.put(f"/api/admin/questions/{q['id']}", json={**{k: q[k] for k in ("text", "variable_id", "respondent_group")},
                                                         "response_type": "single_choice", "options": ["Only one"]}).status_code == 400
    too_many = [f"Place {n}" for n in range(13)]
    assert c.put(f"/api/admin/questions/{q['id']}", json={**{k: q[k] for k in ("text", "variable_id", "respondent_group")},
                                                         "response_type": "single_choice", "options": too_many}).status_code == 400
    assert edit(c, q, response_type="single_choice", options=PLACES)["options"] == PLACES


def test_yes_no_words_exist_in_every_language(c):
    # The edit form fills Yes and No in the question's language from these words.
    ui = ok(c.get("/api/admin/meta"))["ui"]
    for code in i18n.LANGUAGE_CODES:
        assert ui[code]["yes"] and ui[code]["no"], code
    assert (ui["te"]["yes"], ui["te"]["no"]) == ("అవును", "కాదు")


def test_added_options_reach_the_participant(c, var_id):
    q = question(c, var_id, "Where did you get your urine test for kidney damage (v26)?")
    q = edit(c, q, response_type="single_choice", options=PLACES)
    ok(c.post("/api/admin/questions/status", json={"ids": [q["id"]], "status": "approved"}))
    link = publish(c, [q["id"]], "V26 options reach participants")["share_link"]
    token = link["path"].rsplit("/", 1)[1]
    form = ok(c.get(f"/api/public/forms/{token}"))
    assert form["questions"][0]["response_type"] == "single_choice" and form["questions"][0]["options"] == PLACES
    code = ok(c.post(f"/api/public/forms/{token}/submit", json={"consent_given": True, "answers": {str(q["id"]): "3"}}))["respondent_code"]
    survey = next(s for s in ok(c.get("/api/admin/surveys")) if s["respondent_code"] == code)
    detail = ok(c.get(f"/api/admin/surveys/{survey['id']}"))
    assert detail["answers"][0]["label"] == "Private laboratory"


# --- Participant link under the questionnaire's name (v26) ---------------------------------------------------

def test_publishing_makes_a_link_that_is_shown(c, var_id):
    q = question(c, var_id, "Did you get your urine test result explained (v26 link)?")
    qn = publish(c, [q["id"]], "V26 link shown")
    link = qn["share_link"]
    assert link["version"] == 1 and link["path"].startswith("/survey/") and link["expires_at"] is None
    assert qn["active_links"] == 1
    listed = next(x for x in ok(c.get("/api/admin/questionnaires")) if x["id"] == qn["id"])
    assert listed["share_link"]["path"] == link["path"]  # still shown after a reload of the Publish page
    assert ok(c.get(f"/api/public/forms/{link['path'].rsplit('/', 1)[1]}"))["title"] == "V26 link shown"


def test_a_new_version_gets_its_own_link(c, var_id):
    q = question(c, var_id, "Were you told to repeat the urine test (v26 versions)?")
    qn = publish(c, [q["id"]], "V26 two versions")
    first = qn["share_link"]["path"]
    ok(c.put(f"/api/admin/questionnaires/{qn['id']}", json={**qn, "title": "V26 two versions (changed)"}))
    second = ok(c.post(f"/api/admin/questionnaires/{qn['id']}/publish", json={"approved_by": "Dr Test"}))["share_link"]
    assert second["version"] == 2 and second["path"] != first


def test_link_made_before_v26_is_hidden_and_can_be_replaced(c, var_id):
    q = question(c, var_id, "Did you pay for the urine test (v26 old link)?")
    qn = publish(c, [q["id"]], "V26 old link")
    with SessionLocal() as db:  # as if made by v25 or earlier: only the fingerprint is kept
        link = db.query(PublicFormLink).filter_by(version_id=qn["versions"][0]["id"]).one()
        link.share_path = None
        db.commit()
    listed = next(x for x in ok(c.get("/api/admin/questionnaires")) if x["id"] == qn["id"])
    assert listed["share_link"] == {"hidden": True, "version": 1}
    # "Make a link" on the Publish page: a new link that can be shown; the old one stops working
    made = ok(c.post(f"/api/admin/versions/{qn['versions'][0]['id']}/public-links", json={"expires_in_days": None}))
    listed = next(x for x in ok(c.get("/api/admin/questionnaires")) if x["id"] == qn["id"])
    assert listed["share_link"]["path"] == made["path"] and listed["active_links"] == 1


def test_no_working_link_shows_nothing(c, var_id):
    q = question(c, var_id, "Did you visit a nephrologist (v26 disabled)?")
    qn = publish(c, [q["id"]], "V26 disabled link")
    link_id = next(x["id"] for x in ok(c.get("/api/admin/public-links")) if x["version_id"] == qn["versions"][0]["id"])
    ok(c.post(f"/api/admin/public-links/{link_id}/revoke", json={}))
    listed = next(x for x in ok(c.get("/api/admin/questionnaires")) if x["id"] == qn["id"])
    assert listed["share_link"] is None  # the page then offers "Make a link"


def test_draft_has_no_link(c, var_id):
    q = question(c, var_id, "Do you know your kidney test result (v26 draft)?")
    qn = ok(c.post("/api/admin/questionnaires", json={"title": "V26 draft", "respondent_group": "ckd_patient",
                                                       "consent_text": config.DEFAULT_CONSENT, "question_ids": [q["id"]]}))
    listed = next(x for x in ok(c.get("/api/admin/questionnaires")) if x["id"] == qn["id"])
    assert listed["share_link"] is None and listed["versions"] == []


# --- Edit a question from the Publish page (v28) ------------------------------------------------------------

def body_of(q, **changes):
    keep = {k: q[k] for k in ("text", "text_en", "language", "variable_id", "respondent_group", "evidence_id", "purpose",
                              "response_type", "options", "allow_dont_know", "allow_na")}
    return {**keep, **changes}


def test_publish_page_edit_of_a_draft_questionnaire(c, var_id):
    q = question(c, var_id, "Was your urine test done at a government place (v28 draft)?")
    qn = ok(c.post("/api/admin/questionnaires", json={"title": "V28 draft edit", "respondent_group": "ckd_patient",
                                                       "consent_text": config.DEFAULT_CONSENT, "question_ids": [q["id"]]}))
    r = ok(c.put(f"/api/admin/questionnaires/{qn['id']}/questions/{q['id']}",
                 json=body_of(q, response_type="single_choice", options=["Yes", "No", "Applied, waiting"])))
    assert r["replaced"] is None and r["question"]["id"] == q["id"]  # not published yet: edited in place
    assert r["question"]["options"] == ["Yes", "No", "Applied, waiting"] and r["question"]["status"] == "draft"


def test_publish_page_edit_of_a_published_question_makes_a_new_one(c, var_id):
    q = question(c, var_id, "Was your urine test done at a government place (v28 live)?")
    qn = publish(c, [q["id"]], "V28 live edit")
    r = ok(c.put(f"/api/admin/questionnaires/{qn['id']}/questions/{q['id']}",
                 json=body_of(q, response_type="single_choice", options=PLACES)))
    new = r["question"]
    assert r["replaced"] == q["code"] and new["id"] != q["id"] and new["options"] == PLACES and new["status"] == "draft"
    listed = next(x for x in ok(c.get("/api/admin/questionnaires")) if x["id"] == qn["id"])
    assert listed["question_ids"] == [new["id"]] and listed["changed"]  # ready to publish as version 2
    old = next(x for x in ok(c.get("/api/admin/questions")) if x["id"] == q["id"])
    assert old["response_type"] == "yes_no" and old["options"] == []  # answers already collected keep their meaning
    # wording only: the published question itself is edited (no new question)
    ok(c.post("/api/admin/questions/status", json={"ids": [new["id"]], "status": "approved"}))
    v2 = ok(c.post(f"/api/admin/questionnaires/{qn['id']}/publish", json={"approved_by": "Dr Test"}))
    assert v2["versions"][-1]["questions"][0]["options"] == PLACES and v2["share_link"]["version"] == 2
    r = ok(c.put(f"/api/admin/questionnaires/{qn['id']}/questions/{new['id']}",
                 json=body_of(new, text="Where was your urine test done (v28 live, reworded)?")))
    assert r["replaced"] is None and r["question"]["id"] == new["id"]


def test_publish_page_edit_only_for_questions_in_that_questionnaire(c, var_id):
    a = question(c, var_id, "Did you get your urine test result on paper (v28 a)?")
    b = question(c, var_id, "Did you get your urine test result by phone (v28 b)?")
    qn = ok(c.post("/api/admin/questionnaires", json={"title": "V28 other", "respondent_group": "ckd_patient",
                                                       "consent_text": config.DEFAULT_CONSENT, "question_ids": [a["id"]]}))
    assert c.put(f"/api/admin/questionnaires/{qn['id']}/questions/{b['id']}", json=body_of(b)).status_code == 404
