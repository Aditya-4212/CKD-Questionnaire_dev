"""Questionnaires and filled forms as Excel (.xlsx) workbooks.

- form_xlsx_bytes(version): the blank form. One row per question with its answer options and an "Answer" column
  that has a drop-down of the allowed answers, so it can be filled in Excel or printed.
- form_xlsx_bytes(version, surveys): the same, plus "Filled forms" (one row per interview, one column per question,
  answers as words) and "Answer codes" (the stored values, for statistics software).
- survey_xlsx_bytes(detail): one filled form, question by question.

Text typed by users or written by Gemini is always stored as text, never as a spreadsheet formula.
"""
from __future__ import annotations

import io

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from .. import config, i18n
from .answers import label

HEAD = Font(bold=True, color="FFFFFF")
HEAD_FILL = PatternFill("solid", fgColor="1E3A8A")
TITLE = Font(bold=True, size=14, color="1E3A8A")
MUTED = Font(size=9, color="55606B")
WRAP = Alignment(wrap_text=True, vertical="top")
TYPES = {"yes_no": "Yes / No", "number": "Number", "single_choice": "Choose one", "scale": "Rating scale"}


def put(ws, row: int, col: int, value, font=None, wrap=False):
    cell = ws.cell(row=row, column=col, value=value)
    if isinstance(value, str) and value.startswith("="):
        cell.data_type = "s"  # text, never a formula
    if font:
        cell.font = font
    if wrap:
        cell.alignment = WRAP
    return cell


def header(ws, row: int, names: list[str]) -> None:
    for i, name in enumerate(names, 1):
        c = put(ws, row, i, name, HEAD)
        c.fill = HEAD_FILL
        c.alignment = Alignment(wrap_text=True, vertical="center")
    ws.freeze_panes = ws.cell(row=row + 1, column=1)


def widths(ws, values: list[int]) -> None:
    for i, w in enumerate(values, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def choices(q: dict, words: dict) -> list[str]:
    """The answers a respondent can give, as shown to them."""
    kind = q.get("response_type", "yes_no")
    out = []
    if kind == "yes_no":
        out = [words["yes"], words["no"]]
    elif kind in ("single_choice", "scale"):
        out = [f"{n} – {o}" if kind == "scale" else o for n, o in enumerate(q.get("options") or [], 1)]
    if q.get("allow_dont_know"):
        out.append(words["dont_know"])
    if q.get("allow_na"):
        out.append(words["na"])
    return out


def _stage(version) -> str:
    if getattr(version, "draft", False):
        return "Draft (not published yet)"
    return f"Version {version.number} · published {version.published_at:%d %b %Y} · approved by {version.approved_by}"


def form_xlsx_bytes(version, surveys: list | None = None) -> bytes:
    language = version.language or "en"
    words = i18n.ui(language)
    english = language == "en"
    group = config.RESPONDENT_GROUPS.get(version.respondent_group, version.respondent_group)
    book = openpyxl.Workbook()

    # ---- the form
    ws = book.active
    ws.title = "Form"
    put(ws, 1, 1, version.title, TITLE)
    put(ws, 2, 1, f"{_stage(version)} · For: {group} · Language: {i18n.label(language)} · "
                  f"{len(version.questions)} questions", MUTED)
    blank = "  ______________________"
    areas = " / ".join(words["area_not_recorded"] if s == "not_recorded" else words[s] for s in config.SETTINGS)
    for r, text in ((4, words["respondent_id"] + ":" + blank), (5, f"{words['area_type']}: {areas}"),
                    (6, words["date"] + ":" + blank), (7, words["interviewer"] + ":" + blank)):
        put(ws, r, 3, text, Font(bold=True))
    put(ws, 8, 3, version.consent_text, wrap=True)
    ws.merge_cells(start_row=8, start_column=3, end_row=8, end_column=6)
    ws.row_dimensions[8].height = 90
    columns = ["No.", "Code", "Question"] + ([] if english else ["English meaning"]) + \
              ["Answer type", "Answer options", "Answer"]
    top = 10
    header(ws, top, columns)
    answer_col = len(columns)
    lists = book.create_sheet("Lists")  # drop-down choices for the Answer column (hidden)
    lists.sheet_state = "hidden"
    for i, q in enumerate(version.questions, 1):
        r = top + i
        row = [i, q.get("code") or "", q["text"]] + ([] if english else [q.get("text_en") or ""]) + \
              [TYPES.get(q.get("response_type"), q.get("response_type")), " | ".join(choices(q, words)), ""]
        for c, value in enumerate(row, 1):
            put(ws, r, c, value, wrap=c in (3, 4, answer_col - 1))
        opts = choices(q, words)
        if q.get("response_type") != "number" and opts:
            for k, text in enumerate(opts, 1):
                put(lists, k, i, text)
            letter = get_column_letter(i)
            dv = DataValidation(type="list", formula1=f"=Lists!${letter}$1:${letter}${len(opts)}", allow_blank=True,
                                showErrorMessage=True, errorTitle="Not an allowed answer",
                                error="Choose one of the answers in the list.")
            ws.add_data_validation(dv)
            dv.add(ws.cell(row=r, column=answer_col))
        elif q.get("response_type") == "number":
            dv = DataValidation(type="decimal", operator="between", formula1="0", formula2="1000000000",
                                allow_blank=True, showErrorMessage=True, error="Enter a number of 0 or more.")
            ws.add_data_validation(dv)
            dv.add(ws.cell(row=r, column=answer_col))
        ws.cell(row=r, column=answer_col).fill = PatternFill("solid", fgColor="FFF7E0")
    widths(ws, [6, 9, 55] + ([] if english else [45]) + [14, 38, 24])

    # ---- filled forms
    if surveys is not None:
        qs = version.questions
        sheet = book.create_sheet("Filled forms")
        codes = book.create_sheet("Answer codes")
        fixed = ["Respondent ID", "Status", "Collected by", "Area type", "Consent", "Started (UTC)", "Submitted (UTC)",
                 "Latitude", "Longitude", "Observation"]
        heads = fixed + [f"{i}. {q['text']}" for i, q in enumerate(qs, 1)]
        header(sheet, 1, heads)
        header(codes, 1, ["Respondent ID", "Status"] + [q.get("code") or f"Q{q['id']}" for q in qs])
        for r, (s, consent) in enumerate(surveys, 2):
            given = {a.question_id: a.value for a in s.answers}
            base = [s.respondent.code, s.status, s.collected_by, s.respondent.setting,
                    consent.method if consent else "",
                    s.started_at.isoformat(sep=" ", timespec="minutes") if s.started_at else "",
                    s.submitted_at.isoformat(sep=" ", timespec="minutes") if s.submitted_at else "",
                    s.latitude, s.longitude, " ".join(o.text for o in s.observations)]
            for c, value in enumerate(base + [label(q, given[q["id"]]) if q["id"] in given else "" for q in qs], 1):
                put(sheet, r, c, value)
            for c, value in enumerate([s.respondent.code, s.status] + [given.get(q["id"], "") for q in qs], 1):
                put(codes, r, c, value)
        widths(sheet, [12, 11, 16, 12, 10, 17, 17, 11, 11, 30] + [28] * len(qs))
        sheet.row_dimensions[1].height = 60
        if not surveys:
            put(sheet, 2, 1, "No forms filled yet.", MUTED)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def survey_xlsx_bytes(detail: dict) -> bytes:
    """One filled form (the same information as the Responses page and the printable record)."""
    book = openpyxl.Workbook()
    ws = book.active
    ws.title = "Filled form"
    put(ws, 1, 1, f"Interview {detail['respondent_code']}", TITLE)
    put(ws, 2, 1, f"{detail['questionnaire']} · {detail['language_label']}", MUTED)
    loc = detail.get("location")
    facts = [("Status", detail["status"]), ("Collected by", detail["field_worker"]),
             ("Respondent group", config.RESPONDENT_GROUPS.get(detail["group"], detail["group"])),
             ("Area type", detail["setting"]), ("Consent", detail.get("consent_method") or "Not recorded"),
             ("Submitted (UTC)", (detail.get("submitted_at") or "")[:16].replace("T", " ")),
             ("Location", f"{loc['latitude']:.5f}, {loc['longitude']:.5f}" if loc else "Not recorded"),
             ("Observation", " ".join(detail.get("observations") or []))]
    for i, (k, v) in enumerate(facts, 4):
        put(ws, i, 1, k, Font(bold=True))
        put(ws, i, 2, v, wrap=True)
    top = 4 + len(facts) + 1
    english = all(not a.get("text_en") for a in detail["answers"])
    header(ws, top, ["No.", "Question"] + ([] if english else ["English meaning"]) + ["Answer", "Stored value"])
    for i, a in enumerate(detail["answers"], 1):
        row = [a["n"], a["text"]] + ([] if english else [a.get("text_en") or ""]) + \
              [a["label"] if a["label"] is not None else "No answer", a["value"] or ""]
        for c, value in enumerate(row, 1):
            put(ws, top + i, c, value, wrap=c in (2, 3))
    widths(ws, [16, 55] + ([] if english else [45]) + [28, 14])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
