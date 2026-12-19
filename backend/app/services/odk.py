"""ODK Collect: export a published questionnaire as an XLSForm, and import ODK submissions back.

XLSForm (https://xlsform.org) is the spreadsheet format ODK Collect, ODK Central, KoboToolbox and SurveyCTO read.
The form keeps everything the app's own Field portal has: the questions in the questionnaire's language, their
answer options (with Don't know / Not applicable where allowed), the consent statement read before any question
(no consent: no questions), the area type and the interview's GPS location (optional), so interviews can be done
offline on a phone and sent when there is signal.

Imported submissions become ordinary surveys (collection mode "odk"), checked with the same rules as answers typed
into the app. Each ODK submission has an instanceID; importing the same file again adds nothing.
"""
from __future__ import annotations

import csv
import io
import re
import secrets
from datetime import datetime, timezone

import openpyxl
from openpyxl.styles import Font
from sqlalchemy.orm import Session as DB

from .. import i18n
from ..models import Answer, Consent, Observation, Respondent, Survey, User, Version, now
from . import geo
from .answers import valid

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # same anonymous IDs as the Field portal

SETTINGS = [("rural", "Rural"), ("urban", "Urban"), ("tribal", "Tribal"), ("not_recorded", "Not recorded")]
CONSENT = [("yes_verbal", "Yes, consent given (verbal)"), ("yes_written", "Yes, consent given (written, signed form kept separately)"),
           ("no", "No, consent not given")]


def form_id(version: Version) -> str:
    return f"ckd_uacr_v{version.id}"


def field_name(question_id: int) -> str:
    return f"q_{question_id}"


def _lang_column(code: str) -> str:
    english = i18n.LANGUAGES.get(code, i18n.LANGUAGES["en"])[0]
    return f"{english} ({code})"


def _special(q: dict) -> list[str]:
    return [v for v, allowed in (("dont_know", q.get("allow_dont_know")), ("na", q.get("allow_na"))) if allowed]


def build_xlsform(version: Version) -> bytes:
    """The questionnaire version as an XLSForm workbook (survey, choices and settings sheets)."""
    lang = version.language or "en"
    words = i18n.ui(lang)
    col = f"label::{_lang_column(lang)}"
    survey: list[dict] = []
    choices: list[dict] = []
    lists_done: set[str] = set()

    def choice_list(name: str, items: list[tuple[str, str]]) -> str:
        if name not in lists_done:
            lists_done.add(name)
            choices.extend({"list_name": name, "name": value, col: text} for value, text in items)
        return name

    survey += [
        {"type": "start", "name": "start"}, {"type": "end", "name": "end"},
        {"type": "username", "name": "username"}, {"type": "deviceid", "name": "deviceid"},
        # Lets the import check that a submission belongs to this published version.
        {"type": "calculate", "name": "app_version_id", "calculation": f"'{version.id}'"},
        {"type": f"select_one {choice_list('setting', SETTINGS)}", "name": "setting", col: "Area type",
         "required": "yes", "default": "not_recorded"},
        {"type": "geopoint", "name": "location", col: "Location of the interview (optional: wait for good accuracy, "
         "then save; skip if it cannot be recorded)"},
        {"type": "note", "name": "consent_note", col: f"Read this to the respondent:\n\n{version.consent_text}"},
        {"type": f"select_one {choice_list('consent', CONSENT)}", "name": "consent",
         col: "Did the respondent agree to take part?", "required": "yes"},
        {"type": "note", "name": "declined_note", col: "Consent not given. Thank the person and ask no questions. "
         "Save and finalise this form so the refusal is recorded.", "relevant": "${consent} = 'no'"},
        {"type": "begin group", "name": "questions", col: version.title, "relevant": "${consent} != 'no'"},
    ]
    for i, q in enumerate(version.questions, 1):
        name, kind, special = field_name(q["id"]), q.get("response_type", "yes_no"), _special(q)
        extra = [(v, words[v]) for v in special]
        text = f"{i}. {q['text']}"
        if kind == "yes_no":
            lst = choice_list("yn" + "".join("_" + v for v in special), [("yes", words["yes"]), ("no", words["no"])] + extra)
            survey.append({"type": f"select_one {lst}", "name": name, col: text, "required": "yes"})
        elif kind in ("single_choice", "scale"):
            items = [(str(n), f"{n} – {o}" if kind == "scale" else o) for n, o in enumerate(q.get("options") or [], 1)]
            lst = choice_list(f"opt_{q['id']}", items + extra)
            survey.append({"type": f"select_one {lst}", "name": name, col: text, "required": "yes",
                           **({"appearance": "likert"} if kind == "scale" else {})})
        else:  # number
            constraint = ". >= 0 and . <= 1000000000"
            if special:
                lst = choice_list("num" + "".join("_" + v for v in special), [("answer", "Give a number")] + extra)
                survey.append({"type": f"select_one {lst}", "name": f"{name}_status", col: text, "required": "yes"})
                survey.append({"type": "decimal", "name": name, col: text, "required": "yes",
                               "relevant": f"${{{name}_status}} = 'answer'", "constraint": constraint,
                               f"constraint_message::{_lang_column(lang)}": "0 or more"})
            else:
                survey.append({"type": "decimal", "name": name, col: text, "required": "yes", "constraint": constraint,
                               f"constraint_message::{_lang_column(lang)}": "0 or more"})
    survey += [
        {"type": "end group", "name": "questions"},
        {"type": "text", "name": "observation", col: "Field observation (optional). Do not write names, phone "
         "numbers or addresses.", "relevant": "${consent} != 'no'", "constraint": "string-length(.) <= 2000",
         "appearance": "multiline"},
    ]
    settings = [{"form_title": f"{version.title} (v{version.number})", "form_id": form_id(version),
                 "version": f"{version.number}", "default_language": _lang_column(lang),
                 "instance_name": "concat('v" + str(version.number) + " ', ${setting}, ' ', ${consent})"}]

    book = openpyxl.Workbook()
    for title, rows, columns in (
        ("survey", survey, ["type", "name", col, "required", "relevant", "constraint",
                            f"constraint_message::{_lang_column(lang)}", "calculation", "default", "appearance"]),
        ("choices", choices, ["list_name", "name", col]),
        ("settings", settings, ["form_title", "form_id", "version", "default_language", "instance_name"]),
    ):
        sheet = book.active if title == "survey" else book.create_sheet(title)
        sheet.title = title
        sheet.append(columns)
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for row in rows:
            sheet.append([row.get(c, "") for c in columns])
            for cell in sheet[sheet.max_row]:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    cell.data_type = "s"  # text typed by a user is never run as a spreadsheet formula
        for letter, width in zip("ABCDEFGHIJ", (22, 22, 60, 10, 28, 28, 16, 16, 14, 12)):
            sheet.column_dimensions[letter].width = width
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


# ---------- reading submissions ----------
def _key(header: str) -> str:
    """'questions-q_12' -> 'q_12', 'meta-instanceID' -> 'instanceID', 'location-Latitude' -> 'location-latitude'."""
    header = header.strip().lstrip("\ufeff")
    if header.lower().startswith("location-"):
        return "location-" + header.split("-", 1)[1].lower()
    return re.split(r"[-/]", header)[-1]


def read_csv(data: bytes) -> list[dict]:
    """Rows of an ODK Central 'Submissions CSV' export (also ODK Briefcase): group prefixes removed."""
    text = data.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    return [{_key(k): (v or "").strip() for k, v in row.items() if k is not None} for row in reader]


def read_json(records: list[dict]) -> list[dict]:
    """ODK Central OData submissions (nested groups, GeoJSON location) flattened like the CSV."""
    out = []
    for rec in records:
        flat: dict[str, str] = {}

        def walk(obj: dict):
            for k, v in obj.items():
                if k == "location" and isinstance(v, dict) and "coordinates" in v:
                    lon, lat = v["coordinates"][:2]
                    flat["location-latitude"], flat["location-longitude"] = str(lat), str(lon)
                    acc = (v.get("properties") or {}).get("accuracy")
                    flat["location-accuracy"] = "" if acc is None else str(acc)
                elif k == "__system" and isinstance(v, dict):
                    flat["SubmissionDate"] = v.get("submissionDate") or ""
                    flat["SubmitterName"] = v.get("submitterName") or ""
                    flat["ReviewState"] = v.get("reviewState") or ""
                elif isinstance(v, dict):
                    walk(v)
                elif k == "__id":
                    flat.setdefault("instanceID", str(v))
                else:
                    flat[k] = "" if v is None else str(v)
        walk(rec)
        out.append(flat)
    return out


def _when(value: str) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _float(value: str | None) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except ValueError:
        return None


def _answer(q: dict, row: dict) -> str | None:
    name = field_name(q["id"])
    if q.get("response_type") == "number":
        status = row.get(f"{name}_status", "")
        if status in ("dont_know", "na"):
            return status
        value = row.get(name, "")
        if value == "":
            return None
        try:  # ODK writes decimals like "12.0": store the number as the app does
            number = float(value)
            return str(int(number)) if number.is_integer() else value
        except ValueError:
            return value
    value = row.get(name, "")
    return value or None


def import_rows(db: DB, version: Version, rows: list[dict], importer: User) -> dict:
    """Add ODK submissions for this published version. Returns what happened to each one."""
    report = {"imported": 0, "refusals": 0, "duplicates": 0, "rejected": []}
    workers = {u.username: u for u in db.query(User).filter(User.role == "field")}
    seen: set[str] = set()
    for n, row in enumerate(rows, 1):
        instance = row.get("instanceID") or row.get("KEY") or ""

        def reject(reason: str):
            report["rejected"].append({"row": n, "instance_id": instance, "reason": reason})

        if not instance:
            reject("No instanceID: export the submissions again from ODK Central with metadata included")
            continue
        if row.get("ReviewState", "").lower() == "rejected":
            reject("Marked as rejected in ODK Central")
            continue
        if instance in seen or db.query(Survey).filter_by(external_id=instance).first() \
                or db.query(Consent).filter_by(external_id=instance).first():
            report["duplicates"] += 1
            continue
        if row.get("app_version_id") and row["app_version_id"] != str(version.id):
            reject(f"Belongs to another questionnaire version (form {row['app_version_id']}), not v{version.number}")
            continue
        consent = row.get("consent", "")
        if consent not in ("yes_verbal", "yes_written", "no"):
            reject("Consent answer missing")
            continue
        setting = row.get("setting") or "not_recorded"
        if setting not in dict(SETTINGS):
            reject(f"Unknown area type '{setting}'")
            continue
        lat, lon = _float(row.get("location-latitude")), _float(row.get("location-longitude"))
        acc = _float(row.get("location-accuracy"))
        try:
            geo.check_location(lat, lon, acc)
        except ValueError as e:
            if lat == 0 and lon == 0:
                lat = lon = acc = None  # ODK writes 0 0 when the location was skipped
            else:
                reject(str(e))
                continue
        answers: dict[int, str] = {}
        if consent != "no":
            problems = []
            for i, q in enumerate(version.questions, 1):
                value = _answer(q, row)
                if value is None:
                    problems.append(f"question {i} not answered")
                elif not valid(q, value):
                    problems.append(f"question {i}: '{value}' is not an allowed answer")
                else:
                    answers[q["id"]] = value
            if problems:
                reject("; ".join(problems[:5]))
                continue
        who = workers.get((row.get("username") or row.get("SubmitterName") or "").strip().lower(), importer)
        started = _when(row.get("start", "")) or now()
        submitted = _when(row.get("SubmissionDate", "")) or _when(row.get("end", "")) or now()
        while True:
            code = "R-" + "".join(secrets.choice(ALPHABET) for _ in range(6))
            if not db.query(Respondent).filter_by(code=code).first():
                break
        r = Respondent(code=code, category=version.respondent_group, setting=setting, created_by=who.id,
                       created_at=started)
        db.add(r)
        db.flush()
        method = "written" if consent == "yes_written" else "verbal"
        db.add(Consent(respondent_id=r.id, version_id=version.id, given=consent != "no", method=method,
                       recorded_by=who.id, recorded_at=started, external_id=instance if consent == "no" else None))
        seen.add(instance)
        if consent == "no":
            report["refusals"] += 1
            continue
        s = Survey(respondent_id=r.id, version_id=version.id, field_worker_id=who.id, collection_mode="odk",
                   status="submitted", started_at=started, submitted_at=submitted, external_id=instance,
                   latitude=lat, longitude=lon, location_accuracy=acc if lat is not None else None)
        s.answers.extend(Answer(question_id=k, value=v) for k, v in answers.items())
        note = (row.get("observation") or "").strip()[:2000]
        if note:
            s.observations.append(Observation(text=note))
        db.add(s)
        db.flush()
        s.updated_at = submitted
        report["imported"] += 1
    db.commit()
    return report
