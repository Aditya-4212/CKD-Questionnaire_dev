"""Generation history: every suggestion from every generation is stored, kept or rejected, and can be used later."""
import io
import os
import tempfile

os.environ.setdefault("CKD_DATA_DIR", tempfile.mkdtemp())

import openpyxl  # noqa: E402
import pymupdf  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.main import app  # noqa: E402
from app.services import gemini  # noqa: E402
from tests import test_languages as L  # noqa: E402

PREFIX = "చరిత్ర కోసం: "  # keeps these questions apart from the other test files'
WRONG = "Did a doctor advise you to get a UACR test?"
NO_MEANING = PREFIX + "UACR పరీక్ష చేయించుకోమని డాక్టర్ మీకు చెప్పారా?"
seen = {}


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def draft(extra_wrong=13):
    d = L.telugu_draft()
    for item in d.items:
        if item.text != WRONG:
            item.text = PREFIX + item.text
    wrong = next(i for i in d.items if i.text == WRONG)
    d.items += [wrong.model_copy(update={"text": f"{WRONG} ({n})"}) for n in range(extra_wrong)]
    return d  # 4 + 13 = 17 suggestions: 2 beyond the limit of 15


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
    for text in ["Cover page.", "Chronic kidney disease screening.\n" + L.QUOTE + "\n" + L.PLACE]:
        pdf.new_page().insert_textbox((50, 50, 550, 700), text)
    ok(c.post("/api/admin/documents", files={"files": ("history_guide.pdf", pdf.tobytes(), "application/pdf")}))
    return next(d["id"] for d in ok(c.get("/api/admin/documents")) if d["title"] == "history guide")


def test_every_suggestion_is_stored(c, doc_id, monkeypatch):
    monkeypatch.setattr(gemini, "generate", lambda prompt, schema: draft())
    res = ok(c.post(f"/api/admin/documents/{doc_id}/generate-patient-questionnaire", json={"language": "te"}))
    assert res["added"] == 2 and res["rejected"] == 15

    docs = ok(c.get("/api/admin/history"))
    row = next(r for r in docs if r["document_id"] == doc_id)
    assert row["runs"] == 1 and row["suggestions"] == 17 and row["kept"] == 2 and row["languages"] == ["te"]

    gen = ok(c.get(f"/api/admin/history/{doc_id}"))["generations"][0]
    assert gen["number"] == 1 and gen["run_id"] == res["run_id"] and gen["questionnaire_id"] == res["questionnaire_id"]
    items = gen["items"]
    assert len(items) == 17
    reasons = {i["text"]: i["reason"] for i in items}
    assert reasons[NO_MEANING] == "no English meaning" and reasons[WRONG] == "not written in Telugu"
    assert sum(i["reason"] == "over the limit of 15 questions per generation" for i in items) == 2
    kept = [i for i in items if i["outcome"] == "kept"]
    assert len(kept) == 2 and all(i["question_code"] and i["question_status"] == "draft" for i in kept)
    assert kept[0]["quote"] == L.QUOTE and kept[0]["text_en"]

    # The researcher's later decision shows in the history.
    ok(c.post("/api/admin/questions/status", json={"ids": [kept[0]["question_id"]], "status": "rejected"}))
    again = ok(c.get(f"/api/admin/history/{doc_id}"))["generations"][0]["items"]
    assert next(i for i in again if i["id"] == kept[0]["id"])["question_status"] == "rejected"


def test_use_a_rejected_suggestion(c, doc_id):
    gen = ok(c.get(f"/api/admin/history/{doc_id}"))["generations"][0]
    by_text = {i["text"]: i for i in gen["items"]}

    used = ok(c.post(f"/api/admin/history/items/{by_text[NO_MEANING]['id']}/use",
                     json={"questionnaire_id": gen["questionnaire_id"]}))
    assert used["language"] == "te" and used["evidence"] is True and used["added_to"]
    question = next(q for q in ok(c.get("/api/admin/questions")) if q["id"] == used["question_id"])
    assert question["status"] == "draft" and question["text"] == NO_MEANING and question["evidence"]["quote"] == L.QUOTE
    qn = next(x for x in ok(c.get("/api/admin/questionnaires")) if x["id"] == gen["questionnaire_id"])
    assert used["question_id"] in qn["question_ids"]
    assert c.post(f"/api/admin/history/items/{by_text[NO_MEANING]['id']}/use").status_code == 409  # only once

    # Rejected for being in English although Telugu was asked: it becomes an English question, not a Telugu one.
    wrong = ok(c.post(f"/api/admin/history/items/{by_text[WRONG]['id']}/use"))
    assert wrong["language"] == "en"
    bad = c.post(f"/api/admin/history/items/{by_text[WRONG + ' (1)']['id']}/use",
                 json={"questionnaire_id": gen["questionnaire_id"]})
    assert bad.status_code == 400 and "language" in bad.text


def test_new_suggestions_and_numbering(c, doc_id, monkeypatch):
    def fake(prompt, schema):
        seen["sampling"] = gemini._sampling()
        d = draft(extra_wrong=0)
        for item in d.items:
            item.text = item.text.replace(PREFIX, PREFIX + "మళ్ళీ ")  # "again": different wording this time
        return d
    monkeypatch.setattr(gemini, "generate", fake)
    ok(c.post(f"/api/admin/documents/{doc_id}/generate-patient-questionnaire", json={"language": "te", "fresh": True}))
    assert seen["sampling"]["seed"] != gemini.SEED and seen["sampling"]["temperature"] > 0
    assert gemini._sampling()["seed"] == gemini.SEED  # back to repeatable answers afterwards
    gens = ok(c.get(f"/api/admin/history/{doc_id}"))["generations"]
    assert [g["number"] for g in gens] == [2, 1] and gens[0]["fresh"] is True


def test_failed_generation_keeps_its_suggestions(c, doc_id, monkeypatch):
    d = draft(extra_wrong=0)
    d.items = [i for i in d.items if i.text in (WRONG, NO_MEANING)]
    monkeypatch.setattr(gemini, "generate", lambda prompt, schema: d)
    assert c.post(f"/api/admin/documents/{doc_id}/generate-patient-questionnaire", json={"language": "te"}).status_code == 502
    gen = ok(c.get(f"/api/admin/history/{doc_id}"))["generations"][0]
    assert gen["number"] == 3 and gen["status"] == "error" and len(gen["items"]) == 2
    assert all(i["outcome"] == "rejected" for i in gen["items"])


def test_export_everything(c, doc_id):
    r = c.get(f"/api/admin/history-export?document_id={doc_id}")
    assert r.status_code == 200
    sheet = openpyxl.load_workbook(io.BytesIO(r.content)).active
    header = [cell.value for cell in sheet[1]]
    assert {"question", "english_meaning", "app_check", "reason", "review_status"} <= set(header)
    assert sheet.max_row - 1 == 17 + 4 + 2
