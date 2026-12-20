"""Questionnaires generated directly in Telugu, Hindi, Kannada, Odia, Tamil, Bengali, Nepali or English."""
import os
import tempfile

os.environ.setdefault("CKD_DATA_DIR", tempfile.mkdtemp())

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config, i18n  # noqa: E402
from app.main import app  # noqa: E402
from app.services import gemini  # noqa: E402

QUOTE = "Every person with diabetes should get a urine albumin creatinine ratio (UACR) test once a year."
PLACE = "The UACR sample can be tested at the PHC laboratory or sent to the district hospital."
ITEM = dict(variable_definition="Had a UACR test in the last year", measurement="Yes / (Yes + No)",
            domain="Screening accessibility", purpose="Access to UACR testing", allow_dont_know=True, allow_na=False)
TE_Q = "గత 12 నెలల్లో, కిడ్నీ దెబ్బతినడాన్ని చూపే మూత్ర పరీక్ష (UACR) మీకు చేశారా?"
TE_PLACE = "మీ చివరి UACR మూత్ర పరీక్ష ఎక్కడ చేశారు?"
TE_OPTIONS = ["ప్రాథమిక ఆరోగ్య కేంద్రం", "జిల్లా ఆసుపత్రి", "ప్రైవేట్ ల్యాబ్"]
TE_CONSENT = ("ఈ అధ్యయనం కిడ్నీ వ్యాధి పరీక్షల గురించి. పాల్గొనడం మీ ఇష్టం. మీ పేరు, ఫోన్ నంబర్ నమోదు చేయము. "
              "మీరు పాల్గొనడానికి అంగీకరిస్తారా?")
seen = {}


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def telugu_draft():
    q = gemini.PatientQuestionItemLocal
    return gemini.PatientQuestionnaireDraftLocal(title="కిడ్నీ పరీక్ష సర్వే", consent_text=TE_CONSENT, items=[
        q(**ITEM, variable_name="Lang_UACR_Received", page=2, quote=QUOTE, text=TE_Q,
          english_meaning="In the last 12 months, did you get a urine test that shows kidney damage (UACR)?"),
        # Yes/No only from the AI; the researcher adds the Telugu place options by hand in the test below.
        q(**ITEM, variable_name="Lang_UACR_Place", page=2, quote=PLACE, text=TE_PLACE, english_meaning="Where was your last UACR urine test done? Options: 1) PHC "
                                              "2) District hospital 3) Private lab"),
        # Written in English although Telugu was asked for: must be rejected.
        q(**ITEM, variable_name="Lang_Wrong_Script", page=2, quote=QUOTE,
          text="Did a doctor advise you to get a UACR test?", english_meaning="Did a doctor advise a UACR test?"),
        # No English meaning for the reviewer: rejected.
        q(**ITEM, variable_name="Lang_No_Meaning", page=2, quote=QUOTE,
          text="UACR పరీక్ష చేయించుకోమని డాక్టర్ మీకు చెప్పారా?", english_meaning=""),
    ])


@pytest.fixture(scope="module")
def c():
    original = config.gemini_settings
    config.gemini_settings = lambda: {"api_key": "k", "model": "m", "max_pages": 40, "base_url": ""}
    config.LOGIN_REQUIRED_OVERRIDE = False
    with TestClient(app) as client:
        yield client
    config.gemini_settings = original
    config.LOGIN_REQUIRED_OVERRIDE = None


@pytest.fixture(scope="module")
def doc_id(c):
    pdf = pymupdf.open()
    for text in ["Cover page.", "Chronic kidney disease screening.\n" + QUOTE + "\n" + PLACE]:
        pdf.new_page().insert_textbox((50, 50, 550, 700), text)
    ok(c.post("/api/admin/documents", files={"files": ("language_guide.pdf", pdf.tobytes(), "application/pdf")}))
    return next(d["id"] for d in ok(c.get("/api/admin/documents")) if d["title"] == "language guide")


def test_script_check():
    samples = {"te": TE_Q, "hi": "क्या आपकी पेशाब की जाँच (UACR) हुई?", "ne": "के तपाईंको पिसाब जाँच (UACR) भयो?",
               "kn": "ನಿಮಗೆ ಮೂತ್ರ ಪರೀಕ್ಷೆ (UACR) ಆಗಿದೆಯೇ?", "or": "ଆପଣଙ୍କ ପରିସ୍ରା ପରୀକ୍ଷା (UACR) ହୋଇଛି କି?",
               "ta": "உங்களுக்கு சிறுநீர் பரிசோதனை (UACR) செய்யப்பட்டதா?", "bn": "আপনার প্রস্রাব পরীক্ষা (UACR) হয়েছে কি?"}
    for code, text in samples.items():
        assert i18n.in_language(text, code), code
        assert not i18n.in_language("Did you get a urine test (UACR)?", code), code
    assert not i18n.in_language(samples["te"], "ta")
    assert i18n.in_language("Did you get a urine test?", "en")
    assert set(i18n.LANGUAGE_CODES) == {"en", "te", "hi", "kn", "or", "ta", "bn", "ne"}
    for code in i18n.LANGUAGE_CODES:  # every respondent-screen word exists in every language
        assert set(i18n.UI[code]) == set(i18n.UI["en"]), code


def test_meta_lists_the_eight_languages(c):
    languages = ok(c.get("/api/admin/meta"))["languages"]
    assert [languages[k]["name"] for k in languages] == ["English", "Telugu", "Hindi", "Kannada", "Odia", "Tamil",
                                                          "Bengali", "Nepali"]
    assert languages["or"]["native"] == "ଓଡ଼ିଆ"


def test_generate_directly_in_telugu(c, doc_id, monkeypatch):
    def fake(prompt, schema):
        seen["prompt"], seen["schema"] = prompt, schema
        return telugu_draft()
    monkeypatch.setattr(gemini, "generate", fake)
    res = ok(c.post(f"/api/admin/documents/{doc_id}/generate-patient-questionnaire", json={"language": "te"}))
    assert seen["schema"] is gemini.PatientQuestionnaireDraftLocal
    assert "OUTPUT LANGUAGE: Telugu (తెలుగు)" in seen["prompt"] and "do not translate word for word" in seen["prompt"]
    assert res["added"] == 2 and res["rejected"] == 2 and res["language"] == "te"

    questions = {q["id"]: q for q in ok(c.get("/api/admin/questions"))}
    made = [questions[i] for i in res["question_ids"]]
    assert [q["text"] for q in made] == [TE_Q, TE_PLACE]
    assert all(q["language"] == "te" and q["text_en"] for q in made)
    assert made[1]["response_type"] == "yes_no" and made[1]["options"] == []
    # The researcher adds Telugu answer options to the second question: it becomes multiple choice.
    ok(c.post("/api/admin/questions/status", json={"ids": [made[1]["id"]], "status": "approved", "approve_variables": True}))
    edit = {k: made[1][k] for k in ("text", "text_en", "language", "variable_id", "respondent_group", "evidence_id", "purpose")}
    made[1] = ok(c.put(f"/api/admin/questions/{made[1]['id']}", json={**edit, "response_type": "single_choice", "options": TE_OPTIONS}))
    assert made[1]["options"] == TE_OPTIONS
    qn = next(x for x in ok(c.get("/api/admin/questionnaires")) if x["id"] == res["questionnaire_id"])
    assert qn["language"] == "te" and qn["consent_text"] == TE_CONSENT and qn["title"] == "కిడ్నీ పరీక్ష సర్వే"

    # One questionnaire, one language: an English question cannot be added to the Telugu questionnaire.
    english = next((q for q in questions.values() if q["language"] == "en"), None)
    if english is None:
        var = ok(c.post("/api/admin/variables", json={"name": "Lang_English_Var", "definition": "defined", "measurement": "measured",
                                                      "domain_id": 1, "status": "approved"}))
        english = ok(c.post("/api/admin/questions", json={"text": "Were you tested for UACR?", "variable_id": var["id"],
                                                         "respondent_group": "ckd_patient"}))
    bad = c.put(f"/api/admin/questionnaires/{qn['id']}", json={**qn, "question_ids": [*qn["question_ids"], english["id"]]})
    assert bad.status_code == 400 and "not in Telugu" in bad.text

    # Publish, open the public link, answer in Telugu.
    v = ok(c.post(f"/api/admin/questionnaires/{qn['id']}/publish",
                  json={"approved_by": "Dr Reviewer", "skip_review": True}))["versions"][-1]
    assert v["language"] == "te"
    link = ok(c.post(f"/api/admin/versions/{v['id']}/public-links", json={}))
    token = link["path"].rsplit("/", 1)[1]
    form = ok(c.get(f"/api/public/forms/{token}"))
    assert form["language"] == "te" and form["ui"]["yes"] == "అవును" and form["ui"]["submit"] == "సమాధానాలు పంపండి"
    assert "text_en" not in form["questions"][0]  # reviewers' English never reaches respondents
    ids = [q["id"] for q in form["questions"]]
    code = ok(c.post(f"/api/public/forms/{token}/submit",
                     json={"consent_given": True, "answers": {ids[0]: "yes", ids[1]: "2"}}))["respondent_code"]

    survey = next(s for s in ok(c.get("/api/admin/surveys")) if s["language"] == "te")
    detail = ok(c.get(f"/api/admin/surveys/{survey['id']}"))
    assert detail["answers"][0]["label"] == "అవును (Yes)" and detail["answers"][1]["label"] == TE_OPTIONS[1]
    assert detail["answers"][0]["text_en"].startswith("In the last 12 months")

    data = ok(c.get("/api/admin/analytics"))
    assert any(r["language"] == "te" for r in data["variable_by_language"])

    # The printed form is in Telugu, drawn with a Telugu font.
    r = c.get(f"/api/admin/versions/{v['id']}/form.pdf")
    assert r.status_code == 200
    fonts = {f[3] for page in pymupdf.open("pdf", r.content) for f in page.get_fonts()}
    assert any("Telugu" in f for f in fonts), fonts
    assert "filename*=UTF-8''" in r.headers["content-disposition"]

    ok(c.delete(f"/api/admin/respondents/{code}"))  # leave no survey behind for the other test files
    ok(c.post(f"/api/admin/public-links/{link['id']}/revoke"))


def test_english_generation_is_unchanged(c, doc_id, monkeypatch):
    def fake(prompt, schema):
        seen["prompt"], seen["schema"] = prompt, schema
        return gemini.PatientQuestionnaireDraft(title="Patient UACR survey", items=[gemini.PatientQuestionItem(
            **ITEM, variable_name="Lang_UACR_Received", page=2, quote=QUOTE,
            text="Over the past year, has anyone tested your urine for albumin (the UACR test)?")])
    monkeypatch.setattr(gemini, "generate", fake)
    res = ok(c.post(f"/api/admin/documents/{doc_id}/generate-patient-questionnaire"))  # no body: English
    assert seen["schema"] is gemini.PatientQuestionnaireDraft and "OUTPUT LANGUAGE" not in seen["prompt"]
    assert res["language"] == "en" and res["added"] == 1
    qn = next(x for x in ok(c.get("/api/admin/questionnaires")) if x["id"] == res["questionnaire_id"])
    assert qn["language"] == "en" and qn["consent_text"] == config.DEFAULT_CONSENT


def test_each_language_gets_its_own_prompt(c, doc_id, monkeypatch):
    for code in ("hi", "kn", "or", "ta", "bn", "ne"):
        def fake(prompt, schema, code=code):
            seen[code] = prompt
            return gemini.PatientQuestionnaireDraftLocal(title="x", consent_text="", items=[])
        monkeypatch.setattr(gemini, "generate", fake)
        r = c.post(f"/api/admin/documents/{doc_id}/generate-patient-questionnaire", json={"language": code})
        assert r.status_code == 502  # nothing usable came back
        name, native, script = i18n.LANGUAGES[code]
        assert f"OUTPUT LANGUAGE: {name} ({native})" in seen[code] and f"{script} script" in seen[code]
    assert c.post(f"/api/admin/documents/{doc_id}/generate-patient-questionnaire",
                  json={"language": "fr"}).status_code == 422


def test_written_question_must_match_its_language(c):
    var = ok(c.post("/api/admin/variables", json={"name": "Lang_Manual_Var", "definition": "defined", "measurement": "measured",
                                                  "domain_id": 1, "status": "approved"}))
    base = {"variable_id": var["id"], "respondent_group": "ckd_patient", "language": "ta"}
    r = c.post("/api/admin/questions", json={**base, "text": "Were you tested for UACR?"})
    assert r.status_code == 400 and "Tamil script" in r.text
    q = ok(c.post("/api/admin/questions", json={**base, "text": "உங்களுக்கு UACR பரிசோதனை செய்யப்பட்டதா?",
                                                "text_en": "Were you tested for UACR?"}))
    assert q["language"] == "ta" and q["text_en"] == "Were you tested for UACR?"
