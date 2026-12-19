"""The simple study flow: Topic → Documents (optional) → Generate → Review → Publish & collect.

One clinical review (a named reviewer confirms) is the only approval: no separate variable, page or question
approvals. The older detailed pages (Advanced) still work on the same data.
"""
import hashlib
import secrets
from datetime import timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DB

from .. import auth, config, i18n
from ..database import get_db
from ..models import (Assignment, Document, Page, PublicFormLink, Question, Questionnaire, Study, StudyDocument, Survey,
                      User, Version, now)
from ..services import analytics, answers, gemini, pdf, study_ai, textdocs, trace as tracing
from .admin import (Language, ResponseType, evidence_out, get_or_404, ingest_file, link_state, question_out,
                    save_upload, token_digest)

router = APIRouter(prefix="/api/admin/studies", tags=["studies"], dependencies=[Depends(auth.require_admin)])
Who = Literal["patient", "health_worker", "community_member", "ckd_patient", "doctor"]
WHO_LABEL = {"patient": "Patients", "health_worker": "Health workers", "community_member": "General public",
             "ckd_patient": "Patients", "doctor": "Doctors"}


def gemini_call(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except gemini.GeminiError as e:
        raise HTTPException(502, str(e))


# ---------- output ----------
def versions_of(db: DB, qn: Questionnaire | None) -> list[Version]:
    """Published versions, read fresh (a questionnaire's cached list can miss one just added)."""
    if not qn:
        return []
    return db.query(Version).filter(Version.questionnaire_id == qn.id).order_by(Version.number).all()


def questions_of(db: DB, qn: Questionnaire | None) -> list[Question]:
    if not qn:
        return []
    by_id = {q.id: q for q in db.query(Question).filter(Question.id.in_(qn.question_ids or []))}
    return [by_id[i] for i in qn.question_ids or [] if i in by_id]


def question_view(q: Question) -> dict:
    return {"id": q.id, "code": q.code, "text": q.text, "text_en": q.text_en or "", "response_type": q.response_type,
            "options": q.options or [], "allow_dont_know": q.allow_dont_know, "language": q.language or "en",
            "theme": q.variable.domain.name, "measures": q.variable.name, "why": q.purpose or "",
            "origin": q.origin, "source": evidence_out(q.evidence)}


def snapshot(questions: list[Question]) -> list[dict]:
    return [{k: v for k, v in question_out(q).items()
             if k not in ("status", "origin", "evidence_id", "variable_id", "variable_status")} for q in questions]


def changed_since_publish(db: DB, qn: Questionnaire, questions: list[Question]) -> bool:
    versions = versions_of(db, qn)
    if not versions:
        return True
    last = versions[-1]
    keep = lambda rows: [{k: r.get(k) for k in ("id", "text", "response_type", "options", "allow_dont_know")}  # noqa: E731
                         for r in rows]
    return (keep(snapshot(questions)) != keep(last.questions) or qn.title != last.title
            or qn.consent_text != last.consent_text)


def study_view(db: DB, s: Study, full: bool = True) -> dict:
    qn = db.get(Questionnaire, s.questionnaire_id) if s.questionnaire_id else None
    questions = questions_of(db, qn)
    versions = versions_of(db, qn)
    surveys = db.query(Survey).filter(Survey.version_id.in_([v.id for v in versions]), Survey.status == "submitted") \
        if versions else None
    responses = surveys.count() if surveys is not None else 0
    links = db.query(StudyDocument).filter(StudyDocument.study_id == s.id).order_by(StudyDocument.id).all()
    out = {"id": s.id, "title": s.title, "topic": s.topic, "focus": s.focus, "context": s.context,
           "respondent_group": s.respondent_group, "who": WHO_LABEL.get(s.respondent_group, "Participants"),
           "language": s.language, "language_label": i18n.label(s.language),
           "understood": bool((s.understanding or {}).get("summary")),
           "understanding_current": s.understood_for == study_ai.topic_text(s),
           "documents": len(links), "questions": len(questions), "published": len(versions), "responses": responses,
           "created_at": s.created_at.isoformat() + "Z"}
    if not full:
        return out
    last = versions[-1] if versions else None
    out.update({
        "understanding": s.understanding or {},
        "document_list": [document_view(db, s, sd) for sd in links],
        "questionnaire": None if not qn else {
            "id": qn.id, "title": qn.title, "consent_text": qn.consent_text, "language": qn.language or "en",
            "language_label": i18n.label(qn.language or "en"), "questions": [question_view(q) for q in questions],
            "changed_since_publish": changed_since_publish(db, qn, questions) if questions else False},
        "latest_version": None if not last else {
            "id": last.id, "number": last.number, "approved_by": last.approved_by,
            "published_at": last.published_at.isoformat() + "Z", "questions": len(last.questions)},
    })
    return out


def document_view(db: DB, s: Study, sd: StudyDocument, detail: bool = False) -> dict:
    d = sd.document
    reading = study_ai.read_document(s, d)
    out = {"id": d.id, "title": d.title, "filename": d.filename, "kind": textdocs.kind(d.filename) or "PDF",
           "pages": reading["page_count"], "readable_pages": reading["readable_pages"],
           "unreadable": reading["unreadable"], "relevant_pages": len(reading["relevant"]),
           "problems": reading["problems"], "status": sd.insight_status, "message": sd.insight_message,
           "insight": sd.insight or {}, "insight_current": sd.insight_for == study_ai.topic_text(s),
           "run_id": sd.run_id}
    if detail:
        out.update({"page_list": reading["pages"], "relevant": reading["relevant"], "words": reading["words"]})
    return out


# ---------- studies ----------
class StudyIn(BaseModel):
    topic: str = Field(min_length=2, max_length=500)
    focus: str = Field(default="", max_length=500)
    context: str = Field(default="", max_length=3000)
    respondent_group: Who = "patient"
    title: str = Field(default="", max_length=200)


@router.get("")
def studies(db: DB = Depends(get_db)):
    return [study_view(db, s, full=False) for s in db.query(Study).order_by(Study.id.desc())]


@router.post("")
def create_study(body: StudyIn, db: DB = Depends(get_db)):
    s = Study(topic=body.topic.strip(), focus=body.focus.strip(), context=body.context.strip(),
              respondent_group=body.respondent_group,
              title=body.title.strip() or (f"{body.topic.strip()} – {body.focus.strip()}" if body.focus.strip()
                                           else body.topic.strip())[:200])
    db.add(s)
    db.commit()
    return study_view(db, s)


@router.get("/{study_id}")
def study(study_id: int, db: DB = Depends(get_db)):
    return study_view(db, get_or_404(db, Study, study_id))


@router.put("/{study_id}")
def edit_study(study_id: int, body: StudyIn, db: DB = Depends(get_db)):
    s = get_or_404(db, Study, study_id)
    s.topic, s.focus, s.context, s.respondent_group = (body.topic.strip(), body.focus.strip(), body.context.strip(),
                                                        body.respondent_group)
    if body.title.strip():
        s.title = body.title.strip()
    db.commit()
    return study_view(db, s)


@router.delete("/{study_id}")
def delete_study(study_id: int, db: DB = Depends(get_db)):
    """Removes the study and its links to documents. Published questionnaires and their answers are kept."""
    s = get_or_404(db, Study, study_id)
    db.delete(s)
    db.commit()
    return {"ok": True}


class UnderstandIn(BaseModel):
    fresh: bool = False  # ask again instead of reusing the saved answer


@router.post("/{study_id}/understand")
def understand(study_id: int, body: UnderstandIn | None = None, db: DB = Depends(get_db)):
    s = get_or_404(db, Study, study_id)
    gemini_call(study_ai.understand_topic, db, s, fresh=bool(body and body.fresh))
    # Documents read for the old wording are read again for the new one.
    for sd in db.query(StudyDocument).filter(StudyDocument.study_id == s.id):
        if sd.insight_status == "done" and sd.insight_for != study_ai.topic_text(s):
            sd.insight_status, sd.insight_message = "waiting", "Reading again for the updated topic…"
            db.commit()
            study_ai.understand_document_later(sd.id)
    return study_view(db, s)


# ---------- documents ----------
def ingest_text_document(db: DB, data: bytes, filename: str) -> tuple[Document | None, str]:
    digest = hashlib.sha256(data).hexdigest()
    existing = db.query(Document).filter(Document.sha256 == digest).first()
    if existing:
        return existing, "already uploaded"
    t = tracing.Trace("upload", document_title=Path(filename).stem.replace("_", " ")[:300])
    t.step("Receive the file", f"{Path(filename).name}, {len(data) / 1024:.0f} KB ({textdocs.kind(filename)} document).")
    try:
        parts = textdocs.extract(data, filename)
    except Exception as e:
        t.fail(f"Could not read the file: {e}")
        return None, f"could not read the file: {e}"
    if not parts:
        t.fail("No text found in the file.")
        return None, "no text found in the file"
    (config.UPLOAD_DIR / f"{digest}{Path(filename).suffix.lower()}").write_bytes(data)
    doc = Document(title=Path(filename).stem.replace("_", " ")[:300], filename=Path(filename).name[:300], sha256=digest,
                   page_count=len(parts), status="extracted",
                   message=f"Text cut into {len(parts)} parts of about {textdocs.PART_CHARS:,} characters (no real pages).")
    doc.pages = [Page(number=i, text=text, printed_label="", relevance=pdf.relevance(text))
                 for i, text in enumerate(parts, 1)]
    db.add(doc)
    db.commit()
    t.document_id, t.document_title = doc.id, doc.title
    t.step("Extract the text", doc.message, stats=[["Parts", len(parts)], ["Characters", f"{sum(map(len, parts)):,}"]])
    t.done(f"Uploaded: {len(parts)} parts.")
    return doc, "added"


@router.post("/{study_id}/documents")
def add_documents(study_id: int, files: list[UploadFile] = File(...), db: DB = Depends(get_db)):
    s = get_or_404(db, Study, study_id)
    results = []
    for f in files:
        name = f.filename or "document"
        kind = textdocs.kind(name)
        if not kind:
            results.append({"filename": name, "outcome": "failed", "note": "Use a PDF, Word (.docx) or text file."})
            continue
        if kind == "PDF":
            path, digest = save_upload(f.file, config.MAX_UPLOAD_MB * 1024 * 1024)
            if path is None:
                results.append({"filename": name, "outcome": "failed", "note": f"larger than {config.MAX_UPLOAD_MB} MB"})
                continue
            outcome, note = ingest_file(db, path, name, digest)
            doc = db.query(Document).filter(Document.sha256 == digest).first()
        else:
            data = f.file.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1)
            if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
                results.append({"filename": name, "outcome": "failed", "note": f"larger than {config.MAX_UPLOAD_MB} MB"})
                continue
            doc, note = ingest_text_document(db, data, name)
            outcome = "added" if doc else "failed"
        if doc is None:
            results.append({"filename": name, "outcome": "failed", "note": note})
            continue
        sd = db.query(StudyDocument).filter_by(study_id=s.id, document_id=doc.id).first()
        if sd is None:
            sd = StudyDocument(study_id=s.id, document_id=doc.id)
            db.add(sd)
            db.commit()
        if doc.status == "needs_ocr":
            sd.insight_status, sd.insight_message = "error", "No readable text (probably a scan). Run OCR and upload again."
            db.commit()
        elif sd.insight_status != "done":
            sd.insight_status, sd.insight_message = "waiting", "Waiting to be read…"
            db.commit()
            study_ai.understand_document_later(sd.id)
        results.append({"filename": name, "outcome": "added" if outcome != "failed" else outcome,
                        "note": "" if outcome == "added" else note, "document_id": doc.id})
    return {"results": results, "study": study_view(db, s)}


@router.get("/{study_id}/documents/{doc_id}")
def document_detail(study_id: int, doc_id: int, db: DB = Depends(get_db)):
    s = get_or_404(db, Study, study_id)
    sd = db.query(StudyDocument).filter_by(study_id=s.id, document_id=doc_id).first()
    if not sd:
        raise HTTPException(404, "This document is not in the study")
    return document_view(db, s, sd, detail=True)


@router.get("/{study_id}/documents/{doc_id}/pages/{number}")
def page_text(study_id: int, doc_id: int, number: int, db: DB = Depends(get_db)):
    page = db.query(Page).filter_by(document_id=doc_id, number=number).first()
    if not page:
        raise HTTPException(404, "Page not found")
    return {"number": page.number, "label": page.printed_label or "", "text": page.text}


@router.post("/{study_id}/documents/{doc_id}/read-again")
def read_again(study_id: int, doc_id: int, db: DB = Depends(get_db)):
    sd = db.query(StudyDocument).filter_by(study_id=study_id, document_id=doc_id).first()
    if not sd:
        raise HTTPException(404, "This document is not in the study")
    sd.insight_status, sd.insight_message = "waiting", "Waiting to be read…"
    db.commit()
    study_ai.understand_document_later(sd.id)
    return {"ok": True}


@router.delete("/{study_id}/documents/{doc_id}")
def remove_document(study_id: int, doc_id: int, db: DB = Depends(get_db)):
    """Takes the document out of this study (the file stays available to other studies)."""
    db.query(StudyDocument).filter_by(study_id=study_id, document_id=doc_id).delete()
    db.commit()
    return {"ok": True}


# ---------- generate ----------
class GenerateIn(BaseModel):
    count: int = Field(default=15, ge=3, le=40)
    language: Language = "en"
    answer_format: Literal["yes_no", "mixed"] = "yes_no"
    fresh: bool = False  # new questions, not the saved answer


@router.post("/{study_id}/generate")
def generate(study_id: int, body: GenerateIn, db: DB = Depends(get_db)):
    s = get_or_404(db, Study, study_id)
    result = gemini_call(study_ai.generate, db, s, body.count, body.language, body.answer_format, body.fresh)
    return {**result, "study": study_view(db, s)}


# ---------- review: edit, add, delete, reorder, rewrite ----------
def study_questionnaire(db: DB, s: Study) -> Questionnaire:
    qn = db.get(Questionnaire, s.questionnaire_id) if s.questionnaire_id else None
    if qn is None:
        qn = Questionnaire(title=s.title, respondent_group=s.respondent_group, consent_text=study_ai.default_consent(s),
                           language=s.language, study_id=s.id, question_ids=[])
        db.add(qn)
        db.flush()
        s.questionnaire_id = qn.id
    return qn


def published_ids(db: DB, qn: Questionnaire) -> set[int]:
    return {q["id"] for v in versions_of(db, qn) for q in v.questions}


class QuestionEdit(BaseModel):
    text: str = Field(min_length=5, max_length=4000)
    response_type: ResponseType = "yes_no"
    options: list[str] = []
    text_en: str = Field(default="", max_length=4000)
    allow_dont_know: bool = True


def clean(body: QuestionEdit, language: str) -> QuestionEdit:
    try:
        body.options = answers.clean_options(body.response_type, body.options)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if language != "en" and not i18n.in_language(body.text, language):
        raise HTTPException(400, f"This questionnaire is in {i18n.LANGUAGES[language][0]}: write the question in "
                                 f"the {i18n.LANGUAGES[language][2]} script.")
    return body


@router.put("/{study_id}/questions/{question_id}")
def edit_question(study_id: int, question_id: int, body: QuestionEdit, db: DB = Depends(get_db)):
    s = get_or_404(db, Study, study_id)
    qn = study_questionnaire(db, s)
    q = get_or_404(db, Question, question_id)
    if q.id not in (qn.question_ids or []):
        raise HTTPException(404, "This question is not in the study's questionnaire")
    body = clean(body, qn.language or "en")
    if q.id in published_ids(db, qn) and (body.response_type != q.response_type or body.options != (q.options or [])):
        # Answers already collected must keep their meaning: a changed answer type becomes a new question.
        new = Question(text=body.text, response_type=body.response_type, options=body.options,
                       allow_dont_know=body.allow_dont_know, respondent_group=q.respondent_group, language=q.language,
                       text_en=body.text_en, purpose=q.purpose, variable_id=q.variable_id, evidence_id=q.evidence_id,
                       status="draft", origin="manual")
        db.add(new)
        db.flush()
        qn.question_ids = [new.id if i == q.id else i for i in qn.question_ids]
    else:
        q.text, q.response_type, q.options = body.text.strip(), body.response_type, body.options
        q.allow_dont_know, q.text_en = body.allow_dont_know, body.text_en.strip()
    db.commit()
    return study_view(db, s)


class QuestionNew(QuestionEdit):
    after: int | None = None  # put it after this question (end when missing)


@router.post("/{study_id}/questions")
def add_question(study_id: int, body: QuestionNew, db: DB = Depends(get_db)):
    s = get_or_404(db, Study, study_id)
    qn = study_questionnaire(db, s)
    body = clean(body, qn.language or "en")
    theme = study_ai.domain_named(db, "Added by the researcher")
    name = study_ai._clean_name(" ".join(body.text.split()[:6]), "Custom") + f"_{secrets.token_hex(2)}"
    variable = study_ai.variable_named(db, name, body.text[:200], body.text, theme)
    q = Question(text=body.text.strip(), response_type=body.response_type, options=body.options,
                 allow_dont_know=body.allow_dont_know, respondent_group=s.respondent_group, language=qn.language or "en",
                 text_en=body.text_en.strip(), variable_id=variable.id, status="draft", origin="manual")
    db.add(q)
    db.flush()
    ids = list(qn.question_ids or [])
    ids.insert(ids.index(body.after) + 1 if body.after in ids else len(ids), q.id)
    qn.question_ids = ids
    db.commit()
    return study_view(db, s)


@router.delete("/{study_id}/questions/{question_id}")
def remove_question(study_id: int, question_id: int, db: DB = Depends(get_db)):
    s = get_or_404(db, Study, study_id)
    qn = study_questionnaire(db, s)
    qn.question_ids = [i for i in qn.question_ids or [] if i != question_id]
    db.commit()
    return study_view(db, s)


class OrderIn(BaseModel):
    question_ids: list[int]


@router.put("/{study_id}/order")
def reorder(study_id: int, body: OrderIn, db: DB = Depends(get_db)):
    s = get_or_404(db, Study, study_id)
    qn = study_questionnaire(db, s)
    if sorted(body.question_ids) != sorted(qn.question_ids or []):
        raise HTTPException(400, "The new order must contain the same questions")
    qn.question_ids = body.question_ids
    db.commit()
    return study_view(db, s)


class RewriteIn(BaseModel):
    note: str = Field(default="", max_length=500)  # e.g. "simpler", "about cost"


@router.post("/{study_id}/questions/{question_id}/rewrite")
def rewrite(study_id: int, question_id: int, body: RewriteIn, db: DB = Depends(get_db)):
    """Suggests a clearer wording; nothing changes until the researcher saves it."""
    s = get_or_404(db, Study, study_id)
    q = get_or_404(db, Question, question_id)
    text, meaning = gemini_call(study_ai.rewrite, db, s, q, body.note)
    return {"text": text, "text_en": meaning}


class DetailsIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    consent_text: str = Field(min_length=20, max_length=4000)


@router.put("/{study_id}/details")
def edit_details(study_id: int, body: DetailsIn, db: DB = Depends(get_db)):
    s = get_or_404(db, Study, study_id)
    qn = study_questionnaire(db, s)
    qn.title, qn.consent_text = body.title.strip(), body.consent_text.strip()
    db.commit()
    return study_view(db, s)


# ---------- publish (one clinical review) and collect ----------
class PublishIn(BaseModel):
    reviewer: str = Field(min_length=2, max_length=120)
    confirmed: bool
    note: str = Field(default="", max_length=2000)


@router.post("/{study_id}/publish")
def publish(study_id: int, body: PublishIn, user: User = Depends(auth.require_admin), db: DB = Depends(get_db)):
    s = get_or_404(db, Study, study_id)
    qn = study_questionnaire(db, s)
    questions = questions_of(db, qn)
    if not questions:
        raise HTTPException(400, "Add at least one question first")
    if not body.confirmed:
        raise HTTPException(400, "The reviewer must confirm the questions were checked before publishing")
    for q in questions:  # the clinical review approves the questions and what they measure
        q.status = "approved"
        q.variable.status = "approved"
    earlier = versions_of(db, qn)
    version = Version(questionnaire_id=qn.id, number=len(earlier) + 1, title=qn.title,
                      respondent_group=qn.respondent_group, language=qn.language or "en", consent_text=qn.consent_text,
                      questions=snapshot(questions), approved_by=body.reviewer.strip(),
                      approval_note=("Clinical review: " + body.note.strip()).strip(), reviewed=True)
    db.add(version)
    db.flush()
    # Workers who had the previous version get the new one; the participant link moves to the new version.
    for old in earlier:
        for a in db.query(Assignment).filter_by(version_id=old.id, active=True):
            a.active = False
            if not db.query(Assignment).filter_by(user_id=a.user_id, version_id=version.id).first():
                db.add(Assignment(user_id=a.user_id, version_id=version.id))
        for link in db.query(PublicFormLink).filter_by(version_id=old.id, active=True):
            link.active = False
    db.commit()
    token = new_link(db, version, user)
    return {"version": version.number, "link": f"/survey/{token}", "study": study_view(db, s)}


def new_link(db: DB, version: Version, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(PublicFormLink(token_hash=token_digest(token), version_id=version.id, created_by=user.id,
                          expires_at=now() + timedelta(days=90)))
    db.commit()
    return token


@router.post("/{study_id}/link")
def make_link(study_id: int, user: User = Depends(auth.require_admin), db: DB = Depends(get_db)):
    """A participant link for the latest published version (old links for it stop working)."""
    s = get_or_404(db, Study, study_id)
    qn = study_questionnaire(db, s)
    versions = versions_of(db, qn)
    if not versions:
        raise HTTPException(400, "Publish the questionnaire first")
    version = versions[-1]
    for old in db.query(PublicFormLink).filter_by(version_id=version.id, active=True):
        old.active = False
    db.commit()
    return {"link": f"/survey/{new_link(db, version, user)}"}


@router.get("/{study_id}/collect")
def collect(study_id: int, db: DB = Depends(get_db)):
    """Everything for the Publish & collect step: link status, field workers, responses."""
    s = get_or_404(db, Study, study_id)
    qn = db.get(Questionnaire, s.questionnaire_id) if s.questionnaire_id else None
    versions = versions_of(db, qn)
    version_ids = [v.id for v in versions]
    latest = versions[-1] if versions else None
    link = None
    if latest:
        row = db.query(PublicFormLink).filter_by(version_id=latest.id, active=True).order_by(PublicFormLink.id.desc()).first()
        if row:
            count, state = link_state(db, row)
            link = {"id": row.id, "state": state, "responses": count,
                    "expires_at": row.expires_at.isoformat() + "Z" if row.expires_at else None}
    workers = []
    for u in db.query(User).filter(User.role == "field").order_by(User.username):
        a = db.query(Assignment).filter_by(user_id=u.id, version_id=latest.id, active=True).first() if latest else None
        done = db.query(Survey).filter(Survey.field_worker_id == u.id, Survey.version_id.in_(version_ids),
                                       Survey.status == "submitted", Survey.collection_mode != "public_link").count() \
            if version_ids else 0
        workers.append({"id": u.id, "username": u.username, "full_name": u.full_name, "active": u.active,
                        "has_access": bool(a), "assignment_id": a.id if a else None, "submitted": done})
    rows = []
    if version_ids:
        for sv in db.query(Survey).filter(Survey.version_id.in_(version_ids)).order_by(Survey.id.desc()).limit(200):
            rows.append({"id": sv.id, "code": sv.respondent.code, "status": sv.status, "version": sv.version.number,
                         "by": "Participant link" if sv.collection_mode == "public_link" else
                         "ODK Collect" if sv.collected_by == "ODK Collect" else
                         (sv.field_worker.full_name or sv.field_worker.username),
                         "answered": len(sv.answers), "total": len(sv.version.questions),
                         "setting": sv.respondent.setting,
                         "when": (sv.submitted_at or sv.updated_at).isoformat() + "Z"})
    return {"published": bool(latest), "version": latest.number if latest else None, "link": link,
            "workers": workers, "responses": rows,
            "submitted": sum(1 for r in rows if r["status"] == "submitted"),
            "in_progress": sum(1 for r in rows if r["status"] == "draft")}


class AccessIn(BaseModel):
    user_id: int
    has_access: bool


@router.post("/{study_id}/access")
def set_access(study_id: int, body: AccessIn, db: DB = Depends(get_db)):
    s = get_or_404(db, Study, study_id)
    qn = study_questionnaire(db, s)
    versions = versions_of(db, qn)
    if not versions:
        raise HTTPException(400, "Publish the questionnaire first")
    user = get_or_404(db, User, body.user_id)
    if user.role != "field":
        raise HTTPException(400, "Not a field worker")
    version = versions[-1]
    a = db.query(Assignment).filter_by(user_id=user.id, version_id=version.id).first()
    if body.has_access:
        if a:
            a.active = True
        else:
            db.add(Assignment(user_id=user.id, version_id=version.id))
    elif a:
        a.active = False
    db.commit()
    return collect(study_id, db)


@router.get("/{study_id}/export")
def export(study_id: int, db: DB = Depends(get_db)):
    s = get_or_404(db, Study, study_id)
    qn = db.get(Questionnaire, s.questionnaire_id) if s.questionnaire_id else None
    versions = versions_of(db, qn)
    if not versions:
        raise HTTPException(400, "Nothing published yet")
    data = analytics.excel_bytes(db, [v.id for v in versions])  # every published version of this study
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="responses.xlsx"'})


# ---------- the first study: the CKD/UACR work done before studies existed ----------
def create_first_study(db: DB) -> None:
    """Once: put existing documents and the latest patient questionnaire into a study, so nothing is lost."""
    if db.query(Study).count() or not (db.query(Document).count() or db.query(Questionnaire).count()):
        return
    s = Study(title="CKD and UACR", topic="Chronic Kidney Disease (CKD)",
              focus="Urine Albumin-to-Creatinine Ratio (UACR) testing", respondent_group="ckd_patient",
              context="Screening, awareness and access to UACR testing in India.")
    db.add(s)
    db.flush()
    for d in db.query(Document).order_by(Document.id):
        db.add(StudyDocument(study_id=s.id, document_id=d.id, insight_status="waiting",
                             insight_message="Not read for this study yet. Press “Read again” to find its key information."))
    qn = db.query(Questionnaire).filter(Questionnaire.respondent_group == "ckd_patient") \
        .order_by(Questionnaire.id.desc()).first()
    if qn:
        s.questionnaire_id, s.language, qn.study_id = qn.id, qn.language or "en", s.id
    db.commit()
