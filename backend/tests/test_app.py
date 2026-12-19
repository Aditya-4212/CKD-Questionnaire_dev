"""End-to-end tests. Gemini is replaced by a small local stand-in server, so no key or quota is used.
The sample PDF below is invented test text, created on the fly and discarded."""
import io
import json
import os
import re
import tempfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import openpyxl
import pymupdf
import pytest

os.environ["CKD_DATA_DIR"] = tempfile.mkdtemp()

from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.main import app  # noqa: E402

REAL = "UACR testing should be offered to adults with diabetes at primary health centres."
state = {"fail": False}


class FakeGemini(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, body, code=200):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.reply({"models": [{"name": "models/fake-model",
                                "supportedGenerationMethods": ["generateContent"]}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if state["fail"]:
            return self.reply({"error": {"code": 404, "message": "no such model", "status": "NOT_FOUND"}}, 404)
        prompt = body["contents"][0]["parts"][0]["text"]
        if "responseMimeType" not in body.get("generationConfig", {}):
            return self.reply({"candidates": [{"content": {"parts": [{"text": "OK"}]}}]})
        schema = json.dumps(body["generationConfig"].get("responseSchema")
                            or body["generationConfig"].get("responseJsonSchema"))
        if "favourable_answer" in schema:
            vid = int(re.search(r"VARIABLE (\d+)|variable_id=(\d+)", prompt).group(1)
                      or re.search(r"variable_id=(\d+)", prompt).group(1))
            eid = int(re.search(r"EVIDENCE (\d+)|evidence_id=(\d+)", prompt).group(1)
                      or re.search(r"evidence_id=(\d+)", prompt).group(1))
            base = {"variable_id": vid, "purpose": "Availability", "favourable_answer": "yes",
                    "allow_not_applicable": False}
            text = "Is a UACR urine test available where you work?"
            if "Rewrite this survey question" in prompt:
                text = "Can patients get a UACR test at your facility?"
            items = [{**base, "evidence_id": eid, "text": text},
                     {**base, "evidence_id": 99999, "text": "Question citing invented evidence?"}]
        elif "measurement" in schema:
            items = [{"name": "UACR_Test_Availability", "definition": "UACR test offered at facility",
                      "measurement": "Yes / (Yes + No)", "domain": "Screening accessibility",
                      # cite the evidence passages shown in the prompt, as the real model is asked to
                      "evidence_ids": [int(x) for x in re.findall(r"EVIDENCE_ID=(\d+)", prompt)]}]
        else:
            items = [{"page": 1, "quote": REAL, "summary": "Offer UACR.", "domain": "Screening accessibility"},
                     {"page": 1, "quote": "The government provides free UACR tests to every citizen.",
                      "summary": "Invented.", "domain": "Testing affordability"},
                     {"page": 7, "quote": REAL, "summary": "Wrong page.", "domain": "Screening accessibility"}]
        self.reply({"candidates": [{"content": {"role": "model", "parts": [
            {"text": json.dumps({"items": items})}]}, "finishReason": "STOP"}]})


@pytest.fixture(scope="module")
def client():
    config.LOGIN_REQUIRED_OVERRIDE = True  # these tests cover login mode
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeGemini)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    fake = {"api_key": "test-key", "model": "fake-model", "max_pages": 40,
            "base_url": f"http://127.0.0.1:{server.server_port}"}
    original, config.gemini_settings = config.gemini_settings, lambda: fake
    with TestClient(app) as c:
        yield c
    config.gemini_settings = original
    server.shutdown()


def pdf_bytes(text):
    doc = pymupdf.open()
    if text:
        doc.new_page().insert_textbox((50, 50, 550, 750), text)
    else:
        doc.new_page()
    return doc.tobytes()


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def login(client, username, password):
    token = ok(client.post("/api/auth/login", json={"username": username, "password": password}))["token"]
    return {"Authorization": f"Bearer {token}"}


def test_full_workflow(client):
    # setup and login
    assert ok(client.get("/api/auth/status"))["needs_setup"]
    first = {"username": "admin", "password": "admin-pass-1"}
    ok(client.post("/api/auth/setup", json=first))
    assert client.post("/api/auth/setup", json=first).status_code == 409
    assert client.get("/api/admin/dashboard").status_code == 401
    A = login(client, "admin", "admin-pass-1")

    tested = ok(client.post("/api/admin/gemini/test", headers=A))
    assert tested["ok"] and tested["available"] == ["fake-model"]

    # documents
    upload = lambda name, data: ok(client.post("/api/admin/documents", headers=A,
                                                files={"files": (name, data, "application/pdf")}))[0]
    pdf = pdf_bytes("Chronic kidney disease (CKD) screening.\n" + REAL)
    assert upload("guide.pdf", pdf)["outcome"] == "added"
    assert upload("copy.pdf", pdf)["outcome"] == "duplicate"
    assert upload("bad.pdf", b"not a pdf")["outcome"] == "failed"
    assert upload("scan.pdf", pdf_bytes(""))["note"] == "needs_ocr"
    folder = tempfile.mkdtemp()
    with open(os.path.join(folder, "other.pdf"), "wb") as f:
        f.write(pdf_bytes("Kidney disease referral guidance for district hospitals. " * 3))
    assert ok(client.post("/api/admin/documents/import-folder", headers=A,
                          json={"path": folder}))[0]["outcome"] == "added"
    assert os.path.exists(os.path.join(folder, "other.pdf"))
    doc = next(d for d in ok(client.get("/api/admin/documents", headers=A)) if d["title"] == "guide")

    # analysis keeps only quotes that are really on the cited page
    ok(client.post(f"/api/admin/documents/{doc['id']}/analyse", headers=A))
    doc = next(d for d in ok(client.get("/api/admin/documents", headers=A)) if d["id"] == doc["id"])
    assert doc["status"] == "analysed", doc["message"]
    assert "1 verified" in doc["message"] and "2 rejected" in doc["message"]
    evidence = ok(client.get("/api/admin/evidence", headers=A))
    assert [e["quote"] for e in evidence] == [REAL]

    # variables must be approved before use
    assert ok(client.post("/api/admin/variables/suggest", headers=A))["added"] == 1
    var = ok(client.get("/api/admin/variables", headers=A))[0]
    gen = {"variable_ids": [var["id"]], "respondent_group": "doctor", "per_variable": 2}
    assert client.post("/api/admin/questions/generate", headers=A, json=gen).status_code == 400
    ok(client.put(f"/api/admin/variables/{var['id']}", headers=A, json={**var, "status": "approved"}))

    # generation, including rejection of invented evidence
    result = ok(client.post("/api/admin/questions/generate", headers=A, json=gen))
    assert result["added"] == 1 and result["rejected"] == 1
    q = ok(client.get("/api/admin/questions", headers=A))[0]
    assert q["evidence"]["page"] == 1 and q["status"] == "draft"
    q = ok(client.post(f"/api/admin/questions/{q['id']}/regenerate", headers=A))
    assert q["text"].startswith("Can patients")

    manual = ok(client.post("/api/admin/questions", headers=A, json={
        "text": "Do patients miss follow-up visits?", "variable_id": var["id"],
        "respondent_group": "doctor", "reverse_scored": True, "allow_na": True}))
    number = ok(client.post("/api/admin/questions", headers=A, json={
        "text": "Days from screening to referral?", "variable_id": var["id"],
        "respondent_group": "doctor", "response_type": "number"}))

    # publishing needs approval of every question
    qn = ok(client.post("/api/admin/questionnaires", headers=A, json={
        "title": "Doctor survey", "respondent_group": "doctor", "consent_text": config.DEFAULT_CONSENT,
        "question_ids": [q["id"], manual["id"], number["id"]]}))
    publish = f"/api/admin/questionnaires/{qn['id']}/publish"
    assert client.post(publish, headers=A, json={"approved_by": "Test Approver"}).status_code == 400
    ok(client.post("/api/admin/questions/status", headers=A,
                   json={"ids": qn["question_ids"], "status": "approved"}))
    # ...and a reviewer-confirmed source page for every document-grounded question
    assert client.post(publish, headers=A, json={"approved_by": "Test Approver"}).status_code == 400
    eid = q["evidence"]["id"]
    assert client.patch(f"/api/admin/evidence/{eid}", headers=A,
                        json={"printed_page": "", "page_confirmed": True}).status_code == 400
    ok(client.patch(f"/api/admin/evidence/{eid}", headers=A, json={"printed_page": "1", "page_confirmed": True}))
    v1 = ok(client.post(publish, headers=A, json={"approved_by": "Test Approver"}))["versions"][0]

    # editing afterwards does not change the published version
    edit = {k: q[k] for k in ("variable_id", "respondent_group", "evidence_id", "purpose")}
    edited = ok(client.put(f"/api/admin/questions/{q['id']}", headers=A,
                           json={**edit, "text": "Edited wording of the question?"}))
    assert edited["status"] == "draft"
    frozen = ok(client.get("/api/admin/questionnaires", headers=A))[0]["versions"][0]["questions"]
    assert frozen[0]["text"].startswith("Can patients")

    # field workers
    for name in ("asha", "ravi"):
        ok(client.post("/api/admin/field-workers", headers=A, json={"username": name, "password": "field-pass-1"}))
    workers = {w["username"]: w for w in ok(client.get("/api/admin/field-workers", headers=A))}
    F, other = login(client, "asha", "field-pass-1"), login(client, "ravi", "field-pass-1")
    assert client.get("/api/admin/dashboard", headers=F).status_code == 403
    assert client.get("/api/field/assignments", headers=A).status_code == 403
    start = {"version_id": v1["id"], "consent_given": True, "consent_method": "verbal", "setting": "rural"}
    assert client.post("/api/field/surveys", headers=F, json=start).status_code == 403
    ok(client.post("/api/admin/assignments", headers=A,
                   json={"user_id": workers["asha"]["id"], "version_id": v1["id"]}))
    visible = ok(client.get("/api/field/assignments", headers=F))[0]
    assert "evidence" not in visible["questions"][0] and "reverse_scored" not in visible["questions"][0]

    # consent refused: no survey
    assert ok(client.post("/api/field/surveys", headers=F,
                          json={**start, "consent_given": False}))["survey_id"] is None

    # draft, validation, submit
    made = ok(client.post("/api/field/surveys", headers=F, json=start))
    url = f"/api/field/surveys/{made['survey_id']}"
    ids = [str(x["id"]) for x in visible["questions"]]
    ok(client.put(url, headers=F, json={"answers": {ids[0]: "yes"}}))
    assert ok(client.get(url, headers=F))["answers"] == {ids[0]: "yes"}
    assert client.put(url, headers=F, json={"answers": {ids[0]: "yes"}, "submit": True}).status_code == 400
    assert client.put(url, headers=F, json={"answers": {ids[0]: "maybe"}}).status_code == 400
    assert client.put(url, headers=F, json={"answers": {ids[0]: "na"}}).status_code == 400
    assert client.get(url, headers=other).status_code == 404
    full = {"answers": {ids[0]: "yes", ids[1]: "no", ids[2]: "14"}, "observation": "=1+1 note", "submit": True}
    assert ok(client.put(url, headers=F, json=full))["status"] == "submitted"
    assert client.put(url, headers=F, json=full).status_code == 409

    # analytics and export
    data = ok(client.get("/api/admin/analytics", headers=A))
    assert data["surveys"] == 1
    summary = data["variable_summary"][0]
    assert (summary["yes"], summary["no"], summary["favourable_percent"]) == (1, 1, 100.0)
    assert data["numeric_summary"][0]["mean"] == 14
    book = openpyxl.load_workbook(io.BytesIO(client.get("/api/admin/export/excel", headers=A).content))
    assert {"responses", "wide", "variable_summary", "codebook", "observations"} <= set(book.sheetnames)
    assert book["observations"]["C2"].value == "'=1+1 note"
    archive = zipfile.ZipFile(io.BytesIO(client.get("/api/admin/export/csv", headers=A).content))
    assert made["respondent_code"] in archive.read("responses.csv").decode("utf-8-sig")

    # public participant link: no login, consent required, answers enter shared analytics
    public_link = ok(client.post(f"/api/admin/versions/{v1['id']}/public-links", headers=A,
                                 json={"expires_in_days": 30}))
    token = public_link["path"].rsplit("/survey/", 1)[1]
    public_form = ok(client.get(f"/api/public/forms/{token}"))
    assert public_form["title"] == "Doctor survey" and "evidence" not in public_form["questions"][0]
    public_result = ok(client.post(f"/api/public/forms/{token}/submit", json={
        "consent_given": True, "setting": "urban",
        "answers": {ids[0]: "no", ids[1]: "yes", ids[2]: "21"},
    }))
    assert public_result["submitted"] and public_result["respondent_code"].startswith("R-")
    monitored = ok(client.get("/api/admin/surveys", headers=A))
    assert next(s for s in monitored if s["respondent_code"] == public_result["respondent_code"])["field_worker"] == "Public link"
    assert ok(client.get("/api/admin/analytics", headers=A))["surveys"] == 2
    ok(client.post(f"/api/admin/public-links/{public_link['id']}/revoke", headers=A, json={}))
    assert client.get(f"/api/public/forms/{token}").status_code == 404

    # evidence in use cannot be deleted; withdrawal erases data
    assert client.delete(f"/api/admin/documents/{doc['id']}", headers=A).status_code == 409
    ok(client.delete(f"/api/admin/respondents/{made['respondent_code']}", headers=A))
    ok(client.delete(f"/api/admin/respondents/{public_result['respondent_code']}", headers=A))
    assert ok(client.get("/api/admin/analytics", headers=A))["surveys"] == 0

    # Gemini errors reach the user as readable messages
    state["fail"] = True
    error = client.post("/api/admin/questions/generate", headers=A, json=gen)
    assert error.status_code == 502 and "GEMINI_MODEL" in error.json()["detail"]
    state["fail"] = False
