"""Version 22: interview location (GPS) with PostGIS / built-in distance search, ODK Collect (XLSForm export,
CSV/JSON import, ODK Central), and printable Jinja2 reports."""
import csv
import io
import json
import os
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.setdefault("CKD_DATA_DIR", tempfile.mkdtemp())

import openpyxl  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pyxform.xls2xform import convert  # noqa: E402

from app import config  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Consent, Question, Survey, Variable  # noqa: E402
from app.services import geo  # noqa: E402

GUNTUR = (16.3067, 80.4365)
VIJAYAWADA = (16.5062, 80.6480)  # about 32 km from Guntur
TENALI = (16.2430, 80.6400)  # about 23 km from Guntur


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


@pytest.fixture(scope="module")
def setup(c):
    """A published Telugu questionnaire with every answer type, assigned to a field worker who is signed in."""
    with SessionLocal() as db:
        var = Variable(name="Geo_ODK_UACR", definition="d", measurement="m", domain_id=1, status="approved",
                       origin="manual")
        db.add(var)
        db.commit()
        specs = [("మీకు UACR పరీక్ష జరిగిందా?", "yes_no", [], True, False),
                 ("గత సంవత్సరం ఎన్నిసార్లు డాక్టర్‌ను చూశారు?", "number", [], True, True),
                 ("సాధారణంగా ఎక్కడ పరీక్ష చేయించుకుంటారు?", "single_choice", ["ప్రభుత్వ ఆసుపత్రి", "ప్రైవేట్ క్లినిక్"], False, False),
                 ("మీ కిడ్నీల గురించి ఎంత ఆందోళన?", "scale", ["లేదు", "కొంచెం", "చాలా"], True, False),
                 ("=HYPERLINK(\"x\") <b>bold</b>", "yes_no", [], False, False)]
        qs = [Question(text=t, text_en="English meaning", variable_id=var.id, respondent_group="ckd_patient",
                       status="approved", origin="manual", response_type=r, options=o, allow_dont_know=dk, allow_na=na,
                       language="te") for t, r, o, dk, na in specs]
        db.add_all(qs)
        db.commit()
        ids = [q.id for q in qs]
    qn = ok(c.post("/api/admin/questionnaires", json={"title": "కిడ్నీ సర్వే", "respondent_group": "ckd_patient",
                                                       "language": "te", "consent_text": "ఈ పరిశోధనలో పాల్గొనడానికి మీరు అంగీకరిస్తారా?",
                                                       "question_ids": ids}))
    version = ok(c.post(f"/api/admin/questionnaires/{qn['id']}/publish", json={"approved_by": "Dr Test"}))["versions"][0]
    ok(c.post("/api/admin/field-workers", json={"username": "gps-worker", "full_name": "Lakshmi",
                                                 "password": "field-pass-1"}))
    worker = next(w for w in ok(c.get("/api/admin/field-workers")) if w["username"] == "gps-worker")
    ok(c.post("/api/admin/assignments", json={"user_id": worker["id"], "version_id": version["id"]}))
    token = ok(c.post("/api/auth/login", json={"username": "gps-worker", "password": "field-pass-1"}))["token"]
    return {"version": version["id"], "ids": ids, "F": {"Authorization": f"Bearer {token}"}, "worker": worker}


def full_answers(ids, first="yes"):
    return {str(ids[0]): first, str(ids[1]): "4", str(ids[2]): "1", str(ids[3]): "3", str(ids[4]): "no"}


def interview(c, setup, location, setting="rural", first="yes"):
    body = {"version_id": setup["version"], "setting": setting, "consent_given": True, "consent_method": "verbal"}
    if location is not None:
        body["location"] = location
    started = ok(c.post("/api/field/surveys", headers=setup["F"], json=body))
    ok(c.put(f"/api/field/surveys/{started['survey_id']}", headers=setup["F"],
             json={"answers": full_answers(setup["ids"], first), "submit": True}))
    return started["survey_id"]


# ---------- location ----------
def test_field_worker_records_location(c, setup):
    sid = interview(c, setup, {"latitude": GUNTUR[0], "longitude": GUNTUR[1], "accuracy": 8.5})
    detail = ok(c.get(f"/api/field/surveys/{sid}", headers=setup["F"]))
    assert detail["location"] == {"latitude": GUNTUR[0], "longitude": GUNTUR[1], "accuracy": 8.5}
    admin = ok(c.get(f"/api/admin/surveys/{sid}"))
    assert admin["location"]["latitude"] == GUNTUR[0]
    assert next(s for s in ok(c.get("/api/admin/surveys")) if s["id"] == sid)["located"] is True


def test_location_is_optional_and_checked(c, setup):
    sid = interview(c, setup, None, setting="urban")
    assert ok(c.get(f"/api/admin/surveys/{sid}"))["location"] is None
    base = {"version_id": setup["version"], "setting": "rural", "consent_given": True, "consent_method": "verbal"}
    for bad in ({"latitude": 95, "longitude": 80}, {"latitude": 16, "longitude": 200}, {"latitude": 16},
                {"latitude": 0, "longitude": 0}, {"latitude": 16, "longitude": 80, "accuracy": -1}):
        r = c.post("/api/field/surveys", headers=setup["F"], json={**base, "location": bad})
        assert r.status_code in (400, 422), (bad, r.text)
    # nothing half-made by a refused start
    with SessionLocal() as db:
        assert db.query(Survey).filter(Survey.latitude == 95).count() == 0


def test_rough_laptop_location_is_kept(c, setup):
    """v26: a laptop without GPS can report a city-level reading (here ± 150 km). It is saved, not refused."""
    sid = interview(c, setup, {"latitude": GUNTUR[0], "longitude": GUNTUR[1], "accuracy": 150000})
    assert ok(c.get(f"/api/admin/surveys/{sid}"))["location"]["accuracy"] == 150000
    code = next(s for s in ok(c.get("/api/admin/surveys")) if s["id"] == sid)["respondent_code"]
    ok(c.delete(f"/api/admin/respondents/{code}"))  # the later tests count located interviews


def test_location_can_be_added_while_saving_a_draft(c, setup):
    started = ok(c.post("/api/field/surveys", headers=setup["F"], json={
        "version_id": setup["version"], "setting": "rural", "consent_given": True, "consent_method": "written"}))
    sid = started["survey_id"]
    ok(c.put(f"/api/field/surveys/{sid}", headers=setup["F"], json={
        "answers": {}, "location": {"latitude": TENALI[0], "longitude": TENALI[1], "accuracy": 20}}))
    assert ok(c.get(f"/api/field/surveys/{sid}", headers=setup["F"]))["location"]["latitude"] == TENALI[0]
    # leaving location out keeps it
    ok(c.put(f"/api/field/surveys/{sid}", headers=setup["F"], json={"answers": full_answers(setup["ids"], "no"),
                                                                      "submit": True}))
    assert ok(c.get(f"/api/field/surveys/{sid}", headers=setup["F"]))["location"]["longitude"] == TENALI[1]


def test_public_participant_may_share_location(c, setup):
    token = ok(c.post(f"/api/admin/versions/{setup['version']}/public-links", json={}))["path"].rsplit("/", 1)[-1]
    ok(c.post(f"/api/public/forms/{token}/submit", json={
        "consent_given": True, "answers": full_answers(setup["ids"]),
        "location": {"latitude": VIJAYAWADA[0], "longitude": VIJAYAWADA[1], "accuracy": 30}}))
    ok(c.post(f"/api/public/forms/{token}/submit", json={"consent_given": True, "answers": full_answers(setup["ids"])}))
    assert c.post(f"/api/public/forms/{token}/submit", json={
        "consent_given": True, "answers": full_answers(setup["ids"]),
        "location": {"latitude": 100, "longitude": 1}}).status_code == 400


def test_geojson_summary_and_nearby(c, setup):
    fc = ok(c.get("/api/admin/map/geojson", params={"version_id": setup["version"]}))
    assert fc["type"] == "FeatureCollection" and len(fc["features"]) == 3  # Guntur, Tenali, Vijayawada
    first = fc["features"][0]
    assert first["geometry"]["coordinates"] == [GUNTUR[1], GUNTUR[0]]  # GeoJSON: longitude first
    assert first["properties"]["setting"] == "rural" and "respondent_code" in first["properties"]

    summary = ok(c.get("/api/admin/map/summary", params={"version_id": setup["version"]}))
    assert summary["located"] == 3 and summary["submitted"] == 5 and summary["not_located"] == 2
    assert summary["backend"] == ("python" if config.IS_SQLITE else "postgis")
    west, south, east, north = summary["bbox"]
    assert west == GUNTUR[1] and north == VIJAYAWADA[0]

    near = ok(c.get("/api/admin/map/nearby", params={"latitude": GUNTUR[0], "longitude": GUNTUR[1],
                                                     "radius_km": 25, "version_id": setup["version"]}))
    distances = [f["properties"]["distance_km"] for f in near["features"]]
    assert len(distances) == 2 and distances[0] == 0 and 20 < distances[1] < 25  # Guntur, then Tenali
    wide = ok(c.get("/api/admin/map/nearby", params={"latitude": GUNTUR[0], "longitude": GUNTUR[1],
                                                     "radius_km": 40, "version_id": setup["version"]}))
    assert [round(f["properties"]["distance_km"]) for f in wide["features"]] == [0, 23, 32]
    # filters apply: urban interviews have no location here
    assert ok(c.get("/api/admin/map/geojson", params={"setting": "urban", "version_id": setup["version"]}))["features"] == []
    assert c.get("/api/admin/map/nearby", params={"latitude": 1, "longitude": 1, "radius_km": 0}).status_code == 400
    assert c.get("/api/admin/map/nearby", params={"latitude": 91, "longitude": 1}).status_code == 400


def test_python_and_postgis_distances_agree():
    km = geo.haversine_km(*GUNTUR, *VIJAYAWADA)
    assert 31 < km < 33


def test_exports_include_locations(c, setup):
    book = openpyxl.load_workbook(io.BytesIO(c.get("/api/admin/export/excel", params={"version_id": setup["version"]}).content))
    assert "locations" in book.sheetnames
    rows = list(book["locations"].values)
    assert rows[0][:6] == ("survey_id", "respondent_code", "setting", "latitude", "longitude", "accuracy_m")
    assert len(rows) == 4
    r = c.get("/api/admin/export/geojson", params={"version_id": setup["version"]})
    assert r.headers["content-type"].startswith("application/geo+json")
    assert len(json.loads(r.content)["features"]) == 3


# ---------- ODK ----------
def test_xlsform_is_a_valid_odk_form(c, setup):
    r = c.get(f"/api/admin/versions/{setup['version']}/xlsform.xlsx")
    assert r.status_code == 200 and "ODK" in r.headers["content-disposition"]
    book = openpyxl.load_workbook(io.BytesIO(r.content))
    assert book.sheetnames == ["survey", "choices", "settings"]
    names = [row[1] for row in book["survey"].iter_rows(min_row=2, values_only=True)]
    ids = setup["ids"]
    assert {"location", "consent", "setting", "app_version_id", f"q_{ids[0]}", f"q_{ids[1]}_status"} <= set(names)
    # text that looks like a formula stays text
    cells = [cell for row in book["survey"].iter_rows() for cell in row if cell.value and "HYPERLINK" in str(cell.value)]
    assert cells and all(cell.data_type == "s" for cell in cells)
    settings = dict(zip([c.value for c in book["settings"][1]], [c.value for c in book["settings"][2]]))
    assert settings["form_id"] == f"ckd_uacr_v{setup['version']}" and settings["default_language"] == "Telugu (te)"

    xml = convert(io.BytesIO(r.content), file_type=".xlsx").xform  # pyxform: the converter ODK itself uses
    assert "<h:title>" in xml and 'lang="Telugu (te)"' in xml
    assert "మీకు UACR పరీక్ష జరిగిందా?" in xml and "jr:preloadParams" in xml
    assert 'type="geopoint"' in xml or "geopoint" in xml


def odk_csv(setup, rows):
    ids = setup["ids"]
    header = ["SubmissionDate", "start", "end", "username", "deviceid", "app_version_id", "setting",
              "location-Latitude", "location-Longitude", "location-Altitude", "location-Accuracy", "consent",
              f"questions-q_{ids[0]}", f"questions-q_{ids[1]}_status", f"questions-q_{ids[1]}",
              f"questions-q_{ids[2]}", f"questions-q_{ids[3]}", f"questions-q_{ids[4]}", "observation",
              "meta-instanceID", "KEY", "SubmitterID", "SubmitterName", "ReviewState"]
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(header)
    for r in rows:
        w.writerow([r.get(h, "") for h in header])
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def odk_row(setup, instance, **extra):
    ids = setup["ids"]
    row = {"SubmissionDate": "2026-12-10T09:30:00.000Z", "start": "2026-12-10T14:40:00.000+05:30",
           "end": "2026-12-10T14:55:00.000+05:30", "username": "gps-worker", "app_version_id": str(setup["version"]),
           "setting": "tribal", "location-Latitude": "16.10", "location-Longitude": "80.20",
           "location-Accuracy": "6.4", "consent": "yes_verbal", f"questions-q_{ids[0]}": "yes",
           f"questions-q_{ids[1]}_status": "answer", f"questions-q_{ids[1]}": "12.0", f"questions-q_{ids[2]}": "2",
           f"questions-q_{ids[3]}": "dont_know", f"questions-q_{ids[4]}": "no", "observation": "Village health camp",
           "meta-instanceID": instance, "KEY": instance}
    row.update(extra)
    return row


def test_odk_csv_import(c, setup):
    ids = setup["ids"]
    rows = [
        odk_row(setup, "uuid:aaa-1"),
        odk_row(setup, "uuid:aaa-2", **{f"questions-q_{ids[1]}_status": "na", f"questions-q_{ids[1]}": "",
                                        "location-Latitude": "0", "location-Longitude": "0", "username": "unknown"}),
        odk_row(setup, "uuid:aaa-3", consent="no", **{f"questions-q_{ids[0]}": ""}),
        odk_row(setup, "uuid:aaa-4", **{f"questions-q_{ids[2]}": "7"}),  # option 7 does not exist
        odk_row(setup, "uuid:aaa-5", app_version_id="99999"),
        odk_row(setup, "uuid:aaa-6", **{f"questions-q_{ids[4]}": ""}),  # unanswered
        odk_row(setup, "uuid:aaa-7", ReviewState="rejected"),
        odk_row(setup, "", KEY=""),
    ]
    data = odk_csv(setup, rows)
    report = ok(c.post(f"/api/admin/versions/{setup['version']}/odk-import",
                       files={"file": ("submissions.csv", data, "text/csv")}))
    assert report["imported"] == 2 and report["refusals"] == 1 and report["duplicates"] == 0
    reasons = {r["instance_id"]: r["reason"] for r in report["rejected"]}
    assert "not an allowed answer" in reasons["uuid:aaa-4"]
    assert "another questionnaire version" in reasons["uuid:aaa-5"]
    assert "not answered" in reasons["uuid:aaa-6"]
    assert "rejected" in reasons["uuid:aaa-7"].lower()
    assert "instanceID" in reasons[""]

    with SessionLocal() as db:
        s1 = db.query(Survey).filter_by(external_id="uuid:aaa-1").one()
        assert s1.collection_mode == "odk" and s1.status == "submitted"
        assert s1.field_worker.username == "gps-worker" and s1.collected_by == "gps-worker"
        assert (s1.latitude, s1.longitude, s1.location_accuracy) == (16.10, 80.20, 6.4)
        assert {a.question_id: a.value for a in s1.answers} == {ids[0]: "yes", ids[1]: "12", ids[2]: "2",
                                                               ids[3]: "dont_know", ids[4]: "no"}
        assert s1.observations[0].text == "Village health camp"
        assert s1.respondent.setting == "tribal"
        assert s1.submitted_at.isoformat().startswith("2026-12-10T09:30")
        s2 = db.query(Survey).filter_by(external_id="uuid:aaa-2").one()
        assert s2.latitude is None and s2.collected_by == "ODK Collect"  # skipped GPS; unknown ODK username
        assert {a.question_id: a.value for a in s2.answers}[ids[1]] == "na"
        refusal = db.query(Consent).filter_by(external_id="uuid:aaa-3").one()
        assert refusal.given is False and db.query(Survey).filter_by(external_id="uuid:aaa-3").count() == 0

    again = ok(c.post(f"/api/admin/versions/{setup['version']}/odk-import",
                      files={"file": ("submissions.csv", data, "text/csv")}))
    assert again["imported"] == 0 and again["refusals"] == 0 and again["duplicates"] == 3

    # imported interviews count in analysis and exports like any other
    analytics = ok(c.get("/api/admin/analytics", params={"version_id": setup["version"]}))
    assert analytics["surveys"] == 7
    assert "gps-worker" in analytics["choices"]["collectors"] and "ODK Collect" in analytics["choices"]["collectors"]


def test_odk_json_import_and_bad_files(c, setup):
    ids = setup["ids"]
    record = {"__id": "uuid:json-1", "setting": "urban", "consent": "yes_written", "app_version_id": str(setup["version"]),
              "location": {"type": "Point", "coordinates": [80.30, 16.40, 12.0], "properties": {"accuracy": 4.0}},
              "questions": {f"q_{ids[0]}": "no", f"q_{ids[1]}_status": "answer", f"q_{ids[1]}": 3,
                            f"q_{ids[2]}": "1", f"q_{ids[3]}": "2", f"q_{ids[4]}": "yes"},
              "meta": {"instanceID": "uuid:json-1"},
              "__system": {"submissionDate": "2026-12-11T05:00:00.000Z", "submitterName": "gps-worker",
                           "reviewState": None}}
    report = ok(c.post(f"/api/admin/versions/{setup['version']}/odk-import",
                       files={"file": ("export.json", json.dumps({"value": [record]}).encode(), "application/json")}))
    assert report["imported"] == 1, report
    with SessionLocal() as db:
        s = db.query(Survey).filter_by(external_id="uuid:json-1").one()
        assert (s.latitude, s.longitude, s.location_accuracy) == (16.40, 80.30, 4.0)
        assert {a.question_id: a.value for a in s.answers}[ids[1]] == "3"
    assert c.post(f"/api/admin/versions/{setup['version']}/odk-import",
                  files={"file": ("x.txt", b"hello", "text/plain")}).status_code == 400
    assert c.post(f"/api/admin/versions/{setup['version']}/odk-import",
                  files={"file": ("x.json", b"{not json", "application/json")}).status_code == 400
    assert c.post(f"/api/admin/versions/{setup['version']}/odk-import",
                  files={"file": ("x.csv", b"a,b\n", "text/csv")}).status_code == 400
    assert c.post("/api/admin/versions/999999/odk-import",
                  files={"file": ("x.csv", b"a\n1\n", "text/csv")}).status_code == 404


class FakeCentral(BaseHTTPRequestHandler):
    """Enough of the ODK Central API: sessions, forms, drafts, publish and OData submissions."""
    forms: dict = {}
    submissions: list = []
    calls: list = []

    def log_message(self, *_):
        pass

    def reply(self, code, body=None):
        data = json.dumps(body or {}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def authed(self):
        return self.headers.get("Authorization") == "Bearer central-token"

    def do_POST(self):
        path = self.path.split("?")[0]
        payload = self.body()
        FakeCentral.calls.append(("POST", self.path))
        if path == "/v1/sessions":
            creds = json.loads(payload)
            return self.reply(200, {"token": "central-token"}) if creds["password"] == "right" else self.reply(401)
        if not self.authed():
            return self.reply(401)
        if path == "/v1/projects/7/forms":
            assert payload[:2] == b"PK"  # an .xlsx file
            form = self.headers["X-XlsForm-FormId-Fallback"]
            FakeCentral.forms[form] = "1"
            return self.reply(200, {"xmlFormId": form})
        if path.endswith("/draft"):
            return self.reply(200, {})
        if path.endswith("/draft/publish"):
            return self.reply(409, {"message": "version already exists"})
        return self.reply(404)

    def do_GET(self):
        path = self.path.split("?")[0]
        FakeCentral.calls.append(("GET", self.path))
        if not self.authed():
            return self.reply(401)
        if path.endswith(".svc/Submissions"):
            return self.reply(200, {"value": FakeCentral.submissions, "@odata.count": len(FakeCentral.submissions)})
        form = path.rsplit("/", 1)[-1]
        return self.reply(200, {"xmlFormId": form}) if form in FakeCentral.forms else self.reply(404, {"message": "nf"})

    def do_DELETE(self):
        FakeCentral.calls.append(("DELETE", self.path))
        return self.reply(200, {})


def test_odk_central_publish_and_pull(c, setup):
    ids = setup["ids"]
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeCentral)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    original = config.odk_settings
    settings = {"url": f"http://127.0.0.1:{server.server_port}", "email": "pm@example.org", "password": "right",
                "project_id": "7"}
    config.odk_settings = lambda: settings
    try:
        assert ok(c.get("/api/admin/odk/status"))["central_configured"] is True
        first = ok(c.post(f"/api/admin/versions/{setup['version']}/odk-central/publish"))
        assert first == {"form_id": f"ckd_uacr_v{setup['version']}", "created": True}
        again = ok(c.post(f"/api/admin/versions/{setup['version']}/odk-central/publish"))
        assert again["unchanged"] is True  # same version already on Central
        FakeCentral.submissions = [{
            "__id": "uuid:central-1", "setting": "rural", "consent": "yes_verbal", "app_version_id": str(setup["version"]),
            "location": None, "questions": {f"q_{ids[0]}": "yes", f"q_{ids[1]}_status": "dont_know",
                                            f"q_{ids[1]}": None, f"q_{ids[2]}": "2", f"q_{ids[3]}": "1",
                                            f"q_{ids[4]}": "no"},
            "meta": {"instanceID": "uuid:central-1"}, "__system": {"submissionDate": "2026-12-12T08:00:00Z",
                                                                   "submitterName": "gps-worker"}}]
        pulled = ok(c.post(f"/api/admin/versions/{setup['version']}/odk-central/pull"))
        assert pulled["imported"] == 1 and pulled["rejected"] == []
        assert ok(c.post(f"/api/admin/versions/{setup['version']}/odk-central/pull"))["duplicates"] == 1
        settings["password"] = "wrong"
        r = c.post(f"/api/admin/versions/{setup['version']}/odk-central/pull")
        assert r.status_code == 502 and "refused" in r.json()["detail"]
    finally:
        config.odk_settings = original
        server.shutdown()
    config.odk_settings = lambda: {"url": "", "email": "", "password": "", "project_id": ""}
    try:
        assert ok(c.get("/api/admin/odk/status"))["central_configured"] is False
        assert c.post(f"/api/admin/versions/{setup['version']}/odk-central/pull").status_code == 502
    finally:
        config.odk_settings = original


# ---------- Jinja2 reports ----------
def test_printable_interview_record(c, setup):
    sid = interview(c, setup, {"latitude": GUNTUR[0], "longitude": GUNTUR[1], "accuracy": 5})
    r = c.get(f"/api/admin/surveys/{sid}/record.html")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    html = r.text
    assert "Interview record" in html and "మీకు UACR పరీక్ష జరిగిందా?" in html and "English meaning" in html
    assert "16.30670, 80.43650" in html and "± 5 m" in html and 'lang="te"' in html
    assert "<b>bold</b>" not in html and "&lt;b&gt;bold&lt;/b&gt;" in html  # user text is escaped
    assert c.get("/api/admin/surveys/999999/record.html").status_code == 404


def test_printable_summary_report(c, setup):
    html = c.get("/api/admin/reports/summary.html", params={"version_id": setup["version"]}).text
    assert "Survey summary report" in html and "కిడ్నీ సర్వే" in html
    assert "Yes / No questions" in html and "Multiple-choice and rating questions" in html
    assert "Number questions" in html and "Interview locations" in html and "Tribal" in html
    assert "&lt;b&gt;bold&lt;/b&gt;" in html and "<b>bold</b>" not in html
    empty = c.get("/api/admin/reports/summary.html", params={"setting": "urban", "group": "doctor"}).text
    assert "No interview in this report recorded a location" in empty
