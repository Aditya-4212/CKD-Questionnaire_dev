"""CKD/UACR topic guard: only kidney content reaches Gemini and off-topic questions are rejected. Gemini is stubbed."""
import os
import tempfile

os.environ["CKD_DATA_DIR"] = tempfile.mkdtemp()

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.main import app  # noqa: E402
from app.services import gemini, topic  # noqa: E402

KIDNEY = ("People with diabetes should be screened every year with a urine albumin creatinine ratio test at the "
          "PHC. Tobacco use increases the risk of oral cancer among adults in India.")
DELAY = "Patients found to have CKD should have a repeat UACR test within three months of the first result."
TOBACCO_ONLY = "Tobacco cessation counselling should be offered to every adult at every visit to the clinic."


def pdf_bytes(pages):
    doc = pymupdf.open()
    for text in pages:
        doc.new_page().insert_textbox((50, 50, 550, 750), text)
    return doc.tobytes()


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


ITEM = dict(variable_definition="definition text here", measurement="Yes / (Yes + No)", domain="Screening accessibility",
            purpose="Model input", allow_dont_know=True, allow_na=False)


def item(**kw):
    return gemini.PatientQuestionItem(**{**ITEM, **kw})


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
    return {"Authorization": "Bearer " + ok(c.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"}))["token"]}


def upload_and_get(c, A, name, pages):
    ok(c.post("/api/admin/documents", headers=A, files={"files": (f"{name}.pdf", pdf_bytes(pages), "application/pdf")}))
    return next(d for d in ok(c.get("/api/admin/documents", headers=A)) if d["title"] == name.replace("_", " "))


def test_focus_label():
    assert topic.focus("Have you ever had a urine test for protein?") == "UACR"
    assert topic.focus("Has a doctor told you that you have kidney disease?") == "CKD"
    assert topic.focus("Did you get a result?", "the ACR was raised") == "UACR"


def test_generation_stays_on_ckd_uacr(c, A, monkeypatch):
    sent = {}

    def fake(prompt, schema):
        sent["prompt"] = prompt
        return gemini.PatientQuestionnaireDraft(title="Field survey", items=[
            item(variable_name="Ever_UACR_Tested", page=2, quote=KIDNEY[:110],
                 text="Have you ever had a urine test for kidney damage (UACR)?"),
            item(variable_name="Months_To_Repeat_UACR", page=3, quote=DELAY, response_type="number", text="After your first UACR result, how many months until your repeat test?"),
            # real quote on a kidney page, but about tobacco: off-topic
            item(variable_name="Tobacco_Use", page=2, quote="Tobacco use increases the risk of oral cancer among adults",
                 text="Do you currently use tobacco in any form?"),
            # page with no kidney terms is never sent, so citing it fails
            item(variable_name="Counselling", page=4, quote=TOBACCO_ONLY, text="Were you offered tobacco counselling?"),
            item(variable_name="Test_Place", page=2, quote=KIDNEY[:110], response_type="single_choice",
                 options=["PHC", "CHC", "District hospital", "Private lab"], text="Where was your urine test for kidney damage done?"),
        ])
    monkeypatch.setattr(gemini, "generate", fake)
    doc = upload_and_get(c, A, "ncd_module", ["Contents and introduction to the NCD programme.", KIDNEY, DELAY, TOBACCO_ONLY])
    res = ok(c.post(f"/api/admin/documents/{doc['id']}/generate-patient-questionnaire", headers=A))
    # tobacco and wrong-page items are off topic; the number and multiple-choice items are not Yes/No
    assert (res["added"], res["rejected"]) == (1, 4)
    assert "every question must be answerable Yes or No" in sent["prompt"]
    assert "[PAGE 4]" not in sent["prompt"] and "[PAGE 1]" not in sent["prompt"] and "[PAGE 2]" in sent["prompt"]
    assert "UACR" in sent["prompt"] and "screening cascade" in sent["prompt"]

    qs = {q["variable"]: q for q in ok(c.get("/api/admin/questions", headers=A))}
    assert qs["Ever_UACR_Tested"]["focus"] == "UACR" and qs["Ever_UACR_Tested"]["response_type"] == "yes_no"
    assert "Months_To_Repeat_UACR" not in qs and "Test_Place" not in qs
    assert "sd_role" not in qs["Ever_UACR_Tested"]

    # a document with no kidney content cannot generate anything
    none = upload_and_get(c, A, "tobacco_only", [TOBACCO_ONLY, "Second page about tobacco quitlines and support."])
    r = c.post(f"/api/admin/documents/{none['id']}/generate-patient-questionnaire", headers=A)
    assert r.status_code == 502 and "mentions CKD" in r.text
