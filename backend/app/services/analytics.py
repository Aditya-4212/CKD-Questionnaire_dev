"""Summaries and exports. Every number is computed from submitted surveys in the database."""
import io
import zipfile

import pandas as pd
from sqlalchemy.orm import Session as DB

from .. import config
from ..models import Survey
from . import stats
from .answers import label

RESPONSE_COLUMNS = [
    "survey_id", "respondent_code", "respondent_group", "setting", "field_worker", "questionnaire",
    "version", "language", "submitted_at_utc", "question_code", "question", "question_english", "domain", "variable", "response_type",
    "favourable_answer", "response", "response_label", "options",
]
COUNT_COLUMNS = ["yes", "no", "dont_know", "not_applicable", "answered_yes_no", "yes_percent",
                 "no_percent", "favourable_percent", "favourable_ci_low", "favourable_ci_high"]


def responses_frame(db: DB, version_id: int | None = None, group: str | None = None) -> pd.DataFrame:
    query = db.query(Survey).filter(Survey.status == "submitted")
    if version_id:
        query = query.filter(Survey.version_id.in_(version_id) if isinstance(version_id, (list, tuple))
                             else Survey.version_id == version_id)
    rows = []
    for s in query.order_by(Survey.id):
        if group and s.respondent.category != group:
            continue
        questions = {q["id"]: q for q in s.version.questions}
        for a in s.answers:
            q = questions.get(a.question_id)
            if not q:
                continue
            kind = q["response_type"]
            favourable = ("no" if q.get("reverse_scored") else "yes") if kind == "yes_no" else ""
            options = " | ".join(q.get("options") or [])
            rows.append([s.id, s.respondent.code, s.respondent.category, s.respondent.setting,
                         s.collected_by,
                         s.version.title, s.version.number, s.version.language or "en",
                         s.submitted_at.isoformat(timespec="seconds"), q["code"], q["text"],
                         q.get("text_en") or (q["text"] if (s.version.language or "en") == "en" else ""), q["domain"],
                         q["variable"], kind, favourable, a.value, label(q, a.value), options])
    return pd.DataFrame(rows, columns=RESPONSE_COLUMNS)


def summarise(frame: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Counts for Yes/No questions. Percentages use Yes + No only as the denominator."""
    data = frame[frame.response_type == "yes_no"]
    rows = []
    for key, g in data.groupby(by, sort=True):
        yes, no = int((g.response == "yes").sum()), int((g.response == "no").sum())
        n = yes + no
        pct = lambda x: round(100 * x / n, 1) if n else None
        good = int((g.response == g.favourable_answer).sum())
        rows.append([*key, yes, no, int((g.response == "dont_know").sum()), int((g.response == "na").sum()),
                     n, pct(yes), pct(no), pct(good), *stats.wilson(good, n)])  # 95% Wilson interval
    return pd.DataFrame(rows, columns=by + COUNT_COLUMNS)


def numeric_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """Number questions and rating scales (scale points are 1..n, so the mean is the average rating)."""
    data = frame[frame.response_type.isin(["number", "scale"])].copy()
    data["value"] = pd.to_numeric(data.response, errors="coerce")
    data = data.dropna(subset=["value"])
    columns = ["variable", "question_code", "question", "respondent_group", "n", "mean", "median", "min", "max"]
    if data.empty:
        return pd.DataFrame(columns=columns)
    out = data.groupby(columns[:4]).value.agg(n="count", mean="mean", median="median", min="min", max="max")
    return out.round(2).reset_index()[columns]


CHOICE_COLUMNS = ["question_code", "question", "variable", "respondent_group", "response_type",
                  "answer", "count", "percent_of_answered", "dont_know", "not_applicable"]


def choice_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """Multiple-choice and rating-scale questions: how many chose each option.

    percent_of_answered excludes Don't know and Not applicable, like the Yes/No tables. Options nobody
    chose are listed with 0 so the distribution is complete.
    """
    data = frame[frame.response_type.isin(["single_choice", "scale"])]
    rows = []
    keys = ["question_code", "question", "variable", "respondent_group", "response_type"]
    for key, g in data.groupby(keys, sort=True):
        dk, na = int((g.response == "dont_know").sum()), int((g.response == "na").sum())
        chosen = g[~g.response.isin(["dont_know", "na"])]
        n = len(chosen)
        opts = [o for o in (g.options.iloc[0] or "").split(" | ") if o]
        for i, opt in enumerate(opts, 1):
            count = int((chosen.response == str(i)).sum())
            answer = f"{i} – {opt}" if key[4] == "scale" else opt
            rows.append([*key, answer, count, round(100 * count / n, 1) if n else None, dk, na])
    return pd.DataFrame(rows, columns=CHOICE_COLUMNS)


def all_summaries(frame: pd.DataFrame) -> dict[str, pd.DataFrame]:
    return {
        "question_summary": summarise(frame, ["question_code", "question", "variable", "respondent_group"]),
        "variable_summary": summarise(frame, ["domain", "variable"]),
        "variable_by_group": summarise(frame, ["variable", "respondent_group"]),
        "variable_by_setting": summarise(frame, ["variable", "setting"]),
        "variable_by_language": summarise(frame, ["variable", "language"]),
        "domain_summary": summarise(frame, ["domain"]),
        "numeric_summary": numeric_summary(frame),
        "choice_summary": choice_summary(frame),
    }


def _safe(frame: pd.DataFrame) -> pd.DataFrame:
    """Stop text typed by users being run as a spreadsheet formula."""
    fix = lambda v: "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t") else v
    return frame.apply(lambda col: col.map(fix))


def wide_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """One row per survey, one column per question: convenient for modelling tools."""
    keys = ["survey_id", "respondent_code", "respondent_group", "setting", "questionnaire", "version", "language"]
    if frame.empty:
        return pd.DataFrame(columns=keys)
    return frame.pivot(index=keys, columns="question_code", values="response").reset_index()


def observations_frame(db: DB, version_id: int | None, group: str | None) -> pd.DataFrame:
    query = db.query(Survey).filter(Survey.status == "submitted")
    if version_id:
        query = query.filter(Survey.version_id.in_(version_id) if isinstance(version_id, (list, tuple))
                             else Survey.version_id == version_id)
    rows = [[s.id, s.respondent.code, o.text] for s in query for o in s.observations
            if not group or s.respondent.category == group]
    return pd.DataFrame(rows, columns=["survey_id", "respondent_code", "observation"])


def codebook(frame: pd.DataFrame) -> pd.DataFrame:
    cols = ["question_code", "version", "language", "question", "question_english", "domain", "variable", "response_type", "favourable_answer",
            "options"]
    return frame[cols].drop_duplicates().sort_values(["question_code", "version"])


def _sheets(db: DB, version_id, group, filters: dict | None = None) -> dict[str, pd.DataFrame]:
    frame = stats.filter_frame(responses_frame(db, version_id, group), **(filters or {}))
    sheets = {"responses": frame, "wide": wide_frame(frame), **all_summaries(frame),
              "codebook": codebook(frame), "observations": observations_frame(db, version_id, group)}
    # Interview locations (GPS), when any were recorded. Kept apart from the answers on purpose: location can
    # identify a household, so it can be left out when sharing the answer sheets.
    from . import geo
    places = geo.locations_rows(geo.surveys(db, version_id, group, **(filters or {})))
    if places:
        sheets["locations"] = pd.DataFrame(places)
    if not frame.empty:  # group comparisons with their tests (see the read_me sheet)
        for factor in ("setting", "respondent_group"):
            rows = stats.compare_rows(stats.compare(frame, factor))
            if not rows.empty and rows.group.nunique() > 1:
                sheets[f"compare_by_{factor}"] = rows
    return sheets


def excel_bytes(db: DB, version_id=None, group=None, filters: dict | None = None) -> bytes:
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        groups = ", ".join(f"{k} = {v}" for k, v in config.RESPONDENT_GROUPS.items())
        pd.DataFrame({"note": [
            "Percentages describe the people surveyed. They are NOT population prevalence estimates.",
            "yes_percent / no_percent / favourable_percent exclude Don't know and Not applicable.",
            "favourable_percent respects reverse-scored questions; use it for variable values.",
            "Multiple-choice and rating answers are stored as the option number; response_label has the text.",
            "choice_summary: count per option. numeric_summary includes rating scales (mean = average rating).",
            "favourable_ci_low/high: 95% Wilson confidence interval of favourable_percent.",
            "locations: GPS position of each interview that recorded one (WGS84 degrees). A location can identify "
            "a household: remove this sheet before sharing the data outside the study team.",
            "compare_by_*: chi-square (Fisher's exact for small 2x2 tables) for Yes/No; Mann-Whitney U or Kruskal-Wallis "
            "for numbers and ratings; q_bh = Benjamini-Hochberg adjusted p-value. Don't know / N/A are excluded.",
            f"Respondent groups: {groups}",
        ]}).to_excel(writer, sheet_name="read_me", index=False)
        for name, sheet in _sheets(db, version_id, group, filters).items():
            _safe(sheet).to_excel(writer, sheet_name=name[:31], index=False)
    return buffer.getvalue()


def csv_zip_bytes(db: DB, version_id=None, group=None, filters: dict | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for name, sheet in _sheets(db, version_id, group, filters).items():
            z.writestr(f"{name}.csv", "﻿" + _safe(sheet).to_csv(index=False))
    return buffer.getvalue()


def frame_to_excel(rows: list[dict], sheet: str) -> bytes:
    """A single-sheet Excel file from a list of rows (formula-safe)."""
    buffer = io.BytesIO()
    frame = _safe(pd.DataFrame(rows))
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        frame.to_excel(writer, sheet_name=sheet[:31], index=False)
    return buffer.getvalue()
