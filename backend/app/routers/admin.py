"""Administrator API. Every route here requires an admin login."""
import hashlib
import os
import tempfile
import secrets
from types import SimpleNamespace
import unicodedata
from datetime import timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session as DB

from .. import auth, config, i18n
from ..database import get_db
from ..models import (Answer, Assignment, Consent, Document, Domain, Evidence, GeneratedQuestion, Page, Question,
                      Questionnaire, PublicFormLink, Respondent, Run, Study, Survey, User, Variable, Version, now)
from ..services import analysis, analytics, answers, form_docx, form_pdf, form_xlsx, gemini, geo, odk, odk_central, pdf, reports, stats, topic
from ..services import trace as tracing
from .auth import user_out

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(auth.require_admin)])

Group = Literal["doctor", "health_worker", "ckd_patient", "community_member", "patient"]
Status = Literal["draft", "approved", "rejected"]
ResponseType = Literal["yes_no", "number", "single_choice", "scale"]
Language = Literal["en", "te", "hi", "kn", "or", "ta", "bn", "ne"]
assert set(Language.__args__) == set(i18n.LANGUAGE_CODES)


def get_or_404(db: DB, model, key):
    item = db.get(model, key)
    if not item:
        raise HTTPException(404, f"{model.__name__} not found")
    return item


def run_gemini(fn, *args):
    try:
        return fn(*args)
    except gemini.GeminiError as e:
        raise HTTPException(502, str(e))


# ---------- dashboard ----------
@router.get("/dashboard")
def dashboard(db: DB = Depends(get_db)):
    count = lambda model, *where: db.query(func.count(model.id)).filter(*where).scalar()
    cfg = config.gemini_settings()
    return {
        "documents": count(Document), "evidence": count(Evidence),
        "variables_approved": count(Variable, Variable.status == "approved"),
        "variables_pending": count(Variable, Variable.status == "suggested"),
        "questions_approved": count(Question, Question.status == "approved"),
        "questions_pending": count(Question, Question.status == "draft"),
        "published_versions": count(Version), "field_workers": count(User, User.role == "field"),
        "surveys_submitted": count(Survey, Survey.status == "submitted"),
        "surveys_draft": count(Survey, Survey.status == "draft"),
        "consent_declined": count(Consent, Consent.given.is_(False)),
        "gemini_key_present": bool(cfg["api_key"]), "gemini_model": cfg["model"],
        # for the "next step" tracker
        "questions_total": count(Question),
        "questions_blocked": sum(1 for q in db.query(Question).filter(Question.status != "rejected") if question_issues(q)),
        "questionnaires_ready": sum(1 for x in db.query(Questionnaire) if needs_publishing(x, db)),
        "public_links": sum(1 for link in db.query(PublicFormLink) if link_state(db, link)[1] == "active"),
        "evidence_unchecked": count(Evidence, Evidence.page_confirmed.is_(False)),
        "login_required": config.login_required(),
        "runs_running": count(Run, Run.status == "running"),
        # documents being read or worked on now (sidebar badge on Documents)
        "documents_working": count(Document, Document.status == "analysing")
        + count(Run, Run.status == "running", Run.kind == "questionnaire"),
    }


AREA_NAMES = {"rural": "Rural", "urban": "Urban", "tribal": "Tribal", "not_recorded": "Not recorded"}
CHANNEL_NAMES = {"field_worker": "Field workers", "public_link": "Participant link", "odk": "ODK Collect"}


@router.get("/dashboard/overview")
def dashboard_overview(db: DB = Depends(get_db)):
    """Collection progress for the Dashboard: headline numbers, responses per day, where responses come from,
    field worker activity and recent activity. Times are UTC ("…Z"); the browser shows them in local time."""
    iso = lambda t: t.isoformat() + "Z" if t else None  # noqa: E731
    current = now()
    week_ago, month_ago = current - timedelta(days=7), current - timedelta(days=31)
    submitted = db.query(Survey).filter(Survey.status == "submitted").all()
    drafts = db.query(Survey).filter(Survey.status == "draft").all()
    consents = db.query(Consent).all()

    def tally(values) -> list[list]:
        counts: dict[str, int] = {}
        for v in values:
            counts[v] = counts.get(v, 0) + 1
        return sorted(([k, n] for k, n in counts.items()), key=lambda x: -x[1])

    workers = []
    for u in db.query(User).filter(User.role == "field").order_by(User.full_name, User.username):
        mine = [x for x in submitted if x.field_worker_id == u.id and x.collection_mode != "public_link"]
        last = max((x.submitted_at for x in mine if x.submitted_at), default=None)
        workers.append({"name": u.full_name or u.username, "username": u.username, "active": u.active,
                        "submitted": len(mine), "last_7_days": sum(1 for x in mine if x.submitted_at and x.submitted_at >= week_ago),
                        "in_progress": sum(1 for x in drafts if x.field_worker_id == u.id),
                        "declined": sum(1 for c in consents if c.recorded_by == u.id and not c.given),
                        "last_submission": iso(last)})
    workers.sort(key=lambda w: (-w["last_7_days"], -w["submitted"], w["name"].lower()))

    events = [{"at": iso(x.submitted_at), "kind": "response", "text": f"Response {x.respondent.code} submitted",
               "detail": f"{x.version.title} · {x.collected_by}"} for x in submitted if x.submitted_at]
    events += [{"at": iso(v.published_at), "kind": "published", "text": f"Version {v.number} of “{v.title}” published",
                "detail": f"approved by {v.approved_by}"} for v in db.query(Version)]
    events += [{"at": iso(d.uploaded_at), "kind": "document", "text": f"Document “{d.title}” uploaded",
                "detail": f"{d.page_count} pages"} for d in db.query(Document)]
    events.sort(key=lambda e: e["at"] or "", reverse=True)

    live = [q for q in db.query(Questionnaire) if q.versions]
    return {
        "submitted": len(submitted),
        "submitted_today_utc_since": iso(current - timedelta(hours=24)),
        "submitted_last_7_days": sum(1 for x in submitted if x.submitted_at and x.submitted_at >= week_ago),
        "in_progress": len(drafts),
        "consent_given": sum(1 for c in consents if c.given), "consent_declined": sum(1 for c in consents if not c.given),
        "located": sum(1 for x in submitted if x.latitude is not None),
        "field_workers": len(workers), "field_workers_active_7_days": sum(1 for w in workers if w["last_7_days"]),
        "questionnaires_live": len(live),
        "public_links": sum(1 for link in db.query(PublicFormLink) if link_state(db, link)[1] == "active"),
        # the last 31 days of submissions, one time each, for the per-day chart (grouped by day in the browser)
        "recent_submissions": sorted(iso(x.submitted_at) for x in submitted if x.submitted_at and x.submitted_at >= month_ago),
        "by_channel": [[CHANNEL_NAMES.get(k, k), n] for k, n in tally(x.collection_mode for x in submitted)],
        "by_area": [[AREA_NAMES.get(k, k), n] for k, n in tally(x.respondent.setting for x in submitted)],
        "by_questionnaire": tally(x.version.title for x in submitted)[:6],
        "workers": workers,
        "activity": events[:8],
    }


@router.post("/gemini/test")
def gemini_test():
    return run_gemini(gemini.test_connection)


@router.get("/meta")
def meta(db: DB = Depends(get_db)):
    return {"groups": config.RESPONDENT_GROUPS, "default_consent": config.DEFAULT_CONSENT,
            "languages": {code: {"name": v[0], "native": v[1], "label": i18n.label(code)}
                          for code, v in i18n.LANGUAGES.items()},
            "ui": {code: i18n.ui(code) for code in i18n.LANGUAGE_CODES},  # respondent-screen words, for previews
            "domains": [{"id": d.id, "name": d.name} for d in db.query(Domain).order_by(Domain.id)],
            "field_login_required": config.field_login_required(),
            # OCR for scanned PDFs: switched on when Tesseract is installed (it is in the Docker image).
            "ocr": {"available": pdf.ocr_available(), "languages": pdf.ocr_language_names()}}


class DomainIn(BaseModel):
    name: str = Field(min_length=3, max_length=120)


@router.post("/domains")
def add_domain(body: DomainIn, db: DB = Depends(get_db)):
    if db.query(Domain).filter(func.lower(Domain.name) == body.name.strip().lower()).first():
        raise HTTPException(409, "That domain already exists")
    db.add(Domain(name=body.name.strip()))
    db.commit()
    return {"ok": True}


# ---------- documents ----------
def document_out(db: DB, d: Document) -> dict:
    return {
        "id": d.id, "title": d.title, "filename": d.filename, "source_url": d.source_url,
        "issuer": d.issuer, "publication_year": d.publication_year, "edition": d.edition,
        "jurisdiction": d.jurisdiction, "canonical_status": d.canonical_status,
        "superseded_by": d.superseded_by,
        "superseded_by_title": (db.get(Document, d.superseded_by).title
                                if d.superseded_by and db.get(Document, d.superseded_by) else None),
        "page_count": d.page_count, "status": d.status, "message": d.message,
        "relevant_pages": db.query(Page).filter(Page.document_id == d.id, Page.relevance > 0).count(),
        "evidence_count": db.query(Evidence).filter(Evidence.document_id == d.id).count(),
        # A questionnaire being generated from it right now (seen from every page and after a reload).
        "generating": generating_run(db, d.id),
    }


def generating_run(db: DB, doc_id: int) -> dict | None:
    r = (db.query(Run).filter(Run.kind == "questionnaire", Run.document_id == doc_id, Run.status == "running")
         .order_by(Run.id.desc()).first())
    if not r:
        return None
    return {"run_id": r.id, "language": r.language, "started_at": r.started_at.isoformat() + "Z",
            "step": r.steps[-1]["title"] if r.steps else "Starting"}


def ingest(db: DB, data: bytes, filename: str) -> tuple[str, str]:
    """Store a copy of a PDF given as bytes and extract its text. The original file is never modified."""
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
        return "failed", f"larger than {config.MAX_UPLOAD_MB} MB"
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=config.UPLOAD_DIR, suffix=".part", delete=False) as tmp:
        tmp.write(data)
    return ingest_file(db, Path(tmp.name), filename, hashlib.sha256(data).hexdigest())


def ingest_file(db: DB, tmp: Path, filename: str, digest: str, ocr: bool = True) -> tuple[str, str]:
    """Ingest a PDF already written to a temporary file in UPLOAD_DIR (moved into place, or deleted).

    Working from a file on disk rather than from memory lets large PDFs (hundreds of MB) be uploaded.
    Each step is recorded for the Processing steps page.
    """
    t = tracing.Trace("upload", document_title=Path(filename).stem.replace("_", " ")[:300])
    size = tmp.stat().st_size if tmp.exists() else 0
    t.step("Receive the file", f"{Path(filename).name}, {size / 1024 / 1024:.1f} MB.",
           stats=[["File", Path(filename).name], ["Size", f"{size / 1024 / 1024:.2f} MB"],
                  ["Fingerprint (SHA-256)", digest[:16] + "…"]])
    try:
        with open(tmp, "rb") as fh:
            if not fh.read(1024).lstrip().startswith(b"%PDF"):
                t.step("Check it is a PDF", "The file does not start with %PDF.", status="error")
                t.fail("Not a PDF file.")
                return "failed", "not a PDF file"
        existing = db.query(Document).filter(Document.sha256 == digest).first()
        if existing:
            t.step("Check it is new", f"The same file is already uploaded as “{existing.title}”.", status="error")
            t.fail("Already uploaded (same fingerprint).", status="stopped")
            return "duplicate", "already in the corpus"
        opened = t.start("Open the PDF and extract the text of every page",
                         "PyMuPDF reads each page's text in reading order, and the page number printed on it.")
        try:
            pages = pdf.extract_pages_with_labels(tmp)
        except Exception as e:
            t.finish_step(opened, "error", summary=f"Could not read the PDF: {e}")
            t.fail(f"Could not read PDF: {e}")
            return "failed", f"could not read PDF: {e}"
        texts = [text for text, _ in pages]
        from_labels = sum(1 for text, label in pages if label and label != pdf.guess_printed_page(text))
        from_text = sum(1 for text, label in pages if label and label == pdf.guess_printed_page(text))
        t.finish_step(opened, summary=f"{len(pages)} pages read.",
                      stats=[["Pages", len(pages)],
                             ["Printed number from the PDF's page labels", from_labels],
                             ["Printed number found in the header/footer", from_text],
                             ["No printed number found", sum(1 for _, label in pages if not label)]])
        scanned = [i for i, (text, _) in enumerate(pages, 1) if len(text.strip()) < pdf.OCR_MIN_CHARS]
        if scanned and ocr and pdf.ocr_available():
            reading = t.start("Read scanned pages with OCR",
                              f"{len(scanned)} page(s) have little or no selectable text. Tesseract reads the page images "
                              f"({', '.join(pdf.ocr_language_names())}).")
            found = pdf.ocr_pages(tmp, scanned)
            read = 0
            for n, text in found.items():
                if len(text.strip()) > len(pages[n - 1][0].strip()):
                    label = pages[n - 1][1] or pdf.guess_printed_page(text)
                    pages[n - 1] = (text, label)
                    read += 1
            texts = [text for text, _ in pages]
            t.finish_step(reading, summary=f"{read} of {len(scanned)} scanned page(s) now have text.",
                          stats=[["Scanned pages", len(scanned)], ["Read with OCR", read],
                                 ["Languages", ", ".join(pdf.ocr_language_names())]])
        elif scanned and ocr and sum(len(text.strip()) for text, _ in pages) < pdf.OCR_MIN_CHARS * max(len(pages), 1):
            t.step("Read scanned pages with OCR", f"{len(scanned)} page(s) look scanned, but OCR (Tesseract) is not "
                   "installed on this computer, so they stay without text.", status="error")
        os.chmod(tmp, 0o644)  # temporary files are private; stored copies are ordinary files
        os.replace(tmp, config.UPLOAD_DIR / f"{digest}.pdf")
    finally:
        tmp.unlink(missing_ok=True)
    doc = Document(title=Path(filename).stem.replace("_", " ")[:300], filename=Path(filename).name[:300],
                   sha256=digest, page_count=len(texts))
    doc.pages = [Page(number=i, text=text, printed_label=label, relevance=pdf.relevance(text))
                 for i, (text, label) in enumerate(pages, 1)]
    tracing.text_step(t, [(text, label, i) for i, (text, label) in enumerate(pages, 1)],
                      title="Score each page for CKD/UACR content")
    average = sum(len(x.strip()) for x in texts) / max(len(texts), 1)
    if sum(len(x.strip()) for x in texts) < 50 * max(len(texts), 1):
        doc.status = "needs_ocr"
        doc.message = ("Little or no text found, even after OCR. Check the scan quality, or upload a searchable PDF."
                       if ocr and pdf.ocr_available() else
                       "Little or no text found (probably a scan). Upload it with OCR switched on, or upload a searchable PDF.")
    t.step("Check for scanned pages", f"About {average:,.0f} characters per page: "
           + ("too little text, probably a scan." if doc.status == "needs_ocr"
              else "the text is selectable, ready to use."),
           status="error" if doc.status == "needs_ocr" else "done",
           stats=[["Average characters per page", f"{average:,.0f}"], ["Needed for normal text", "50 or more"]])
    db.add(doc)
    db.commit()
    t.document_id, t.document_title = doc.id, doc.title
    if doc.status == "needs_ocr":
        t.fail(doc.message, status="error")
    else:
        t.done(f"Uploaded: {len(pages)} pages, {sum(1 for p in doc.pages if p.relevance > 0)} mention CKD/UACR.")
    return "added", doc.status


def save_upload(src, limit: int) -> tuple[Path | None, str]:
    """Copy an uploaded or local file to a temporary file in 1 MB pieces, hashing as it goes.

    Returns (temporary path, sha256), or (None, "") when the file is larger than the limit.
    """
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    digest, size = hashlib.sha256(), 0
    with tempfile.NamedTemporaryFile(dir=config.UPLOAD_DIR, suffix=".part", delete=False) as tmp:
        while chunk := src.read(1024 * 1024):
            size += len(chunk)
            if size > limit:
                break
            digest.update(chunk)
            tmp.write(chunk)
    if size > limit:
        Path(tmp.name).unlink(missing_ok=True)
        return None, ""
    return Path(tmp.name), digest.hexdigest()


def ingest_stream(db: DB, src, filename: str, ocr: bool = True) -> tuple[str, str]:
    path, digest = save_upload(src, config.MAX_UPLOAD_MB * 1024 * 1024)
    if path is None:
        return "failed", f"larger than {config.MAX_UPLOAD_MB} MB"
    return ingest_file(db, path, filename, digest, ocr)


@router.post("/documents/{doc_id}/ocr")
def read_with_ocr(doc_id: int, db: DB = Depends(get_db)):
    """Read the scanned pages of a stored PDF again with OCR (for PDFs uploaded without it)."""
    doc = get_or_404(db, Document, doc_id)
    stored = config.UPLOAD_DIR / f"{doc.sha256}.pdf"
    if not stored.exists():
        raise HTTPException(400, "Only PDFs can be read with OCR")
    if not pdf.ocr_available():
        raise HTTPException(400, "OCR (Tesseract) is not installed on this computer")
    t = tracing.Trace("upload", document=doc)
    scanned = [p for p in doc.pages if len((p.text or "").strip()) < pdf.OCR_MIN_CHARS]
    reading = t.start("Read scanned pages with OCR", f"{len(scanned)} page(s) have little or no text.")
    found = pdf.ocr_pages(stored, [p.number for p in scanned])
    read = 0
    for p in scanned:
        text = found.get(p.number, "")
        if len(text.strip()) > len((p.text or "").strip()):
            p.text, p.relevance = text, pdf.relevance(text)
            p.printed_label = p.printed_label or pdf.guess_printed_page(text)
            read += 1
    t.finish_step(reading, summary=f"{read} of {len(scanned)} scanned page(s) now have text.")
    total = sum(len((p.text or "").strip()) for p in doc.pages)
    if doc.status == "needs_ocr" and total >= pdf.OCR_MIN_CHARS * max(len(doc.pages), 1):
        doc.status, doc.message = "extracted", f"Scanned pages read with OCR ({read} page(s))."
    db.commit()
    if doc.status == "needs_ocr":
        t.fail("Still too little text after OCR. Check the scan quality, or upload a searchable PDF.", status="error")
        raise HTTPException(400, f"{read} page(s) read, but there is still too little text. Check the scan quality, "
                                 "or upload a searchable PDF.")
    t.done(f"{read} scanned page(s) read with OCR.")
    return {"read": read, "scanned": len(scanned), "status": doc.status}


@router.get("/documents")
def documents(db: DB = Depends(get_db)):
    return [document_out(db, d) for d in db.query(Document).order_by(Document.id.desc())]


@router.post("/documents")
def upload(files: list[UploadFile] = File(...), ocr: bool = True, db: DB = Depends(get_db)):
    """Upload PDFs. Scanned pages are read with OCR unless ?ocr=false."""
    results = []
    for f in files:
        outcome, note = ingest_stream(db, f.file, f.filename or "document.pdf", ocr)
        results.append({"filename": f.filename, "outcome": outcome, "note": note})
    return results


class FolderIn(BaseModel):
    path: str


@router.post("/documents/import-folder")
def import_folder(body: FolderIn, db: DB = Depends(get_db)):
    folder = Path(body.path.strip().strip('"')).expanduser()
    if not folder.is_dir():
        raise HTTPException(400, "That folder does not exist on the server computer")
    files = sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf")
    if not files:
        raise HTTPException(400, "No PDF files found in that folder")
    results = []
    for p in files[:500]:
        with open(p, "rb") as fh:
            outcome, note = ingest_stream(db, fh, p.name)
        results.append({"filename": p.name, "outcome": outcome, "note": note})
    return results


class DocumentEdit(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    source_url: str = Field(default="", max_length=500)
    issuer: str = Field(default="", max_length=300)
    publication_year: str = Field(default="", max_length=40)
    edition: str = Field(default="", max_length=120)
    jurisdiction: str = Field(default="", max_length=120)
    canonical_status: Literal["current", "superseded"] = "current"
    superseded_by: int | None = None


@router.patch("/documents/{doc_id}")
def edit_document(doc_id: int, body: DocumentEdit, db: DB = Depends(get_db)):
    d = get_or_404(db, Document, doc_id)
    newer = None
    if body.canonical_status == "superseded" and body.superseded_by is not None:
        if body.superseded_by == d.id:
            raise HTTPException(400, "A document cannot replace itself")
        newer = get_or_404(db, Document, body.superseded_by)
        if newer.canonical_status == "superseded":
            raise HTTPException(400, "The replacement document is itself marked superseded")
    for key, value in body.model_dump().items():
        setattr(d, key, value.strip() if isinstance(value, str) else value)
    if body.canonical_status == "current":
        d.superseded_by = None
    db.commit()
    return document_out(db, d)


def require_current(doc: Document) -> None:
    if doc.canonical_status == "superseded":
        raise HTTPException(409, "This document is marked as superseded by a newer edition. "
                                 "Use the current edition, or mark this one current if that is wrong.")


def _published_question_ids(db: DB) -> set[int]:
    return {item.get("id") for v in db.query(Version) for item in (v.questions or []) if isinstance(item, dict)}


def document_usage(db: DB, d: Document) -> dict:
    """What depends on a document: its evidence, the questions citing it and where those are used."""
    evidence_ids = [e.id for e in db.query(Evidence.id).filter(Evidence.document_id == d.id)]
    questions = db.query(Question).filter(Question.evidence_id.in_(evidence_ids)).all() if evidence_ids else []
    qids = {q.id for q in questions}
    answered = {a for (a,) in db.query(Answer.question_id).filter(Answer.question_id.in_(qids)).distinct()} if qids else set()
    locked = (qids & _published_question_ids(db)) | answered
    questionnaires = [qn for qn in db.query(Questionnaire) if qids & set(qn.question_ids or [])]
    return {"evidence": len(evidence_ids), "evidence_ids": evidence_ids, "questions": len(questions),
            "question_ids": sorted(qids), "locked_questions": len(locked),
            "questionnaires": [qn.title for qn in questionnaires]}


@router.get("/documents/{doc_id}/usage")
def get_document_usage(doc_id: int, db: DB = Depends(get_db)):
    usage = document_usage(db, get_or_404(db, Document, doc_id))
    usage.pop("evidence_ids")
    usage.pop("question_ids")
    return usage


def _forget_evidence(db: DB, evidence_ids: set[int]) -> None:
    """Unlink deleted evidence from variables."""
    if not evidence_ids:
        return
    for v in db.query(Variable):
        if set(v.evidence_ids or []) & evidence_ids:
            v.evidence_ids = [i for i in v.evidence_ids if i not in evidence_ids]


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: int, force: bool = False, db: DB = Depends(get_db)):
    """Delete a document. With force=true the draft questions generated from it are deleted too."""
    d = get_or_404(db, Document, doc_id)
    if d.status == "analysing":
        raise HTTPException(409, "Evidence extraction is running for this document. Press Stop, wait for it to stop, then delete.")
    usage = document_usage(db, d)
    if usage["locked_questions"]:
        raise HTTPException(409, f"{usage['locked_questions']} questions from this document are in a published questionnaire "
                                 "or already have collected answers, so it cannot be deleted (that would break your "
                                 "data). Use Edit details and mark it as superseded instead.")
    if usage["questions"] and not force:
        raise HTTPException(409, f"{usage['questions']} questions cite this document. Delete them together with the document?")
    qids = set(usage["question_ids"])
    removed_questionnaires = 0
    if qids:
        for qn in db.query(Questionnaire).all():
            if qids & set(qn.question_ids or []):
                qn.question_ids = [i for i in qn.question_ids if i not in qids]
                if not qn.question_ids and not qn.versions:
                    db.delete(qn)  # an unpublished questionnaire left with no questions
                    removed_questionnaires += 1
        variable_ids = {q.variable_id for q in db.query(Question).filter(Question.id.in_(qids))}
        db.query(Question).filter(Question.id.in_(qids)).delete(synchronize_session=False)
        db.flush()
    else:
        variable_ids = set()
    evidence_ids = set(usage["evidence_ids"])
    _forget_evidence(db, evidence_ids)
    removed_variables = 0
    for v in db.query(Variable).filter(Variable.id.in_(variable_ids)) if variable_ids else []:
        # AI-suggested variables that existed only for this document's questions go with them.
        if (v.origin == "ai" and v.status == "suggested" and not v.evidence_ids
                and not db.query(Question).filter(Question.variable_id == v.id).count()):
            db.delete(v)
            removed_variables += 1
    db.query(Evidence).filter(Evidence.document_id == d.id).delete(synchronize_session=False)
    (config.UPLOAD_DIR / f"{d.sha256}.pdf").unlink(missing_ok=True)
    db.delete(d)
    db.commit()
    return {"ok": True, "questions_deleted": len(qids), "evidence_deleted": len(evidence_ids),
            "questionnaires_deleted": removed_questionnaires, "variables_deleted": removed_variables}


@router.delete("/documents/{doc_id}/evidence")
def clear_document_evidence(doc_id: int, db: DB = Depends(get_db)):
    """Remove this document's extracted evidence, except passages that questions cite."""
    d = get_or_404(db, Document, doc_id)
    if d.status == "analysing":
        raise HTTPException(409, "Evidence extraction is running. Press Stop first.")
    cited = {i for (i,) in db.query(Question.evidence_id).filter(Question.evidence_id.isnot(None)).distinct()}
    ids = {e.id for e in db.query(Evidence).filter(Evidence.document_id == d.id) if e.id not in cited}
    _forget_evidence(db, ids)
    if ids:
        db.query(Evidence).filter(Evidence.id.in_(ids)).delete(synchronize_session=False)
    kept = db.query(Evidence).filter(Evidence.document_id == d.id).count()
    if d.status in ("analysed", "error"):
        d.status, d.message = "extracted", ""
    db.commit()
    return {"deleted": len(ids), "kept": kept}


@router.post("/documents/{doc_id}/stop")
def stop_analysis(doc_id: int, db: DB = Depends(get_db)):
    d = get_or_404(db, Document, doc_id)
    if d.status != "analysing":
        return {"ok": True, "message": "Nothing is running for this document."}
    if analysis.request_stop(d.id):
        d.message = "Stopping after the current part finishes..."
    else:  # no extraction is actually running (e.g. it died): just release the document
        d.status, d.message = "error", "Stopped."
    db.commit()
    return {"ok": True}


@router.get("/documents/{doc_id}/file")
def document_file(doc_id: int, db: DB = Depends(get_db)):
    """The stored PDF, so reviewers can check a quote and its printed page number."""
    d = get_or_404(db, Document, doc_id)
    stored = config.UPLOAD_DIR / f"{d.sha256}.pdf"
    if not stored.exists():
        raise HTTPException(404, "The stored PDF file is missing from data/uploads")
    return FileResponse(stored, media_type="application/pdf", filename=d.filename)


@router.get("/documents/{doc_id}/pages/{number}")
def page_text(doc_id: int, number: int, db: DB = Depends(get_db)):
    page = db.query(Page).filter(Page.document_id == doc_id, Page.number == number).first()
    if not page:
        raise HTTPException(404, "Page not found")
    return {"number": number, "text": page.text}


@router.post("/documents/{doc_id}/analyse")
def analyse(doc_id: int, tasks: BackgroundTasks, db: DB = Depends(get_db)):
    d = get_or_404(db, Document, doc_id)
    require_current(d)
    if d.status == "analysing":
        raise HTTPException(409, "Analysis is already running")
    if d.status == "needs_ocr":
        raise HTTPException(400, "This document has no readable text")
    if not config.gemini_settings()["api_key"]:
        raise HTTPException(400, "No Gemini API key. Put GEMINI_API_KEY in backend/.env")
    d.status, d.message = "analysing", "Starting..."
    db.commit()
    tasks.add_task(analysis.analyse_document, d.id)
    return {"ok": True}


def evidence_out(e: Evidence | None) -> dict | None:
    if not e:
        return None
    return {"id": e.id, "document": e.document.title, "document_id": e.document_id,
            "document_year": e.document.publication_year, "document_status": e.document.canonical_status,
            "page": e.page_number, "printed_page": e.printed_page, "page_confirmed": e.page_confirmed,
            "quote": e.quote, "summary": e.summary, "domain": e.domain.name}


class GenerateDocIn(BaseModel):
    language: Language = "en"  # the questionnaire is written directly in this language
    fresh: bool = False  # ask Gemini for new suggestions instead of reusing the saved answer


@router.post("/documents/{doc_id}/generate-patient-questionnaire")
def generate_document_patient_questionnaire(doc_id: int, body: GenerateDocIn | None = None, db: DB = Depends(get_db)):
    doc = get_or_404(db, Document, doc_id)
    require_current(doc)
    if doc.status == "needs_ocr":
        raise HTTPException(400, "This PDF appears to be scanned. Run OCR and upload a searchable PDF first.")
    body = body or GenerateDocIn()
    return run_gemini(analysis.generate_patient_questionnaire, db, doc, body.language, body.fresh)


# ---------- generation history: every suggestion from every generation ----------
def bank_item_out(g: GeneratedQuestion, questions: dict) -> dict:
    q = questions.get(g.question_id)
    return {"id": g.id, "position": g.position, "text": g.text, "text_en": g.text_en, "response_type": g.response_type,
            "options": g.options or [], "allow_dont_know": g.allow_dont_know, "allow_na": g.allow_na,
            "page": g.page, "quote": g.quote, "variable_name": g.variable_name, "domain": g.domain,
            "purpose": g.purpose, "outcome": g.outcome, "reason": g.reason, "language": g.language,
            # where it is now: the saved question and the researcher's decision on it
            "question_id": q.id if q else None, "question_code": q.code if q else None,
            "question_status": q.status if q else None}


@router.get("/history")
def history_documents(db: DB = Depends(get_db)):
    """One line per PDF that has been turned into questions, newest first."""
    rows = {}
    for g in db.query(GeneratedQuestion).order_by(GeneratedQuestion.id):
        r = rows.setdefault(g.document_id, {"document_id": g.document_id, "document_title": g.document_title,
                                           "runs": set(), "suggestions": 0, "kept": 0, "rejected": 0,
                                           "languages": set(), "last": g.created_at})
        r["runs"].add(g.run_id)
        r["suggestions"] += 1
        r["kept" if g.outcome != "rejected" else "rejected"] += 1
        r["languages"].add(g.language)
        r["last"] = max(r["last"], g.created_at)
        r["document_title"] = g.document_title
    out = [{**r, "runs": len(r["runs"]), "languages": sorted(r["languages"]),
            "last": r["last"].isoformat() + "Z"} for r in rows.values()]
    return sorted(out, key=lambda r: r["last"], reverse=True)


@router.get("/history/{document_id}")
def history_generations(document_id: int, db: DB = Depends(get_db)):
    """Every generation from one PDF, newest first, each with ALL its suggestions."""
    items = db.query(GeneratedQuestion).filter(GeneratedQuestion.document_id == document_id) \
        .order_by(GeneratedQuestion.run_id.desc(), GeneratedQuestion.position).all()
    questions = {q.id: q for q in db.query(Question).filter(Question.id.in_({g.question_id for g in items if g.question_id}))}
    runs = {r.id: r for r in db.query(Run).filter(Run.id.in_({g.run_id for g in items if g.run_id}))}
    order = list(dict.fromkeys(g.run_id for g in items))
    total = len(order)
    out = []
    for n, run_id in enumerate(order):
        group = [g for g in items if g.run_id == run_id]
        run = runs.get(run_id)
        out.append({"run_id": run_id, "number": total - n, "language": group[0].language,
                    "language_label": i18n.label(group[0].language), "fresh": group[0].fresh,
                    "created_at": group[0].created_at.isoformat() + "Z",
                    "status": run.status if run else "done",
                    "questionnaire_id": (run.result or {}).get("questionnaire_id") if run else None,
                    "items": [bank_item_out(g, questions) for g in group]})
    return {"document_id": document_id, "document_title": items[0].document_title if items else "",
            "document_exists": db.get(Document, document_id) is not None, "generations": out}


class UseIn(BaseModel):
    questionnaire_id: int | None = None  # also add it to this questionnaire


@router.post("/history/items/{item_id}/use")
def use_suggestion(item_id: int, body: UseIn | None = None, db: DB = Depends(get_db)):
    """Turn a stored suggestion (usually one the checks rejected) into a draft question for review."""
    g = get_or_404(db, GeneratedQuestion, item_id)
    existing = db.get(Question, g.question_id) if g.question_id else None
    if existing:
        raise HTTPException(409, f"Already saved as {existing.code}.")
    if not g.text.strip():
        raise HTTPException(400, "This suggestion has no question text.")
    try:
        options = answers.clean_options(g.response_type, g.options or [])
    except ValueError as e:
        raise HTTPException(400, f"Its answer options cannot be used ({e}). Write the question by hand instead.")
    domains = {d.name.lower(): d for d in db.query(Domain).order_by(Domain.id)}
    domain = domains.get(g.domain.strip().lower()) or next(iter(domains.values()))
    # Keep its language only if it is really written in it (it may have been rejected for that very reason).
    language = g.language if i18n.in_language(g.text, g.language) else "en"
    name = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in g.variable_name).strip("_")[:120] or f"Suggestion_{g.id}"
    variable = db.query(Variable).filter(func.lower(Variable.name) == name.lower()).first()
    if variable is None:
        variable = Variable(name=name, definition=g.variable_definition or g.purpose or g.text,
                            measurement=g.measurement or "Recorded from the answer", domain_id=domain.id,
                            status="suggested", origin="ai")
        db.add(variable)
        db.flush()
    # Cite the source only if the quote really is on that page; otherwise the question has no evidence yet.
    evidence, note = None, "Source quote could not be verified: add or check the evidence before publishing."
    doc = db.get(Document, g.document_id) if g.document_id else None
    page = next((p for p in doc.pages if p.number == g.page), None) if doc else None
    if page is not None and pdf.quote_on_page(g.quote, page.text):
        evidence = db.query(Evidence).filter(Evidence.document_id == doc.id, Evidence.page_number == page.number,
                                             Evidence.quote == g.quote.strip()).first()
        if evidence is None:
            evidence = Evidence(document_id=doc.id, domain_id=variable.domain_id, page_number=page.number,
                                printed_page=page.printed_label or "", quote=g.quote.strip(), summary=g.purpose[:2000])
            db.add(evidence)
            db.flush()
        note = ""
    q = Question(text=g.text.strip(), response_type=g.response_type, options=options, allow_dont_know=g.allow_dont_know,
                 allow_na=g.allow_na, respondent_group="ckd_patient", language=language,
                 text_en=g.text_en if language != "en" else "", purpose=(g.purpose or "")[:2000],
                 variable_id=variable.id, evidence_id=evidence.id if evidence else None, status="draft", origin="ai")
    db.add(q)
    db.flush()
    g.question_id = q.id
    added_to = None
    if body and body.questionnaire_id:
        qn = get_or_404(db, Questionnaire, body.questionnaire_id)
        if qn.respondent_group != q.respondent_group or (qn.language or "en") != language:
            raise HTTPException(400, f"“{qn.title}” is for another respondent group or language.")
        qn.question_ids = [*(qn.question_ids or []), q.id]
        added_to = qn.title
    db.commit()
    return {"question_id": q.id, "code": q.code, "language": language, "evidence": evidence is not None,
            "note": note, "added_to": added_to}


@router.get("/history-export")
def history_export(document_id: int | None = None, db: DB = Depends(get_db)):
    """All stored suggestions (kept and rejected) as an Excel file."""
    query = db.query(GeneratedQuestion)
    if document_id:
        query = query.filter(GeneratedQuestion.document_id == document_id)
    items = query.order_by(GeneratedQuestion.document_id, GeneratedQuestion.run_id, GeneratedQuestion.position).all()
    questions = {q.id: q for q in db.query(Question).filter(Question.id.in_({g.question_id for g in items if g.question_id}))}
    rows = [{"document": g.document_title, "generation_run": g.run_id, "generated_at_utc": g.created_at.isoformat(timespec="seconds"),
             "language": g.language, "new_suggestions": g.fresh, "position": g.position, "question": g.text,
             "english_meaning": g.text_en, "response_type": g.response_type, "options": " | ".join(g.options or []),
             "page": g.page, "quote": g.quote, "variable": g.variable_name, "domain": g.domain, "purpose": g.purpose,
             "app_check": g.outcome, "reason": g.reason,
             "saved_as": questions[g.question_id].code if g.question_id in questions else "",
             "review_status": questions[g.question_id].status if g.question_id in questions else ""} for g in items]
    data = analytics.frame_to_excel(rows, "all_generated_questions")
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="all_generated_questions.xlsx"'})


# ---------- processing steps (pipeline runs) ----------
def run_out(r: Run, steps: bool = False) -> dict:
    out = {"id": r.id, "kind": r.kind, "document_id": r.document_id, "document_title": r.document_title,
           "language": r.language, "language_label": i18n.label(r.language) if r.language else "",
           "status": r.status, "summary": r.summary, "result": r.result or {}, "step_count": len(r.steps or []),
           "started_at": r.started_at.isoformat() + "Z",
           "finished_at": r.finished_at.isoformat() + "Z" if r.finished_at else None,
           "seconds": round((r.finished_at - r.started_at).total_seconds(), 1) if r.finished_at else None}
    if steps:
        out["steps"] = r.steps or []
    return out


@router.get("/runs")
def runs(kind: str | None = None, document_id: int | None = None, db: DB = Depends(get_db)):
    query = db.query(Run)
    if kind:
        query = query.filter(Run.kind == kind)
    if document_id:
        query = query.filter(Run.document_id == document_id)
    return [run_out(r) for r in query.order_by(Run.id.desc()).limit(200)]


@router.get("/runs/{run_id}")
def run_detail(run_id: int, db: DB = Depends(get_db)):
    return run_out(get_or_404(db, Run, run_id), steps=True)


@router.delete("/runs")
def clear_runs(db: DB = Depends(get_db)):
    """Delete the recorded history (not the documents, questions or answers)."""
    n = db.query(Run).filter(Run.status != "running").delete(synchronize_session=False)
    db.commit()
    return {"deleted": n}


@router.get("/evidence")
def evidence(document_id: int | None = None, domain_id: int | None = None, db: DB = Depends(get_db)):
    q = db.query(Evidence)
    if document_id:
        q = q.filter(Evidence.document_id == document_id)
    if domain_id:
        q = q.filter(Evidence.domain_id == domain_id)
    return [evidence_out(e) for e in q.order_by(Evidence.document_id, Evidence.page_number).limit(1000)]


class EvidenceCheck(BaseModel):
    printed_page: str = Field(default="", max_length=20)
    page_confirmed: bool


@router.patch("/evidence/{evidence_id}")
def check_evidence(evidence_id: int, body: EvidenceCheck, db: DB = Depends(get_db)):
    """A reviewer records the printed page number after checking the quote against the PDF."""
    e = get_or_404(db, Evidence, evidence_id)
    if body.page_confirmed and not body.printed_page.strip():
        raise HTTPException(400, "Enter the page number printed on the PDF page before confirming")
    e.printed_page, e.page_confirmed = body.printed_page.strip(), body.page_confirmed
    db.commit()
    return evidence_out(e)


@router.delete("/evidence/{evidence_id}")
def delete_evidence(evidence_id: int, db: DB = Depends(get_db)):
    e = get_or_404(db, Evidence, evidence_id)
    if db.query(Question).filter(Question.evidence_id == e.id).count():
        raise HTTPException(409, "A question cites this evidence, so it cannot be deleted")
    db.delete(e)
    db.commit()
    return {"ok": True}


# ---------- variables ----------
class VariableIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    definition: str = Field(min_length=5)
    measurement: str = Field(min_length=5)
    domain_id: int
    status: Literal["suggested", "approved", "rejected"] = "approved"
    evidence_ids: list[int] = []


def variable_out(v: Variable) -> dict:
    return {"id": v.id, "name": v.name, "definition": v.definition, "measurement": v.measurement,
            "domain_id": v.domain_id, "domain": v.domain.name, "status": v.status, "origin": v.origin,
            "evidence_ids": v.evidence_ids or []}


@router.get("/variables")
def variables(db: DB = Depends(get_db)):
    return [variable_out(v) for v in db.query(Variable).order_by(Variable.domain_id, Variable.name)]


def save_variable(db: DB, v: Variable, body: VariableIn) -> dict:
    name = body.name.strip().replace(" ", "_")
    clash = db.query(Variable).filter(func.lower(Variable.name) == name.lower(), Variable.id != (v.id or 0))
    if clash.first():
        raise HTTPException(409, "A variable with that name already exists")
    get_or_404(db, Domain, body.domain_id)
    linked = db.query(Evidence).filter(Evidence.id.in_(body.evidence_ids or []), Evidence.domain_id == body.domain_id).all()
    if len(linked) != len(set(body.evidence_ids or [])):
        raise HTTPException(400, "Each linked evidence item must exist and belong to the selected research domain")
    v.name, v.definition, v.measurement = name, body.definition, body.measurement
    v.domain_id, v.status, v.evidence_ids = body.domain_id, body.status, list(dict.fromkeys(body.evidence_ids or []))
    db.add(v)
    db.commit()
    db.refresh(v)
    return variable_out(v)


@router.post("/variables")
def add_variable(body: VariableIn, db: DB = Depends(get_db)):
    return save_variable(db, Variable(origin="manual"), body)


@router.put("/variables/{var_id}")
def edit_variable(var_id: int, body: VariableIn, db: DB = Depends(get_db)):
    return save_variable(db, get_or_404(db, Variable, var_id), body)


@router.post("/variables/suggest")
def suggest(db: DB = Depends(get_db)):
    return {"added": run_gemini(analysis.suggest_variables, db)}


# ---------- questions ----------
class QuestionIn(BaseModel):
    text: str = Field(min_length=5)
    variable_id: int
    respondent_group: Group
    evidence_id: int | None = None
    purpose: str = ""
    response_type: ResponseType = "yes_no"
    options: list[str] = []
    allow_dont_know: bool = True
    allow_na: bool = False
    reverse_scored: bool = False
    language: Language = "en"
    text_en: str = Field(default="", max_length=4000)


class StatusIn(BaseModel):
    ids: list[int]
    status: Status
    # When approving: also approve the AI-suggested variables these questions measure.
    approve_variables: bool = False


# What still stands between a question and publication. The UI shows these as a checklist and
# publishing refuses a questionnaire while any question has one.
ISSUES = {
    "variable_not_approved": "Approve the variable it measures",
    "page_not_checked": "Check the source page",
    "not_approved": "Approve the question",
    "superseded_source": "Cites a superseded document edition: re-cite or remove it",
    "rejected": "Rejected: remove it from the questionnaire",
}


def question_issues(q: Question) -> list[str]:
    if q.status == "rejected":
        return ["rejected"]
    issues = []
    if q.variable.status != "approved":
        issues.append("variable_not_approved")
    if q.evidence and q.evidence.document.canonical_status == "superseded":
        issues.append("superseded_source")
    if q.evidence and not q.evidence.page_confirmed:
        issues.append("page_not_checked")
    if q.status != "approved":
        issues.append("not_approved")
    return issues


class GenerateIn(BaseModel):
    variable_ids: list[int] = Field(min_length=1, max_length=20)
    respondent_group: Group
    per_variable: int = Field(default=2, ge=1, le=5)


def question_out(q: Question) -> dict:
    return {
        "id": q.id, "code": q.code, "text": q.text, "response_type": q.response_type,
        "options": q.options or [],
        "allow_dont_know": q.allow_dont_know, "allow_na": q.allow_na, "reverse_scored": q.reverse_scored,
        "respondent_group": q.respondent_group, "purpose": q.purpose, "variable_id": q.variable_id,
        "language": q.language or "en", "language_label": i18n.label(q.language or "en"), "text_en": q.text_en or "",
        "variable": q.variable.name, "variable_status": q.variable.status,
        "focus": topic.focus(q.text, q.text_en or "", q.evidence.quote if q.evidence else ""),
        "domain": q.variable.domain.name, "status": q.status,
        "origin": q.origin, "evidence_id": q.evidence_id, "evidence": evidence_out(q.evidence),
        "issues": question_issues(q),
    }


@router.get("/questions")
def questions(db: DB = Depends(get_db)):
    return [question_out(q) for q in db.query(Question).order_by(Question.id.desc())]


def check_links(db: DB, body: QuestionIn):
    if get_or_404(db, Variable, body.variable_id).status != "approved":
        raise HTTPException(400, "Approve the variable first")
    if body.evidence_id:
        get_or_404(db, Evidence, body.evidence_id)
    try:
        body.options = answers.clean_options(body.response_type, body.options)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if body.response_type != "yes_no":
        body.reverse_scored = False
    if body.language == "en":
        body.text_en = ""
    elif not i18n.in_language(body.text, body.language):
        raise HTTPException(400, f"The question is marked {i18n.LANGUAGES[body.language][0]} but is not written in "
                                 f"the {i18n.LANGUAGES[body.language][2]} script.")


@router.post("/questions")
def add_question(body: QuestionIn, db: DB = Depends(get_db)):
    check_links(db, body)
    q = Question(**body.model_dump(), origin="manual")
    db.add(q)
    db.commit()
    db.refresh(q)
    return question_out(q)


@router.put("/questions/{qid}")
def edit_question(qid: int, body: QuestionIn, db: DB = Depends(get_db)):
    q = get_or_404(db, Question, qid)
    check_links(db, body)
    # Published answers refer to this question, so its variable and type are frozen after use.
    used = db.query(Version).all()
    if any(item["id"] == q.id for v in used for item in v.questions) and (
            body.response_type != q.response_type or body.variable_id != q.variable_id
            or (body.options or []) != (q.options or []) or body.language != (q.language or "en")):
        raise HTTPException(409, "This question has been published. Create a new question to change its "
                                 "type, answer options, language or variable.")
    for key, value in body.model_dump().items():
        setattr(q, key, value)
    q.status = "draft"  # edited questions must be approved again
    db.commit()
    db.refresh(q)
    return question_out(q)


@router.put("/questionnaires/{qn_id}/questions/{qid}")
def edit_questionnaire_question(qn_id: int, qid: int, body: QuestionIn, db: DB = Depends(get_db)):
    """Edit a question from the Publish page. A question already in a published version keeps its answer type and
    options (collected answers refer to them): changing those saves a new question in its place in this questionnaire,
    ready to publish as the next version. Either way the question needs approval again."""
    item = get_or_404(db, Questionnaire, qn_id)
    q = get_or_404(db, Question, qid)
    if qid not in (item.question_ids or []):
        raise HTTPException(404, "This question is not in this questionnaire")
    check_links(db, body)
    published = any(x["id"] == q.id for v in db.query(Version).all() for x in v.questions)
    frozen = (body.response_type != q.response_type or body.variable_id != q.variable_id
              or (body.options or []) != (q.options or []) or body.language != (q.language or "en"))
    if published and frozen:
        new = Question(**body.model_dump(), origin=q.origin, status="draft")
        db.add(new)
        db.flush()
        item.question_ids = [new.id if i == q.id else i for i in item.question_ids]
        db.commit()
        db.refresh(new)
        return {"question": question_out(new), "replaced": q.code}
    for key, value in body.model_dump().items():
        setattr(q, key, value)
    q.status = "draft"  # edited questions must be approved again
    db.commit()
    db.refresh(q)
    return {"question": question_out(q), "replaced": None}


@router.post("/questions/status")
def set_status(body: StatusIn, db: DB = Depends(get_db)):
    items = db.query(Question).filter(Question.id.in_(body.ids)).all()
    variables_approved = set()
    if body.status == "approved":
        rejected_vars = [q.code for q in items if q.variable.status == "rejected"]
        if rejected_vars:
            raise HTTPException(400, f"The variable for {', '.join(rejected_vars)} was rejected. "
                                     "Edit the question to use another variable, or reject the question.")
        pending = [q for q in items if q.variable.status != "approved"]
        if pending and not body.approve_variables:
            raise HTTPException(400, f"Variable not approved for: {', '.join(q.code for q in pending)}")
        for q in pending:
            q.variable.status = "approved"
            variables_approved.add(q.variable.name)
    for q in items:
        q.status = body.status
    db.commit()
    return {"updated": len(items), "variables_approved": sorted(variables_approved)}


@router.post("/questions/generate")
def generate(body: GenerateIn, db: DB = Depends(get_db)):
    chosen = db.query(Variable).filter(Variable.id.in_(body.variable_ids), Variable.status == "approved").all()
    if not chosen:
        raise HTTPException(400, "Select at least one approved variable")
    return run_gemini(analysis.generate_questions, db, chosen, body.respondent_group, body.per_variable)


@router.post("/questions/{qid}/regenerate")
def regenerate(qid: int, db: DB = Depends(get_db)):
    q = get_or_404(db, Question, qid)
    run_gemini(analysis.regenerate_question, db, q)
    return question_out(q)


# ---------- questionnaires ----------
class QuestionnaireIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    respondent_group: Group
    consent_text: str = Field(min_length=20)
    question_ids: list[int] = []
    language: Language = "en"


class PublishIn(BaseModel):
    approved_by: str = Field(min_length=3, max_length=120)
    approval_note: str = ""
    # The admin confirmed the warning: publish even though some questions are not fully reviewed.
    skip_review: bool = False


# Review steps that "Publish without full review" may skip. Rejected questions and superseded sources
# are decisions already made, so they still block publishing.
SKIPPABLE = {"variable_not_approved", "page_not_checked", "not_approved"}


def questionnaire_out(q: Questionnaire, db: DB | None = None) -> dict:
    readiness = []
    if db is not None:
        by_id = {x.id: x for x in db.query(Question).filter(Question.id.in_(q.question_ids or []))}
        readiness = [{"id": i, "code": by_id[i].code, "text": by_id[i].text, "status": by_id[i].status,
                      "issues": question_issues(by_id[i])} for i in q.question_ids or [] if i in by_id]
    extra = {}
    if db is not None:
        version_ids = [v.id for v in q.versions]
        extra = {
            "responses": db.query(Survey).filter(Survey.version_id.in_(version_ids), Survey.status == "submitted").count()
            if version_ids else 0,
            "active_links": db.query(PublicFormLink).filter(PublicFormLink.version_id.in_(version_ids),
                                                            PublicFormLink.active.is_(True)).count() if version_ids else 0,
            "field_workers": db.query(Assignment).filter(Assignment.version_id.in_(version_ids),
                                                         Assignment.active.is_(True)).count() if version_ids else 0,
            "changed": changed_since_publish(q, db),
            "study_id": q.study_id,
            "share_link": share_link(q, db),
        }
    return {
        **extra,
        "id": q.id, "title": q.title, "respondent_group": q.respondent_group,
        "language": q.language or "en", "language_label": i18n.label(q.language or "en"),
        "consent_text": q.consent_text, "question_ids": q.question_ids,
        "readiness": readiness, "ready": bool(readiness) and not any(r["issues"] for r in readiness),
        # Can be published after the "not fully reviewed" warning: nothing left but skippable review steps.
        "can_force": bool(readiness) and all(set(r["issues"]) <= SKIPPABLE for r in readiness),
        "versions": [{"id": v.id, "number": v.number, "approved_by": v.approved_by, "reviewed": v.reviewed,
                      "approval_note": v.approval_note, "published_at": v.published_at.isoformat() + "Z",
                      "unreviewed": sum(1 for x in v.questions if x.get("issues")),
                      "questions": v.questions, "title": v.title, "consent_text": v.consent_text,
                      "language": v.language or "en", "language_label": i18n.label(v.language or "en")}
                     for v in q.versions],
    }


def share_link(q: Questionnaire, db: DB) -> dict | None:
    """The newest participant link of the live version that can still be shown and used (None if there is none)."""
    if not q.versions:
        return None
    live = max(q.versions, key=lambda v: v.number)
    links = db.query(PublicFormLink).filter(PublicFormLink.version_id == live.id).order_by(PublicFormLink.id.desc()).all()
    for link in links:
        count, state = link_state(db, link)
        if state == "active":
            if not link.share_path:  # made before v25: only its fingerprint was kept
                return {"hidden": True, "version": live.number}
            return {"path": link.share_path, "version": live.number, "responses": count,
                    "expires_at": link.expires_at.isoformat() + "Z" if link.expires_at else None}
    return None


def changed_since_publish(item: Questionnaire, db: DB) -> bool:
    """The draft differs from the latest published version (questions, wording, answers, title or consent)."""
    if not item.versions:
        return bool(item.question_ids)
    last = max(item.versions, key=lambda v: v.number)
    by_id = {q.id: q for q in db.query(Question).filter(Question.id.in_(item.question_ids or []))}
    current = [(i, by_id[i].text, by_id[i].response_type, by_id[i].options or []) for i in item.question_ids or [] if i in by_id]
    frozen = [(x["id"], x["text"], x["response_type"], x.get("options") or []) for x in last.questions]
    return current != frozen or item.title != last.title or item.consent_text != last.consent_text


def needs_publishing(item: Questionnaire, db: DB) -> bool:
    """Ready to publish, and either never published or changed since its latest version."""
    if not questionnaire_out(item, db)["ready"]:
        return False
    if not item.versions:
        return True
    last = max(item.versions, key=lambda v: v.number)
    by_id = {q.id: q for q in db.query(Question).filter(Question.id.in_(item.question_ids or []))}
    current = [(i, by_id[i].text, by_id[i].response_type, by_id[i].options or []) for i in item.question_ids if i in by_id]
    frozen = [(x["id"], x["text"], x.get("response_type", "yes_no"), x.get("options") or []) for x in last.questions]
    return (current != frozen or item.title != last.title or item.consent_text != last.consent_text
            or (item.language or "en") != (last.language or "en"))


@router.get("/questionnaires")
def questionnaires(db: DB = Depends(get_db)):
    return [questionnaire_out(q, db) for q in db.query(Questionnaire).order_by(Questionnaire.id.desc())]


def save_questionnaire(db: DB, item: Questionnaire, body: QuestionnaireIn) -> dict:
    ids = list(dict.fromkeys(body.question_ids))
    found = db.query(Question).filter(Question.id.in_(ids)).all()
    if len(found) != len(ids) or any(q.respondent_group != body.respondent_group for q in found):
        raise HTTPException(400, "Every question must exist and match the questionnaire's respondent group")
    other = [q.code for q in found if (q.language or "en") != body.language]
    if other:
        raise HTTPException(400, f"A questionnaire is in one language. {', '.join(other)} are not in "
                                 f"{i18n.LANGUAGES[body.language][0]}.")
    item.title, item.respondent_group, item.language = body.title, body.respondent_group, body.language
    item.consent_text, item.question_ids = body.consent_text, ids
    db.add(item)
    db.commit()
    db.refresh(item)
    return questionnaire_out(item, db)


@router.post("/questionnaires")
def add_questionnaire(body: QuestionnaireIn, db: DB = Depends(get_db)):
    return save_questionnaire(db, Questionnaire(), body)


@router.put("/questionnaires/{qn_id}")
def edit_questionnaire(qn_id: int, body: QuestionnaireIn, db: DB = Depends(get_db)):
    return save_questionnaire(db, get_or_404(db, Questionnaire, qn_id), body)


@router.post("/questionnaires/{qn_id}/publish")
def publish(qn_id: int, body: PublishIn, user: User = Depends(auth.require_admin), db: DB = Depends(get_db)):
    item = get_or_404(db, Questionnaire, qn_id)
    by_id = {q.id: q for q in db.query(Question).filter(Question.id.in_(item.question_ids))}
    chosen = [by_id[i] for i in item.question_ids if i in by_id]
    if not chosen:
        raise HTTPException(400, "Add at least one question first")
    all_issues = [(q.code, question_issues(q)) for q in chosen if question_issues(q)]
    blocked = [(code, issues if not body.skip_review else [i for i in issues if i not in SKIPPABLE])
               for code, issues in all_issues]
    blocked = [(code, issues) for code, issues in blocked if issues]
    if blocked:
        lines = "; ".join(f"{code}: {', '.join(ISSUES[i].lower() for i in issues)}" for code, issues in blocked)
        raise HTTPException(400, f"Not ready to publish. {lines}.")
    reviewed = not all_issues
    note = body.approval_note
    if not reviewed:
        note = (f"[Published without full review: {len(all_issues)} of {len(chosen)} questions not fully "
                f"reviewed] {note}").strip()
    snapshot = []
    for q in chosen:
        data = question_out(q)
        for key in ("status", "origin", "evidence_id", "variable_id", "variable_status"):
            data.pop(key)
        snapshot.append(data)
    version = Version(questionnaire_id=item.id, number=len(item.versions) + 1, title=item.title,
                      respondent_group=item.respondent_group, language=item.language or "en",
                      consent_text=item.consent_text, questions=snapshot, approved_by=body.approved_by, approval_note=note, reviewed=reviewed)
    db.add(version)
    db.flush()
    # Every published version gets its participant link straight away (no expiry), shown under the title.
    new_public_link(db, version.id, user, None, None)
    db.commit()
    db.refresh(item)
    return questionnaire_out(item, db)


DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def form_file(data: bytes, title: str, label: str, suffix: str, media: str) -> Response:
    # Letters of any script are kept (a Telugu title gives a Telugu file name); vowel signs count as letters.
    safe = "".join(ch if ch.isalnum() or unicodedata.category(ch).startswith("M") or ch in " -_" else "_"
                   for ch in title).strip().replace(" ", "_") or "form"
    ascii_name = "".join(ch if ch.isascii() and (ch.isalnum() or ch in "-_") else "_" for ch in safe).strip("_") or "form"
    disposition = (f'attachment; filename="{ascii_name}_{label}.{suffix}"; '
                   f"filename*=UTF-8''{quote(f'{safe}_{label}.{suffix}')}")
    return Response(data, media_type=media, headers={"Content-Disposition": disposition})


def draft_form(db: DB, qn: Questionnaire) -> SimpleNamespace:
    """The questionnaire as it is now (not published), shaped like a published version for the form builders."""
    by_id = {q.id: q for q in db.query(Question).filter(Question.id.in_(qn.question_ids or []))}
    questions = [question_out(by_id[i]) for i in qn.question_ids or [] if i in by_id]
    if not questions:
        raise HTTPException(400, "Add at least one question first")
    return SimpleNamespace(title=qn.title, respondent_group=qn.respondent_group, language=qn.language or "en",
                           consent_text=qn.consent_text, questions=questions, number=0, approved_by="",
                           published_at=None, reviewed=True, draft=True)


@router.get("/versions/{version_id}/form.pdf")
def download_form(version_id: int, db: DB = Depends(get_db)):
    """The published questionnaire as a blank, printable PDF form (no responses)."""
    v = get_or_404(db, Version, version_id)
    return form_file(form_pdf.form_pdf_bytes(v), v.title, f"v{v.number}", "pdf", "application/pdf")


@router.get("/versions/{version_id}/form.docx")
def download_form_docx(version_id: int, db: DB = Depends(get_db)):
    """The published questionnaire as an editable Word form."""
    v = get_or_404(db, Version, version_id)
    return form_file(form_docx.form_docx_bytes(v), v.title, f"v{v.number}", "docx", DOCX)


# ---------- ODK Collect ----------
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/versions/{version_id}/xlsform.xlsx")
def download_xlsform(version_id: int, db: DB = Depends(get_db)):
    """The published questionnaire as an XLSForm, for ODK Collect / ODK Central (offline interviews on phones)."""
    v = get_or_404(db, Version, version_id)
    return form_file(odk.build_xlsform(v), v.title, f"v{v.number}_ODK", "xlsx", XLSX)


@router.get("/odk/status")
def odk_status():
    s = config.odk_settings()
    return {"central_configured": odk_central.configured(), "central_url": s["url"],
            "project_id": s["project_id"]}


MAX_ODK_FILE = 50 * 1024 * 1024


@router.post("/versions/{version_id}/odk-import")
def odk_import(version_id: int, file: UploadFile = File(...), user: User = Depends(auth.require_admin),
               db: DB = Depends(get_db)):
    """Import ODK submissions for this version: ODK Central's "Submissions CSV" (or ODK Briefcase CSV), or JSON."""
    import json
    v = get_or_404(db, Version, version_id)
    data = file.file.read(MAX_ODK_FILE + 1)
    if len(data) > MAX_ODK_FILE:
        raise HTTPException(413, "The file is larger than 50 MB. Export fewer submissions at a time.")
    name = (file.filename or "").lower()
    try:
        if name.endswith(".json"):
            parsed = json.loads(data.decode("utf-8-sig"))
            rows = odk.read_json(parsed.get("value", parsed) if isinstance(parsed, dict) else parsed)
        elif name.endswith(".csv"):
            rows = odk.read_csv(data)
        else:
            raise HTTPException(400, "Choose the .csv file exported from ODK Central (Submissions → Download → CSV), "
                                     "or a .json file")
    except (ValueError, UnicodeDecodeError, AttributeError) as e:
        raise HTTPException(400, f"Could not read the file: {e}")
    if not rows:
        raise HTTPException(400, "The file has no submissions")
    return odk.import_rows(db, v, rows, user)


def run_central(fn, *args):
    try:
        return fn(*args)
    except odk_central.CentralError as e:
        raise HTTPException(502, str(e))


@router.post("/versions/{version_id}/odk-central/publish")
def odk_central_publish(version_id: int, db: DB = Depends(get_db)):
    """Send this published version to the ODK Central project, ready for ODK Collect."""
    v = get_or_404(db, Version, version_id)
    return run_central(odk_central.publish_form, odk.build_xlsform(v), odk.form_id(v), str(v.number))


@router.post("/versions/{version_id}/odk-central/pull")
def odk_central_pull(version_id: int, user: User = Depends(auth.require_admin), db: DB = Depends(get_db)):
    """Fetch this version's submissions from ODK Central and import the new ones."""
    v = get_or_404(db, Version, version_id)
    records = run_central(odk_central.fetch_submissions, odk.form_id(v))
    return odk.import_rows(db, v, odk.read_json(records), user)


@router.get("/versions/{version_id}/form.xlsx")
def download_form_xlsx(version_id: int, db: DB = Depends(get_db)):
    """The published questionnaire as an Excel form, with a drop-down of the allowed answers for each question."""
    v = get_or_404(db, Version, version_id)
    return form_file(form_xlsx.form_xlsx_bytes(v), v.title, f"v{v.number}", "xlsx", XLSX)


def filled(db: DB, version_ids: list[int]) -> list:
    """Every interview of these versions (in progress and submitted), with its consent record."""
    rows = []
    for s in db.query(Survey).filter(Survey.version_id.in_(version_ids)).order_by(Survey.id):
        rows.append((s, db.query(Consent).filter(Consent.respondent_id == s.respondent_id).first()))
    return rows


@router.get("/versions/{version_id}/responses.xlsx")
def download_filled_forms(version_id: int, db: DB = Depends(get_db)):
    """The form and every filled form of this published version: one row per interview, one column per question."""
    v = get_or_404(db, Version, version_id)
    return form_file(form_xlsx.form_xlsx_bytes(v, filled(db, [v.id])), v.title, f"v{v.number}_filled_forms", "xlsx", XLSX)


@router.get("/surveys/{survey_id}/record.xlsx")
def survey_record_xlsx(survey_id: int, db: DB = Depends(get_db)):
    """One filled form as an Excel file."""
    detail = survey_detail(survey_id, db)
    return form_file(form_xlsx.survey_xlsx_bytes(detail), f"interview_{detail['respondent_code']}", "form", "xlsx", XLSX)


@router.get("/questionnaires/{qn_id}/form.{kind}")
def download_draft_form(qn_id: int, kind: Literal["pdf", "docx", "xlsx"], db: DB = Depends(get_db)):
    """The questionnaire as it is now, before (or between) publishing, as a PDF, Word or Excel form marked "Draft"."""
    qn = get_or_404(db, Questionnaire, qn_id)
    form = draft_form(db, qn)
    if kind == "xlsx":
        return form_file(form_xlsx.form_xlsx_bytes(form), qn.title, "draft", "xlsx", XLSX)
    if kind == "pdf":
        return form_file(form_pdf.form_pdf_bytes(form), qn.title, "draft", "pdf", "application/pdf")
    return form_file(form_docx.form_docx_bytes(form), qn.title, "draft", "docx", DOCX)


@router.post("/questionnaires/{qn_id}/duplicate")
def duplicate_questionnaire(qn_id: int, db: DB = Depends(get_db)):
    """A new draft with the same questions and consent (e.g. to adapt it for another group of people)."""
    qn = get_or_404(db, Questionnaire, qn_id)
    copy = Questionnaire(title=f"{qn.title} (copy)"[:200], respondent_group=qn.respondent_group, language=qn.language,
                         consent_text=qn.consent_text, question_ids=list(qn.question_ids or []))
    db.add(copy)
    db.commit()
    return questionnaire_out(copy, db)


@router.delete("/questionnaires/{qn_id}")
def delete_questionnaire(qn_id: int, db: DB = Depends(get_db)):
    """Deletes a draft that was never published. Its questions stay in Review questions."""
    qn = get_or_404(db, Questionnaire, qn_id)
    if qn.versions:
        raise HTTPException(409, "This questionnaire has been published, so it is kept with its answers.")
    for study in db.query(Study).filter(Study.questionnaire_id == qn.id):
        study.questionnaire_id = None
    db.delete(qn)
    db.commit()
    return {"ok": True}


# ---------- field workers, assignments, monitoring ----------
class WorkerIn(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    full_name: str = Field(default="", max_length=120)
    # Optional while login is switched off; required when login is enabled (config.LOGIN_ENABLED).
    password: str | None = Field(default=None, min_length=8, max_length=128)


class WorkerEdit(BaseModel):
    active: bool | None = None
    full_name: str | None = Field(default=None, max_length=120)
    password: str | None = Field(default=None, min_length=8, max_length=128)


class AssignIn(BaseModel):
    user_id: int
    version_id: int


@router.get("/field-workers")
def field_workers(db: DB = Depends(get_db)):
    out = []
    for u in db.query(User).filter(User.role == "field").order_by(User.username):
        surveys = db.query(Survey).filter(Survey.field_worker_id == u.id)
        last = db.query(func.max(Survey.submitted_at)).filter(Survey.field_worker_id == u.id).scalar()
        assignments = db.query(Assignment).filter(Assignment.user_id == u.id, Assignment.active.is_(True))
        out.append({
            **user_out(u),
            "submitted": surveys.filter(Survey.status == "submitted").count(),
            "drafts": surveys.filter(Survey.status == "draft").count(),
            "declined": db.query(Consent).filter(Consent.recorded_by == u.id, Consent.given.is_(False)).count(),
            "last_submission": last.isoformat() + "Z" if last else None,
            "assignments": [{"id": a.id, "version_id": a.version_id,
                             "label": f"{a.version.title} (v{a.version.number})"} for a in assignments],
        })
    return out


@router.post("/field-workers")
def add_worker(body: WorkerIn, db: DB = Depends(get_db)):
    name = body.username.strip().lower()
    if db.query(User).filter(User.username == name).first() or name == config.LOCAL_ADMIN:
        raise HTTPException(409, "That username is taken")
    if not body.password and config.field_login_required():
        raise HTTPException(400, "Enter a password (at least 8 characters)")
    db.add(User(username=name, full_name=body.full_name, role="field",
                password_hash=auth.hash_password(body.password or secrets.token_urlsafe(24))))
    db.commit()
    return {"ok": True}


@router.patch("/field-workers/{user_id}")
def edit_worker(user_id: int, body: WorkerEdit, db: DB = Depends(get_db)):
    u = get_or_404(db, User, user_id)
    if u.role != "field":
        raise HTTPException(400, "Not a field worker")
    if body.active is not None:
        u.active = body.active
        if not body.active:
            auth.end_sessions(db, u.id)  # signed out on every phone at once
    if body.full_name is not None:
        u.full_name = body.full_name.strip()
    if body.password:
        u.password_hash = auth.hash_password(body.password)
        auth.end_sessions(db, u.id)  # the old password's logins stop working
    db.commit()
    return user_out(u)


@router.post("/assignments")
def assign(body: AssignIn, db: DB = Depends(get_db)):
    if get_or_404(db, User, body.user_id).role != "field":
        raise HTTPException(400, "Not a field worker")
    get_or_404(db, Version, body.version_id)
    a = db.query(Assignment).filter_by(user_id=body.user_id, version_id=body.version_id).first()
    if a:
        a.active = True
    else:
        db.add(Assignment(user_id=body.user_id, version_id=body.version_id))
    db.commit()
    return {"ok": True}


@router.delete("/assignments/{assignment_id}")
def unassign(assignment_id: int, db: DB = Depends(get_db)):
    get_or_404(db, Assignment, assignment_id).active = False
    db.commit()
    return {"ok": True}


class PublicLinkIn(BaseModel):
    expires_in_days: int | None = Field(default=30, ge=1, le=365)
    max_responses: int | None = Field(default=None, ge=1, le=100000)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def link_state(db: DB, link: PublicFormLink) -> tuple[int, str]:
    """Submitted responses, and whether the link can still be used: active, disabled, expired or full."""
    count = db.query(Survey).filter(Survey.public_link_id == link.id, Survey.status == "submitted").count()
    if not link.active:
        return count, "disabled"
    if link.expires_at and link.expires_at < now():
        return count, "expired"
    if link.max_responses is not None and count >= link.max_responses:
        return count, "full"
    return count, "active"


@router.get("/public-links")
def public_links(db: DB = Depends(get_db)):
    rows = db.query(PublicFormLink).order_by(PublicFormLink.id.desc()).limit(100).all()
    result = []
    for link in rows:
        count, state = link_state(db, link)
        result.append({"id": link.id, "version_id": link.version_id, "title": link.version.title,
                       "version": link.version.number, "active": state == "active", "state": state,
                       "responses": count, "max_responses": link.max_responses,
                       "expires_at": link.expires_at.isoformat() + "Z" if link.expires_at else None,
                       "created_at": link.created_at.isoformat() + "Z"})
    return result


def new_public_link(db: DB, version_id: int, user: User, expires_in_days: int | None,
                    max_responses: int | None) -> PublicFormLink:
    """Make a participant link for a published version (older active links for it stop working). Not committed."""
    # A new link supersedes older active links for the same published version.
    for old in db.query(PublicFormLink).filter_by(version_id=version_id, active=True):
        old.active = False
    token = secrets.token_urlsafe(32)
    link = PublicFormLink(token_hash=token_digest(token), version_id=version_id, created_by=user.id,
                          expires_at=now() + timedelta(days=expires_in_days) if expires_in_days else None,
                          max_responses=max_responses, share_path=f"/survey/{token}")
    db.add(link)
    return link


@router.post("/versions/{version_id}/public-links")
def create_public_link(version_id: int, body: PublicLinkIn,
                       user: User = Depends(auth.require_admin), db: DB = Depends(get_db)):
    get_or_404(db, Version, version_id)
    link = new_public_link(db, version_id, user, body.expires_in_days, body.max_responses)
    db.commit()
    return {"id": link.id, "path": link.share_path, "expires_at": link.expires_at.isoformat() + "Z" if link.expires_at else None}


@router.post("/public-links/{link_id}/revoke")
def revoke_public_link(link_id: int, db: DB = Depends(get_db)):
    link = get_or_404(db, PublicFormLink, link_id)
    link.active = False
    db.commit()
    return {"ok": True}


@router.get("/surveys")
def surveys(db: DB = Depends(get_db)):
    return [{"id": s.id, "respondent_code": s.respondent.code, "group": s.respondent.category,
             "questionnaire": f"{s.version.title} (v{s.version.number})", "status": s.status,
             "field_worker": s.collected_by,
             "collection_mode": s.collection_mode, "answered": len(s.answers),
             "language": s.version.language or "en", "language_label": i18n.label(s.version.language or "en"),
             "total": len(s.version.questions), "updated_at": s.updated_at.isoformat() + "Z",
             "observations": [o.text for o in s.observations], "setting": s.respondent.setting,
             "located": s.latitude is not None,
             "submitted_at": s.submitted_at.isoformat() + "Z" if s.submitted_at else None}
            for s in db.query(Survey).order_by(Survey.id.desc()).limit(500)]


@router.get("/surveys/{survey_id}")
def survey_detail(survey_id: int, db: DB = Depends(get_db)):
    """One response, question by question, with the answer shown as the respondent saw it."""
    s = get_or_404(db, Survey, survey_id)
    given = {a.question_id: a.value for a in s.answers}
    special = {"dont_know": "Don't know", "na": "Not applicable", "yes": "Yes", "no": "No"}
    words = i18n.ui(s.version.language or "en")
    rows = []
    for i, q in enumerate(s.version.questions, 1):
        value = given.get(q["id"])
        label = special.get(value, value) if value is not None else None
        if value in special and (s.version.language or "en") != "en":
            label = f'{words[value]} ({special[value]})'  # as the respondent saw it, with English
        options = q.get("options") or []
        if value and q.get("response_type") in ("single_choice", "scale") and value.isdigit() \
                and 1 <= int(value) <= len(options):
            label = options[int(value) - 1]
        rows.append({"n": i, "id": q["id"], "code": q.get("code"), "text": q["text"],
                     "response_type": q.get("response_type"), "variable": q.get("variable"),
                     "text_en": q.get("text_en") or "", "value": value, "label": label})
    consent = db.query(Consent).filter(Consent.respondent_id == s.respondent_id).first()
    return {"id": s.id, "respondent_code": s.respondent.code, "status": s.status,
            "group": s.respondent.category, "setting": s.respondent.setting,
            "questionnaire": f"{s.version.title} (v{s.version.number})",
            "language_label": i18n.label(s.version.language or "en"),
            "field_worker": s.collected_by,
            "consent_method": consent.method if consent else None,
            "updated_at": s.updated_at.isoformat() + "Z",
            "submitted_at": s.submitted_at.isoformat() + "Z" if s.submitted_at else None,
            "observations": [o.text for o in s.observations], "answers": rows,
            "location": {"latitude": s.latitude, "longitude": s.longitude, "accuracy": s.location_accuracy}
            if s.latitude is not None else None}


@router.get("/surveys/{survey_id}/record.html", response_class=HTMLResponse)
def survey_record(survey_id: int, db: DB = Depends(get_db)):
    """One interview as a printable page (Jinja2 template), for the study file."""
    detail = survey_detail(survey_id, db)
    s = db.get(Survey, survey_id)
    return HTMLResponse(reports.render("survey_record.html", s=detail, lang=s.version.language or "en",
                                       group_label=config.RESPONDENT_GROUPS.get(detail["group"], detail["group"])))


@router.delete("/respondents/{code}")
def withdraw(code: str, db: DB = Depends(get_db)):
    """Permanently erase a respondent who withdraws consent."""
    r = db.query(Respondent).filter(Respondent.code == code.strip().upper()).first()
    if not r:
        raise HTTPException(404, "No respondent with that ID")
    for s in db.query(Survey).filter(Survey.respondent_id == r.id):
        db.delete(s)
    db.query(Consent).filter(Consent.respondent_id == r.id).delete()
    db.flush()
    db.delete(r)
    db.commit()
    return {"ok": True}


# ---------- analysis and export ----------
class Filters(BaseModel):
    """The Analysis page's filters (all optional)."""
    version_id: int | None = None
    group: Group | None = None
    setting: Literal["rural", "urban", "tribal", "not_recorded"] | None = None
    collected: str | None = None  # "link", "field" or a field worker's username
    date_from: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    date_to: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")

    def frame(self, db: DB):
        return stats.filter_frame(analytics.responses_frame(db, self.version_id, self.group), self.setting,
                                  self.collected, self.date_from, self.date_to)

    def extra(self) -> dict:
        return {"setting": self.setting, "collected": self.collected, "date_from": self.date_from, "date_to": self.date_to}


def records(t):
    return t.astype(object).where(t.notna(), None).to_dict("records")


@router.get("/analytics")
def analytics_view(f: Filters = Depends(), db: DB = Depends(get_db)):
    frame = f.frame(db)
    full = analytics.responses_frame(db)  # for the filter choices
    tables = {name: records(t) for name, t in analytics.all_summaries(frame).items()}
    versions = [{"id": v.id, "label": f"{v.title} (v{v.number})"} for v in db.query(Version)]
    surveys = frame.drop_duplicates("survey_id") if not frame.empty else frame
    count = lambda col: {k: int(v) for k, v in surveys[col].value_counts().items()} if not surveys.empty else {}  # noqa: E731
    collected = stats.with_collection(surveys) if not surveys.empty else surveys
    return {"surveys": int(frame.survey_id.nunique()) if not frame.empty else 0, "versions": versions, **tables,
            "by_setting": count("setting"), "by_group": count("respondent_group"),
            "by_collection": {k: int(v) for k, v in collected["collection"].value_counts().items()} if not surveys.empty else {},
            "first_day": surveys.submitted_at_utc.min()[:10] if not surveys.empty else None,
            "last_day": surveys.submitted_at_utc.max()[:10] if not surveys.empty else None,
            "choices": {"collectors": sorted(full.field_worker.unique().tolist()) if not full.empty else [],
                        "settings": sorted(full.setting.unique().tolist()) if not full.empty else []},
            "questions": stats.questions(frame) if not frame.empty else []}


@router.get("/analysis/compare")
def analysis_compare(factor: Literal["setting", "respondent_group", "language", "collection", "field_worker"] = "setting",
                     f: Filters = Depends(), db: DB = Depends(get_db)):
    """Every question compared across groups, with the right test for each answer type."""
    return stats.compare(f.frame(db), factor)


@router.get("/analysis/crosstab")
def analysis_crosstab(a: str, b: str, include_unknown: bool = False, f: Filters = Depends(), db: DB = Depends(get_db)):
    """How the answers to two questions relate, in the same surveys."""
    try:
        return stats.crosstab(f.frame(db), a, b, include_unknown)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/reports/summary.html", response_class=HTMLResponse)
def summary_report(f: Filters = Depends(), db: DB = Depends(get_db)):
    """A printable summary of the submitted interviews (Jinja2 template), with the Analysis page's filters."""
    frame = f.frame(db)
    tables = analytics.all_summaries(frame)
    surveys = frame.drop_duplicates("survey_id") if not frame.empty else frame
    count = lambda col: {str(k): int(v) for k, v in surveys[col].value_counts().items()} if not surveys.empty else {}  # noqa: E731
    collected = stats.with_collection(surveys) if not surveys.empty else surveys
    rows = located(f, db)
    submitted = len(geo.surveys(db, f.version_id, f.group, f.setting, f.collected, f.date_from, f.date_to,
                                located=False))
    scope = "All published questionnaires"
    if f.version_id:
        v = get_or_404(db, Version, f.version_id)
        scope = f"{v.title} (v{v.number}) · {i18n.label(v.language or 'en')}"
    filters = ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in {"group": f.group, **f.extra()}.items() if v)
    html = reports.render(
        "summary_report.html", scope=scope, filters=filters,
        totals={"surveys": int(frame.survey_id.nunique()) if not frame.empty else 0,
                "questions": int(frame.question_code.nunique()) if not frame.empty else 0,
                "first_day": surveys.submitted_at_utc.min()[:10] if not surveys.empty else None,
                "last_day": surveys.submitted_at_utc.max()[:10] if not surveys.empty else None},
        breakdowns=[("Area type", count("setting")), ("Respondent group", count("respondent_group")),
                    ("Language", count("language")),
                    ("Collected through", {str(k): int(v) for k, v in collected["collection"].value_counts().items()}
                     if not surveys.empty else {})],
        yes_no=records(tables["question_summary"]), choices=records(tables["choice_summary"]),
        numbers=records(tables["numeric_summary"]), places=geo.summary(db, rows, submitted))
    return HTMLResponse(html)


# ---------- interview locations (map) ----------
def located(f: Filters, db: DB) -> list[Survey]:
    return geo.surveys(db, f.version_id, f.group, f.setting, f.collected, f.date_from, f.date_to)


@router.get("/map/geojson")
def map_geojson(f: Filters = Depends(), db: DB = Depends(get_db)):
    """Submitted interviews that have a location, as GeoJSON (longitude, latitude; WGS84)."""
    return geo.geojson(located(f, db))


@router.get("/map/summary")
def map_summary(f: Filters = Depends(), db: DB = Depends(get_db)):
    rows = located(f, db)
    submitted = len(geo.surveys(db, f.version_id, f.group, f.setting, f.collected, f.date_from, f.date_to,
                                located=False))
    return geo.summary(db, rows, submitted)


@router.get("/map/nearby")
def map_nearby(latitude: float, longitude: float, radius_km: float = 5, f: Filters = Depends(),
               db: DB = Depends(get_db)):
    """Interviews within radius_km of a point, nearest first (PostGIS when available)."""
    if not 0 < radius_km <= 500:
        raise HTTPException(400, "Radius must be more than 0 and at most 500 km")
    try:
        features = geo.nearby(db, latitude, longitude, radius_km, located(f, db))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"type": "FeatureCollection", "features": features, "backend": geo.spatial_backend(db),
            "centre": {"latitude": latitude, "longitude": longitude}, "radius_km": radius_km}


@router.get("/export/geojson")
def export_geojson(f: Filters = Depends(), db: DB = Depends(get_db)):
    import json
    data = json.dumps(geo.geojson(located(f, db)), ensure_ascii=False, indent=1).encode("utf-8")
    return Response(data, media_type="application/geo+json",
                    headers={"Content-Disposition": 'attachment; filename="interview_locations.geojson"'})


@router.get("/export/{kind}")
def export(kind: Literal["excel", "csv"], f: Filters = Depends(), db: DB = Depends(get_db)):
    version_id, group = f.version_id, f.group
    if kind == "excel":
        data, name = analytics.excel_bytes(db, version_id, group, f.extra()), "survey_data.xlsx"
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        data, name, media = analytics.csv_zip_bytes(db, version_id, group, f.extra()), "survey_csv.zip", "application/zip"
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})
