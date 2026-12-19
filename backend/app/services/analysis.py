"""Document analysis, variable suggestion and question generation."""
import re
import threading

from sqlalchemy.orm import Session as DB

from .. import config, i18n
from ..database import SessionLocal
from ..models import Document, Domain, Evidence, GeneratedQuestion, Question, Questionnaire, Variable
from . import answers, gemini, pdf, trace as tracing

CHUNK_CHARS = 30_000
QUESTION_RULES = """Rules for every question:
- Answerable with Yes or No by this respondent group from their own knowledge or experience.
- One idea only (no "and/or" double questions). Plain language. Neutral, never leading.
- Never ask a patient or community member to judge clinical or policy matters they cannot know.
  For them, avoid unexplained jargon (say "a urine test for kidney damage (UACR)").
- Do not ask for names, phone numbers, addresses or other identifying details.
- favourable_answer is the answer that indicates MORE of the variable (e.g. more availability).
- allow_not_applicable is true only if the question could genuinely not apply to someone."""


def _chunks(pages):
    chunk, size = [], 0
    for page in pages:
        block = f'<page number="{page.number}">\n{page.text[:CHUNK_CHARS]}\n</page>\n'
        if chunk and size + len(block) > CHUNK_CHARS:
            yield chunk
            chunk, size = [], 0
        chunk.append((page, block))
        size += len(block)
    if chunk:
        yield chunk


_running: set[int] = set()
_stop: set[int] = set()
_lock = threading.Lock()


def request_stop(document_id: int) -> bool:
    """Ask a running extraction to stop after its current part. False if none is running."""
    with _lock:
        if document_id not in _running:
            return False
        _stop.add(document_id)
        return True


class _Stopped(Exception):
    pass


def analyse_document(document_id: int) -> None:
    """Runs in the background. Progress and errors are stored on the document."""
    with _lock:
        _running.add(document_id)
        _stop.discard(document_id)
    try:
        _analyse_document(document_id)
    finally:
        with _lock:
            _running.discard(document_id)
            _stop.discard(document_id)


def _analyse_document(document_id: int) -> None:
    db = SessionLocal()
    doc = db.get(Document, document_id)
    saved = rejected = duplicates = 0
    t = tracing.Trace("evidence", doc)
    try:
        tracing.text_step(t, doc.pages)
        limit = config.gemini_settings()["max_pages"]
        relevant = [p for p in doc.pages if p.relevance > 0]
        chosen = sorted(sorted(relevant, key=lambda p: -p.relevance)[:limit], key=lambda p: p.number)
        picked = {p.number for p in chosen}
        t.step("Choose the pages to send", f"{len(chosen)} of {len(doc.pages)} pages chosen (highest CKD/UACR "
               f"scores, at most {limit}).",
               stats=[["Pages in the PDF", len(doc.pages)], ["Mention CKD/UACR", len(relevant)],
                      ["Limit", f"{limit} (MAX_PAGES_PER_ANALYSIS)"], ["Chosen", len(chosen)]],
               table={"columns": ["PDF page", "CKD/UACR score", "Decision", "Why"],
                      "rows": [[p.number, p.relevance, "send" if p.number in picked else "skip",
                                "among the highest scores" if p.number in picked
                                else ("no CKD/UACR terms" if p.relevance == 0 else f"score lower than the top {limit}")]
                               for p in sorted(doc.pages, key=lambda p: (p.number not in picked, -p.relevance, p.number))]})
        if not chosen:
            doc.status, doc.message = "analysed", "No pages mention CKD/UACR terms; nothing sent to Gemini."
            db.commit()
            t.done(doc.message)
            return
        domains = {d.name.lower(): d for d in db.query(Domain).order_by(Domain.id)}
        seen = {(e.page_number, pdf.normalise(e.quote))
                for e in db.query(Evidence).filter(Evidence.document_id == doc.id)}
        chunks = list(_chunks(chosen))
        t.step("Cut the pages into parts", (f"{len(chunks)} parts" if len(chunks) != 1 else "1 part")
               + f" of at most {CHUNK_CHARS:,} characters; each part is one request to Gemini.",
               stats=[["Parts", len(chunks)], ["Pages", len(chosen)], ["Part size", f"at most {CHUNK_CHARS:,} characters"]],
               table={"columns": ["Part", "Pages", "Characters"],
                      "rows": [[i, ", ".join(str(pg.number) for pg, _ in chunk), f"{sum(len(b) for _, b in chunk):,}"]
                               for i, chunk in enumerate(chunks, 1)]})
        t.save()
        for i, chunk in enumerate(chunks, 1):
            if document_id in _stop:
                raise _Stopped(i - 1, len(chunks))
            doc.message = f"Analysing part {i} of {len(chunks)}..."
            db.commit()
            prompt = (
                "Extract passages relevant to CKD or UACR screening, testing, awareness, access, cost, "
                "workforce, referral, follow-up or government support.\n"
                "For each: page = the number of the <page> it is on; quote = text copied EXACTLY, "
                "character for character, from that page (one or two sentences, 20-400 characters, "
                "no ellipses); summary = one plain sentence; domain = one of: "
                + ", ".join(d.name for d in domains.values())
                + f"\n\nDocument: {doc.title}\n" + "".join(block for _, block in chunk)
            )
            document_part = "".join(block for _, block in chunk)
            ask = t.start(f"Part {i} of {len(chunks)}: ask Gemini for passages",
                          f"Pages {', '.join(str(pg.number) for pg, _ in chunk)}. Waiting for Gemini…")
            t.save()
            gemini.reset_last_call()
            try:
                result = gemini.generate(prompt, gemini.EvidenceList)
            except Exception as e:
                tracing.gemini_step(t, ask, error=str(e))
                raise
            tracing.gemini_step(t, ask, items=len(result.items))
            pages = {p.number: p for p, _ in chunk}
            rows = []
            for item in result.items:
                page = pages.get(item.page)
                domain = domains.get(item.domain.strip().lower())
                if not page or not domain or not pdf.quote_on_page(item.quote, page.text):
                    rejected += 1
                    rows.append([item.page, tracing._short(item.quote, 200), item.domain, "rejected",
                                 f"page {item.page} not in this part" if not page else f"unknown domain" if not domain
                                 else f"quote not found on page {item.page}"])
                    continue
                key = (page.number, pdf.normalise(item.quote))
                if key in seen:
                    duplicates += 1
                    rows.append([item.page, tracing._short(item.quote, 200), item.domain, "skipped", "already saved before"])
                    continue
                rows.append([item.page, tracing._short(item.quote, 200), item.domain, "kept", "quote verified on the page"])
                seen.add(key)
                db.add(Evidence(document_id=doc.id, domain_id=domain.id, page_number=page.number,
                                printed_page=page.printed_label or "",
                                quote=item.quote.strip(), summary=item.summary.strip()))
                saved += 1
            db.commit()
            step = t.steps[ask]
            step["summary"] = (f"Pages {', '.join(str(pg.number) for pg, _ in chunk)}: {len(result.items)} passages "
                               f"returned, {sum(r[3] == 'kept' for r in rows)} kept.")
            step["texts"] = tracing.prompt_texts(prompt, document_part)[1:] + step.get("texts", [])
            step["table"] = {"columns": ["Page", "Quote", "Domain", "Result", "Why"], "rows": rows, "layout": "list"}
            t.save()
        skipped = len(relevant) - len(chosen)
        doc.status = "analysed"
        doc.message = (f"{saved} verified evidence items saved"
                       + (f", {duplicates} already saved before" if duplicates else "")
                       + f"; {rejected} rejected (quote not found on the cited page). {len(chosen)} pages analysed"
                       + (f", {skipped} lower-ranked pages skipped (MAX_PAGES_PER_ANALYSIS)." if skipped else "."))
        db.commit()
        t.step("Save", doc.message, stats=[["Passages saved", saved], ["Already saved", duplicates], ["Rejected", rejected]])
        t.done(doc.message, saved=saved, rejected=rejected)
    except _Stopped as e:
        done, total = e.args
        doc.status = "analysed" if saved or duplicates else "extracted"
        doc.message = f"Stopped by you after {done} of {total} parts; {saved} verified evidence items saved."
        db.commit()
        t.fail(doc.message, status="stopped")
    except Exception as e:
        db.rollback()
        doc = db.get(Document, document_id)
        doc.status, doc.message = "error", f"{e} ({saved} items saved before the error)"
        db.commit()
        t.fail(doc.message)
    finally:
        db.commit()
        db.close()


def _evidence_sample(db: DB, per_domain: int, domain_id: int | None = None) -> list[Evidence]:
    query = db.query(Domain)
    if domain_id:
        query = query.filter(Domain.id == domain_id)
    out = []
    for domain in query:
        out += db.query(Evidence).filter(Evidence.domain_id == domain.id) \
            .order_by(Evidence.id.desc()).limit(per_domain).all()
    return out


def suggest_variables(db: DB) -> int:
    evidence = _evidence_sample(db, per_domain=12)
    if not evidence:
        raise gemini.GeminiError("No evidence yet. Upload and analyse a document first.")
    domains = {d.name.lower(): d for d in db.query(Domain)}
    existing = {v.name.lower() for v in db.query(Variable)}
    prompt = (
        "Suggest measurable research variables for a System Dynamics model of CKD screening, based on "
        "the evidence below. name = Pascal_Snake_Case such as UACR_Test_Availability. definition = what "
        "it means. measurement = how Yes/No survey answers quantify it (numerator and denominator). "
        f"domain = one of: {', '.join(d.name for d in domains.values())}. At most 2 per domain; only "
        f"domains the evidence supports. Do not repeat these: {', '.join(existing) or 'none'}. "
        "For every suggested variable, include evidence_ids containing only the IDs of passages below "
        "that directly support its definition. Do not invent IDs; return an empty list if none support it.\n\n"
        + "\n".join(f"EVIDENCE_ID={e.id} | DOMAIN={e.domain.name} | DOCUMENT={e.document.title} | PAGE={e.page_number} | QUOTE={e.quote}" for e in evidence)
    )
    added = 0
    for item in gemini.generate(prompt, gemini.VariableList).items:
        name = item.name.strip().replace(" ", "_")[:120]
        domain = domains.get(item.domain.strip().lower())
        if not name or not domain or name.lower() in existing:
            continue
        existing.add(name.lower())
        valid_evidence_ids = [e.id for e in evidence if e.id in item.evidence_ids and e.domain_id == domain.id]
        db.add(Variable(name=name, definition=item.definition, measurement=item.measurement,
                        domain_id=domain.id, status="suggested", origin="ai", evidence_ids=valid_evidence_ids))
        added += 1
    db.commit()
    return added


def generate_questions(db: DB, variables: list[Variable], group: str, per_variable: int) -> dict:
    blocks, allowed = [], {}
    for v in variables:
        evidence = [e for e in db.query(Evidence).filter(Evidence.id.in_(v.evidence_ids or []),
                                                         Evidence.domain_id == v.domain_id)
                    if e.document.canonical_status != "superseded"] if v.evidence_ids else []
        if not evidence:
            continue
        allowed[v.id] = {e.id for e in evidence}
        blocks.append(f"VARIABLE {v.id}: {v.name} - {v.definition}\nEvidence linked to this variable (use only these citations):\n"
                      + "\n".join(f"  EVIDENCE {e.id}: {e.quote}" for e in evidence))
    skipped = [v.name for v in variables if v.id not in allowed]
    if not blocks:
        raise gemini.GeminiError("The selected variables have no linked source evidence from a current document "
                                 "edition. Open Variables, link relevant evidence to each variable, approve it, "
                                 "and try again.")
    existing = [q.text for q in db.query(Question).filter(
        Question.respondent_group == group, Question.status != "rejected")]
    prompt = (
        f"Write up to {per_variable} survey questions for each variable, for this respondent group: "
        f"{config.RESPONDENT_GROUPS[group]}. Each question must cite one evidence_id listed under its "
        "variable that genuinely supports asking it. purpose = what the answer measures. If the "
        f"group cannot reasonably answer about a variable, write none.\n{QUESTION_RULES}\n"
        f"Do not duplicate: {existing[-80:]}\n\n" + "\n\n".join(blocks)
    )
    seen = {t.strip().lower() for t in existing}
    added = rejected = 0
    for item in gemini.generate(prompt, gemini.QuestionList).items:
        text = item.text.strip()
        if item.evidence_id not in allowed.get(item.variable_id, set()) or not text or text.lower() in seen:
            rejected += 1
            continue
        seen.add(text.lower())
        db.add(Question(text=text, purpose=item.purpose.strip(), respondent_group=group,
                        variable_id=item.variable_id, evidence_id=item.evidence_id, origin="ai",
                        reverse_scored=item.favourable_answer == "no",
                        allow_na=item.allow_not_applicable))
        added += 1
    db.commit()
    return {"added": added, "rejected": rejected, "variables_without_evidence": skipped}


def generate_patient_questionnaire(db: DB, doc: Document, language: str = "en", fresh: bool = False) -> dict:
    """Generate patient-facing draft questions grounded in one uploaded document.

    Every step is recorded (Processing steps), and every suggestion Gemini made is stored, kept or rejected
    (Generation history). fresh=True asks Gemini for new suggestions instead of reusing the saved answer.
    """
    t = tracing.Trace("questionnaire", doc, language=language)
    bank: list[dict] = []
    try:
        if fresh:
            with gemini.fresh_suggestions():
                result = _generate_patient_questionnaire(db, doc, language, t, bank, fresh)
        else:
            result = _generate_patient_questionnaire(db, doc, language, t, bank, fresh)
    except gemini.GeminiError as e:
        db.rollback()
        t.fail(str(e))
        _store_suggestions(t, doc, language, fresh, bank, saved=False)
        raise
    except Exception as e:
        db.rollback()
        t.fail(f"Unexpected error: {type(e).__name__}: {e}")
        raise
    t.done(result["message"], questionnaire_id=result["questionnaire_id"], question_ids=result["question_ids"],
           added=result["added"], rejected=result["rejected"])
    _store_suggestions(t, doc, language, fresh, bank, saved=True)
    return {**result, "run_id": t.id}


def _store_suggestions(t, doc: Document, language: str, fresh: bool, bank: list[dict], saved: bool) -> None:
    """Keep every suggestion of this run for the Generation history page (its own session, after the main work)."""
    if not bank:
        return
    try:
        with SessionLocal() as s:
            for i, item in enumerate(bank, 1):
                if not saved and item["outcome"] != "rejected":  # the run failed: nothing was saved after all
                    item = {**item, "outcome": "rejected", "question_id": None,
                            "reason": "not saved: " + item["reason"]}
                s.add(GeneratedQuestion(run_id=t.id, document_id=doc.id, document_title=doc.title[:300],
                                        language=language, fresh=fresh, position=i, **item))
            s.commit()
    except Exception:
        pass  # never fail a generation because of the history


def _generate_patient_questionnaire(db: DB, doc: Document, language: str, t: tracing.Trace,
                                    bank: list[dict], fresh: bool = False) -> dict:
    tracing.text_step(t, doc.pages)
    if not config.gemini_settings()["api_key"]:
        raise gemini.GeminiError("No Gemini API key. Add GEMINI_API_KEY to backend/.env first.")
    if not any(p.text.strip() for p in doc.pages):
        raise gemini.GeminiError("This document has no readable text. Run OCR and upload the searchable PDF.")
    # Only pages that mention CKD or UACR terms are sent, so Gemini never sees chapters on other diseases.
    # Scored now rather than at upload, so documents uploaded before a keyword was added benefit too.
    scores = {p.number: pdf.relevance(p.text) for p in doc.pages}
    relevant = [p for p in doc.pages if scores[p.number] > 0]
    if not relevant:
        raise gemini.GeminiError("No page of this document mentions CKD, kidney disease or UACR, so there is "
                                 "nothing to base CKD/UACR patient questions on.")
    limit = min(max(config.gemini_settings()["max_pages"], 1), 30)
    chosen = sorted(sorted(relevant, key=lambda p: scores[p.number], reverse=True)[:limit], key=lambda p: p.number)
    picked = {p.number for p in chosen}
    t.step("Choose the pages to send", f"{len(chosen)} of {len(doc.pages)} pages chosen: the highest-scoring pages "
           f"that mention CKD/UACR (at most {limit}).",
           stats=[["Pages in the PDF", len(doc.pages)], ["Mention CKD/UACR", len(relevant)],
                  ["Limit", f"{limit} pages (MAX_PAGES_PER_ANALYSIS, at most 30)"], ["Chosen", len(chosen)]],
           table={"columns": ["PDF page", "CKD/UACR score", "Decision", "Why"],
                  "rows": [[p.number, scores[p.number], "send" if p.number in picked else "skip",
                            "among the highest scores" if p.number in picked
                            else ("no CKD/UACR terms" if scores[p.number] == 0 else f"score lower than the top {limit}")]
                           for p in sorted(doc.pages, key=lambda p: (p.number not in picked, -scores[p.number], p.number))]})
    domains = db.query(Domain).order_by(Domain.id).all()  # fixed order keeps the prompt identical
    domain_names = [d.name for d in domains]
    if not domains:
        raise gemini.GeminiError("No research domains are configured.")
    # Keep the prompt bounded while preserving page labels for exact source verification.
    page_blocks = []
    total = 0
    chunk_rows = []
    for page in chosen:
        block = f"\n[PAGE {page.number}]\n{page.text[:6500]}\n"
        if total + len(block) > 85000:
            chunk_rows.append([page.number, f"{len(page.text):,}", "0", "not sent: the 85,000-character budget was full"])
            continue
        page_blocks.append(block)
        total += len(block)
        chunk_rows.append([page.number, f"{len(page.text):,}", f"{min(len(page.text), 6500):,}",
                           "cut to the first 6,500 characters" if len(page.text) > 6500 else "whole page"])
    sent = len(page_blocks)
    t.step("Prepare the page text", f"{sent} pages put into one request, {total:,} characters, each labelled "
           "[PAGE n] so Gemini can cite the page.",
           stats=[["Pages sent", sent], ["Characters", f"{total:,} of 85,000 allowed"],
                  ["Per page", "at most 6,500 characters"], ["Requests", 1]],
           table={"columns": ["PDF page", "Characters on page", "Characters sent", "Note"], "rows": chunk_rows},
           texts=[{"label": f"Page text as sent ({total:,} characters)", "text": "".join(page_blocks)}])
    prompt = (
        "Create a draft questionnaire for adult CKD patients interviewed in the field in India, using ONLY the "
        "source document below. It is for research data collection about CKD detection through UACR "
        "(urine albumin-creatinine ratio) screening. It is NOT for diagnosis, "
        "triage, treatment advice or testing medical knowledge.\n\n"
        "TOPIC (strict): every question must be about chronic kidney disease or UACR testing. Prefer UACR. "
        "Follow the patient's path through the screening cascade where the document supports it:\n"
        "  awareness of CKD and of the urine albumin (UACR) test -> being offered or advised a test -> getting "
        "tested (where, how often) -> receiving and understanding the result -> referral -> follow-up and "
        "repeat testing; plus delays between these steps, costs paid, and barriers (distance, cost, availability).\n"
        "Do NOT ask about other diseases or programmes (diabetes care, hypertension control, cancer, tobacco, "
        "mental health...) unless the question is about kidney screening for that patient.\n\n"
        "For number questions, state the unit and period in the question (e.g. 'in the last 12 months', "
        "'in months', 'in rupees').\n\n"
        "STRICT RELEVANCE RULES:\n"
        "- Every question must be directly supported by the supplied document and relevant to the "
        "patient's own experience, history, access, care or understanding.\n"
        "- Do not ask patients to judge government policy, clinical quality, laboratory procedures, "
        "or facts they cannot reasonably know.\n"
        "- Do not invent symptoms, risk factors, tests, thresholds, schemes, services or benefits.\n"
        "- If the document does not support a patient-answerable question, return no item for it.\n"
        "- Use simple, respectful, neutral language; one idea per question; avoid leading wording.\n"
        "- Do not request names, phone numbers, addresses, Aadhaar numbers or other identifiers.\n"
        "- response_type: yes_no for yes/no questions (preferred); number only for a count or time; "
        "single_choice when the patient picks one of several named answers (e.g. where they were tested), "
        "with 2-8 short options that cover the realistic answers; scale for agreement or frequency, with "
        "3-7 ordered point labels from lowest to highest. options must be empty for yes_no and number.\n"
        "- Each item must include an exact verbatim quote (at least 20 characters) from the stated page. "
        "Do not paraphrase the quote.\n"
        "- domain must be exactly one of these existing research domains: " + ", ".join(domain_names) + "\n"
        "- variable_name should be a short unique Pascal_Snake_Case measurement name; variable_definition "
        "explains what it captures; measurement describes how the answer is recorded.\n"
        "- Generate at most 15 strong, non-duplicative questions. Fewer is better than irrelevant questions.\n\n"
        f"DOCUMENT TITLE: {doc.title}\nSOURCE TEXT WITH PAGE NUMBERS:\n" + "".join(page_blocks)
    )
    local = language != "en"
    if local:
        prompt += language_instructions(language)
    document_part = "".join(page_blocks)
    t.step("Build the prompt", "Instructions (topic, rules, answer types"
           + (f", write in {i18n.LANGUAGES[language][0]}" if local else "") + ") followed by the page text.",
           stats=[*tracing.prompt_stats(prompt, document_part), ["Language", i18n.label(language)]],
           texts=tracing.prompt_texts(prompt, document_part))
    ask = t.start("Ask Gemini", "Asked for new suggestions (a saved answer is not reused). Waiting for Gemini…"
                  if fresh else "Waiting for Gemini's answer…")
    t.save()
    gemini.reset_last_call()
    # English uses the original prompt and schema, so earlier cached English answers still match.
    try:
        result = gemini.generate(prompt, gemini.PatientQuestionnaireDraftLocal if local else gemini.PatientQuestionnaireDraft)
    except gemini.GeminiError as e:
        tracing.gemini_step(t, ask, error=str(e))
        raise
    tracing.gemini_step(t, ask, items=len(result.items))
    checks = []

    def verdict(item, outcome: str, why: str, question_id: int | None = None) -> None:
        kinds = {"yes_no": "Yes/No", "number": "Number", "single_choice": "Multiple choice", "scale": "Rating scale"}
        checks.append([len(checks) + 1, item.text.strip(), item.page, kinds.get(item.response_type, item.response_type),
                       outcome, why])
        bank.append({"text": item.text.strip()[:4000], "text_en": (getattr(item, "english_meaning", "") or "").strip()[:4000],
                     "response_type": item.response_type, "options": list(item.options or []),
                     "allow_dont_know": item.allow_dont_know, "allow_na": item.allow_na, "page": item.page,
                     "quote": item.quote.strip()[:4000], "variable_name": item.variable_name.strip()[:120],
                     "variable_definition": item.variable_definition.strip()[:4000],
                     "measurement": item.measurement.strip()[:4000], "domain": item.domain.strip()[:120],
                     "purpose": item.purpose.strip()[:4000], "outcome": outcome, "reason": why,
                     "question_id": question_id})
    existing_vars = {v.name.lower(): v for v in db.query(Variable).all()}
    existing_questions: dict[str, Question] = {}
    for q in db.query(Question).order_by(Question.id):
        existing_questions.setdefault(q.text.strip().lower(), q)
    existing_evidence = {(e.page_number, pdf.normalise(e.quote)): e
                         for e in db.query(Evidence).filter(Evidence.document_id == doc.id).order_by(Evidence.id)}
    domain_map = {d.name.strip().lower(): d for d in domains}
    added_ids = []
    reused = 0
    rejected = 0
    new_variables = 0
    for extra in result.items[15:]:  # kept in the history, never silently dropped
        verdict(extra, "rejected", "over the limit of 15 questions per generation")
        rejected += 1
    for item in result.items[:15]:
        page = next((p for p in chosen if p.number == item.page), None)
        domain = domain_map.get(item.domain.strip().lower())
        question_text = item.text.strip()
        quote = item.quote.strip()
        if not page or not domain or not pdf.quote_on_page(quote, page.text) or len(question_text) < 8:
            rejected += 1
            verdict(item, "rejected", f"page {item.page} was not sent" if not page
                    else f"unknown domain “{item.domain}”" if not domain
                    else f"quote not found on page {item.page}" if not pdf.quote_on_page(quote, page.text)
                    else "question too short")
            continue
        english_meaning = (getattr(item, "english_meaning", "") or "").strip()
        # Written in the language asked for (question and every option), with an English meaning to review.
        if local and (not english_meaning or not i18n.in_language(question_text, language)
                      or not all(i18n.in_language(o, language) for o in item.options if o.strip())):
            rejected += 1
            verdict(item, "rejected", "no English meaning" if not english_meaning
                    else f"not written in {i18n.LANGUAGES[language][0]}" if not i18n.in_language(question_text, language)
                    else f"an answer option is not in {i18n.LANGUAGES[language][0]}")
            continue
        # Running the same document again gives the same questions. Reuse the ones already saved
        # (and the researcher's edits to them) instead of discarding them as duplicates.
        earlier = existing_questions.get(question_text.lower())
        if earlier is not None:
            same_doc = earlier.evidence is not None and earlier.evidence.document_id == doc.id
            if (not same_doc or earlier.status == "rejected" or earlier.respondent_group != "ckd_patient"
                    or earlier.language != language or earlier.id in added_ids):
                rejected += 1
                verdict(item, "rejected", f"duplicate of {earlier.code}" + (
                    " (from another document)" if not same_doc else " (which you rejected)" if earlier.status == "rejected"
                    else " (already in this run)" if earlier.id in added_ids else ""))
            else:
                added_ids.append(earlier.id)
                reused += 1
                verdict(item, "reused", f"same as {earlier.code} from an earlier run (kept with your edits)", earlier.id)
            continue
        try:
            options = answers.clean_options(item.response_type, item.options)
        except ValueError as e:
            rejected += 1
            verdict(item, "rejected", f"answer options: {e}")
            continue
        # Off-topic guard: the quote or the question itself must mention CKD/UACR terms.
        if pdf.relevance(f"{quote} {question_text} {english_meaning}") == 0:
            rejected += 1
            verdict(item, "rejected", "off topic: no CKD/UACR term in the quote or question")
            continue
        name = re.sub(r"[^A-Za-z0-9_]+", "_", item.variable_name.strip()).strip("_")[:120]
        if len(name) < 2:
            rejected += 1
            verdict(item, "rejected", "unusable variable name")
            continue
        variable = existing_vars.get(name.lower())
        if variable and variable.domain_id != domain.id:
            rejected += 1
            verdict(item, "rejected", f"variable {name} already exists in another domain")
            continue
        if not variable:
            # AI-created variables wait for researcher review, like every other suggestion.
            variable = Variable(name=name, definition=item.variable_definition.strip()[:4000],
                                measurement=item.measurement.strip()[:4000], domain_id=domain.id,
                                status="suggested", origin="ai")
            db.add(variable)
            db.flush()
            existing_vars[name.lower()] = variable
            new_variables += 1
        evidence = existing_evidence.get((page.number, pdf.normalise(quote)))
        if evidence is None or evidence.domain_id != domain.id:
            evidence = Evidence(document_id=doc.id, domain_id=domain.id, page_number=page.number,
                                printed_page=page.printed_label or "",
                                quote=quote, summary=item.purpose.strip()[:2000])
            db.add(evidence)
            db.flush()
            existing_evidence[(page.number, pdf.normalise(quote))] = evidence
        variable.evidence_ids = list(dict.fromkeys([*(variable.evidence_ids or []), evidence.id]))
        question = Question(text=question_text, response_type=item.response_type, options=options,
                            allow_dont_know=item.allow_dont_know, allow_na=item.allow_na,
                            respondent_group="ckd_patient", language=language, text_en=english_meaning[:4000],
                            purpose=item.purpose.strip()[:2000],
                            variable_id=variable.id, evidence_id=evidence.id, status="draft", origin="ai")
        db.add(question)
        db.flush()
        added_ids.append(question.id)
        existing_questions[question_text.lower()] = question
        verdict(item, "kept", f"quote verified on page {page.number}; saved as {question.code}"
                + ("" if variable.status == "approved" else f" (variable {variable.name} waits for approval)"), question.id)
    kept = sum(1 for c in checks if c[4] != "rejected")
    t.step("Check every suggestion", f"{kept} kept, {rejected} rejected. Each quote must appear word for word on "
           "the page it cites; the question must be on CKD/UACR" + (", in the chosen language" if local else "") + ".",
           stats=[["Suggestions", len(result.items)], ["Kept (new)", len(added_ids) - reused],
                  ["Kept (same as earlier run)", reused], ["Rejected", rejected]],
           table={"columns": ["#", "Question", "Page", "Type", "Result", "Why"], "rows": checks, "lang": language,
                  "layout": "list"})
    if not added_ids:
        db.rollback()
        raise gemini.GeminiError(
            "The document did not produce any verifiable, patient-relevant questions. "
            "Try a document that discusses patient screening, testing, care, access or follow-up. "
            f"{rejected} suggested items were rejected because their source quote or relevance could not be verified."
        )
    title = (result.title or f"Patient questionnaire - {doc.title}").strip()[:200]
    # Same document, same questions: open the questionnaire made last time instead of a duplicate.
    same = next((qn for qn in db.query(Questionnaire).filter(Questionnaire.respondent_group == "ckd_patient",
                                                              Questionnaire.language == language)
                 .order_by(Questionnaire.id.desc()) if list(qn.question_ids or []) == added_ids), None)
    if same is not None:
        db.commit()
        questionnaire, message = same, ("This document was already turned into this questionnaire; the same "
                                        f"{len(added_ids)} questions were generated again, so the existing one is shown.")
    else:
        consent = (getattr(result, "consent_text", "") or "").strip()
        if not (local and len(consent) >= 20 and i18n.in_language(consent, language)):
            consent = config.DEFAULT_CONSENT
        questionnaire = Questionnaire(title=title, respondent_group="ckd_patient", language=language,
                                      consent_text=consent[:4000], question_ids=added_ids)
        db.add(questionnaire)
        db.commit()
        message = ("Draft created. Approve the new variables (Variables page), then review every question, "
                   "check its source page, and approve it before publishing.")
    t.step("Save", message, stats=[["Questionnaire", questionnaire.title], ["Questions", len(added_ids)],
                                   ["New variables (to approve)", new_variables]])
    return {"questionnaire_id": questionnaire.id, "title": questionnaire.title,
            "added": len(added_ids), "new_questions": len(added_ids) - reused, "reused": reused,
            "rejected": rejected, "question_ids": added_ids, "new_variables": new_variables,
            "existing_questionnaire": same is not None, "message": message,
            "language": language, "language_label": i18n.label(language)}


def language_instructions(language: str) -> str:
    """Extra prompt rules for a questionnaire written directly in an Indian language (not translated)."""
    name, native, script = i18n.LANGUAGES[language]
    return (
        f"\n\nOUTPUT LANGUAGE: {name} ({native}).\n"
        f"- Write the title, every question `text` and every answer option directly in {name}, in the {script} "
        f"script, the way a {name}-speaking health worker would ask a patient face to face in a village or "
        "clinic: everyday spoken words, short sentences, respectful form of address. Compose each question in "
        f"{name} from the source; do not write it in English first and do not translate word for word.\n"
        "- Medical short forms (UACR, CKD, mg/g) may stay in Latin letters; the first time UACR appears, add a "
        f"short plain {name} explanation (a urine test for protein that shows kidney damage).\n"
        "- Keep `quote` EXACTLY as it is written in the source document, in the document's own language. It is "
        "checked letter by letter against the page.\n"
        "- Write variable_name, variable_definition, measurement, purpose and domain in English.\n"
        "- `english_meaning`: a faithful English rendering of the question and, for single_choice and scale, of "
        "its options in order (\"Question ... Options: 1) ... 2) ...\"), so a researcher who does not read "
        f"{name} can review it. It is never shown to the patient.\n"
        f"- `consent_text`: a short consent statement in {name} saying that the study is about kidney disease "
        "screening, taking part is voluntary, the person may skip or stop at any time without any effect on "
        "their care, their name, phone number and address will not be recorded, and asking whether they agree "
        "to take part.\n"
    )


def regenerate_question(db: DB, q: Question) -> None:
    if not q.evidence:
        raise gemini.GeminiError("This question has no document evidence; edit it by hand instead.")
    prompt = (
        "Rewrite this survey question so that it is clearer, measuring the same variable and supported "
        f"by the same evidence. Return exactly one item with variable_id={q.variable_id} and "
        f"evidence_id={q.evidence_id}.\nRespondent group: {config.RESPONDENT_GROUPS[q.respondent_group]}\n"
        f"Variable: {q.variable.name} - {q.variable.definition}\nEvidence: {q.evidence.quote}\n"
        f"Current question: {q.text}\n{QUESTION_RULES}"
    )
    local = (q.language or "en") != "en"
    if local:
        name, native, script = i18n.LANGUAGES[q.language]
        prompt += (f"\nWrite the new question `text` directly in {name} ({native}, {script} script), in everyday "
                   f"spoken {name} a patient would understand; do not translate from English word for word. Short "
                   "forms such as UACR may stay in Latin letters. Write purpose in English. In `english_meaning` give "
                   "a faithful English rendering of the new question for the researcher.")
    items = gemini.generate(prompt, gemini.QuestionListLocal if local else gemini.QuestionList).items
    if not items or not items[0].text.strip():
        raise gemini.GeminiError("Gemini did not return a replacement. Try again.")
    item = items[0]
    if local and not i18n.in_language(item.text, q.language):
        raise gemini.GeminiError(f"Gemini did not write the question in {i18n.LANGUAGES[q.language][0]}. Try again.")
    q.text, q.purpose = item.text.strip(), item.purpose.strip()
    if local:
        q.text_en = (item.english_meaning or "").strip()[:4000]
    q.reverse_scored, q.allow_na = item.favourable_answer == "no", item.allow_not_applicable
    q.status, q.origin = "draft", "ai"
    db.commit()
