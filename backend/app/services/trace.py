"""Records what each pipeline run did, step by step, for the Processing steps page.

A run (upload, questionnaire generation or evidence extraction) is a list of steps. Each step has a title,
a status, a one-line summary and, optionally:
  stats  - a few key numbers: [[label, value], ...]
  table  - {"columns": [...], "rows": [[...], ...]}
  texts  - long texts shown folded (the prompt, Gemini's raw reply): [{"label", "text"}]

Recording never changes or breaks the work itself: every save is wrapped so a problem here is ignored.
Saves use their own database session, and happen only at moments when the main work holds no unsaved
changes (SQLite allows one writer at a time).
"""
import json
import time

from ..database import SessionLocal
from ..models import Run, now
from . import gemini, pdf

KEEP_RUNS = 300  # older runs are deleted when a new one starts
PREVIEW = 160


def _short(text: str, n: int = PREVIEW) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


class Trace:
    def __init__(self, kind: str, document=None, document_title: str = "", language: str = ""):
        self.kind = kind
        self.document_id = getattr(document, "id", None)
        self.document_title = getattr(document, "title", "") or document_title
        self.language = language
        self.steps: list[dict] = []
        self.status = "running"
        self.summary = ""
        self.result: dict = {}
        self.id: int | None = None
        self._clock: dict[int, float] = {}

    # ---- steps ----
    def start(self, title: str, summary: str = "", **parts) -> int:
        """Begin a step shown as running (e.g. waiting for Gemini). Returns its index for finish_step()."""
        self.steps.append({"title": title, "status": "running", "summary": summary, "ms": None, **parts})
        index = len(self.steps) - 1
        self._clock[index] = time.monotonic()
        return index

    def finish_step(self, index: int, status: str = "done", **parts) -> None:
        step = self.steps[index]
        step.update(parts, status=status)
        if index in self._clock:
            step["ms"] = int((time.monotonic() - self._clock.pop(index)) * 1000)

    def step(self, title: str, summary: str = "", status: str = "done", **parts) -> int:
        self.steps.append({"title": title, "status": status, "summary": summary, "ms": None, **parts})
        return len(self.steps) - 1

    # ---- run ----
    def done(self, summary: str = "", **result) -> None:
        self.status, self.summary = "done", summary
        self.result.update(result)
        self.save(final=True)

    def fail(self, error: str, status: str = "error") -> None:
        for step in self.steps:
            if step["status"] == "running":
                step["status"] = status
                step["summary"] = (step.get("summary") + " " if step.get("summary") else "") + error
        self.status, self.summary = status, error
        self.save(final=True)

    def save(self, final: bool = False) -> None:
        try:
            with SessionLocal() as s:
                run = s.get(Run, self.id) if self.id else None
                if run is None:
                    run = Run(kind=self.kind)
                    s.add(run)
                run.document_id, run.document_title = self.document_id, (self.document_title or "")[:300]
                run.language, run.status, run.summary = self.language, self.status, self.summary
                run.result = json.loads(json.dumps(self.result, default=str))
                run.steps = json.loads(json.dumps(self.steps, default=str))
                if final:
                    run.finished_at = now()
                s.commit()
                if self.id is None:
                    self.id = run.id
                    old = [r.id for r in s.query(Run.id).order_by(Run.id.desc()).offset(KEEP_RUNS)]
                    if old:
                        s.query(Run).filter(Run.id.in_(old)).delete(synchronize_session=False)
                        s.commit()
        except Exception:
            pass  # the record is a convenience; never fail the real work because of it


# ---- building blocks used by several kinds of run ----
def text_step(trace: Trace, pages, title: str = "Read the document's text") -> None:
    """One row per page: what text the PDF gave, the printed page number found, and the CKD/UACR terms on it."""
    rows, chars, empty = [], 0, 0
    for p in pages:
        text = p.text if hasattr(p, "text") else p[0]
        number = p.number if hasattr(p, "number") else p[2]
        label = (p.printed_label if hasattr(p, "printed_label") else p[1]) or ""
        n = len(text.strip())
        chars += n
        empty += n < 50
        hits = pdf.keyword_hits(text)
        rows.append([number, label or "–", f"{n:,}", pdf.relevance(text),
                     ", ".join(f"{k} ×{v}" for k, v in sorted(hits.items(), key=lambda kv: -kv[1])) or "–",
                     _short(text) or "(no text)"])
    trace.step(title, f"{len(rows)} pages, {chars:,} characters of text.",
               stats=[["Pages", len(rows)], ["Characters", f"{chars:,}"],
                      ["Pages with little or no text", empty],
                      ["Pages mentioning CKD/UACR", sum(1 for r in rows if r[3] > 0)]],
               table={"columns": ["PDF page", "Printed page", "Characters", "CKD/UACR score", "Terms found",
                                  "Start of the text"], "rows": rows,
                      "note": "Score = weighted count of CKD/UACR terms (UACR and albumin-creatinine count most). "
                              "Only pages scoring above 0 can be sent to Gemini."})


def gemini_step(trace: Trace, index: int, items: int | None = None, error: str = "") -> None:
    """Close a 'Ask Gemini' step with what the call did: model, cache, time, raw reply."""
    info = gemini.last_call() or {}
    stats = []
    if info:
        stats += [["Model", info.get("model", "?")],
                  ["Answer from", "saved answer (data/gemini_cache)" if info.get("cached") else "Gemini (fresh)"],
                  ["Waited", f"{info.get('seconds', 0)} s"]]
        if not info.get("cached"):
            stats.append(["Attempts", info.get("attempts", 1)])
        sampling = info.get("sampling") or {}
        stats.append(["Settings", f"temperature {sampling.get('temperature')}, seed {sampling.get('seed')}"])
    else:
        stats.append(["Answer from", "test stand-in (no Gemini call details)"])
    if items is not None:
        stats.append(["Items returned", items])
    texts = []
    raw = info.get("response_text") or ""
    if raw:
        try:
            raw = json.dumps(json.loads(raw), indent=2, ensure_ascii=False)
        except ValueError:
            pass
        texts.append({"label": f"Gemini's raw reply ({len(raw):,} characters)", "text": raw})
    if error:
        trace.finish_step(index, "error", summary=error, stats=stats, texts=texts)
    else:
        source = "a saved answer" if info.get("cached") else "Gemini"
        trace.finish_step(index, summary=f"{items} items came back from {source}.", stats=stats, texts=texts)


def prompt_texts(prompt: str, document_part: str) -> list[dict]:
    instructions = prompt.replace(document_part, "\n[… the page text shown in the previous step …]\n") \
        if document_part else prompt
    return [{"label": f"Instructions only ({len(instructions):,} characters)", "text": instructions},
            {"label": f"Full prompt exactly as sent ({len(prompt):,} characters)", "text": prompt}]


def prompt_stats(prompt: str, document_part: str) -> list:
    return [["Instructions", f"{len(prompt) - len(document_part):,} characters"],
            ["Document text", f"{len(document_part):,} characters"],
            ["Total", f"{len(prompt):,} characters"],
            ["About", f"{len(prompt) // 4:,} tokens"]]
