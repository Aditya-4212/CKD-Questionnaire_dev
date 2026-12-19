"""A printable PDF of a published questionnaire version (the blank form, no responses).

Questionnaires in Telugu, Hindi, Kannada, Odia, Tamil, Bengali or Nepali are printed in that language,
with the form's own headings in it too. PyMuPDF ships Noto fonts for these scripts and shapes them
(conjuncts and vowel signs), so no extra font files are needed."""
import io
from html import escape

import pymupdf

from .. import config, i18n

CSS = """
* { font-family: sans-serif; }
body { font-size: 10.5pt; color: #1e293b; }
h1 { font-size: 16pt; margin: 0 0 2pt 0; color: #0f172a; }
.meta { font-size: 9pt; color: #475569; margin: 0 0 8pt 0; }
h2 { font-size: 11.5pt; margin: 12pt 0 4pt 0; color: #1e3a8a; }
.consent { font-size: 9.5pt; margin: 0 0 4pt 0; }
.line { margin: 3pt 0; }
.q { margin: 9pt 0 0 0; }
.qtext { font-weight: bold; margin: 0 0 3pt 0; }
.code { font-size: 8pt; color: #64748b; font-weight: normal; }
.opt { margin: 1pt 0 1pt 14pt; }
.extra { margin: 1pt 0 1pt 14pt; color: #475569; }
.box { margin: 2pt 0 0 14pt; }
.note { font-size: 8.5pt; color: #92400e; margin: 0 0 6pt 0; }
"""

BOX = "&#9744;"  # empty ballot box


def _question_html(n: int, q: dict, w: dict) -> str:
    rtype = q.get("response_type", "yes_no")
    options = q.get("options") or []
    parts = [f'<div class="q"><p class="qtext">{n}. {escape(q.get("text", ""))} '
             f'<span class="code">({escape(str(q.get("code") or ""))})</span></p>']
    if rtype == "yes_no":
        parts += [f'<p class="opt">{BOX} {escape(w["yes"])}</p>', f'<p class="opt">{BOX} {escape(w["no"])}</p>']
    elif rtype == "number":
        parts.append(f'<p class="box">{escape(w["answer"])}: ______________________</p>')
    elif rtype in ("single_choice", "scale"):
        for i, label in enumerate(options):
            text = f"{i + 1} · {label}" if rtype == "scale" else label
            parts.append(f'<p class="opt">{BOX} {escape(str(text))}</p>')
    if q.get("allow_dont_know"):
        parts.append(f'<p class="extra">{BOX} {escape(w["dont_know"])}</p>')
    if q.get("allow_na"):
        parts.append(f'<p class="extra">{BOX} {escape(w["na"])}</p>')
    parts.append("</div>")
    return "".join(parts)


def form_html(version) -> str:
    group = config.RESPONDENT_GROUPS.get(version.respondent_group, version.respondent_group)
    published = version.published_at.strftime("%d %b %Y") if version.published_at else ""
    language = version.language or "en"
    w = i18n.ui(language)
    stage = ("Draft (not published yet)" if getattr(version, "draft", False)
             else f"Version {version.number} · Published {published} · Approved by {escape(version.approved_by)}")
    body = [
        f"<h1>{escape(version.title)}</h1>",
        f'<p class="meta">{stage} · For: {escape(group)} · Language: {escape(i18n.label(language))}'
        f" · {len(version.questions)} questions</p>",
    ]
    if not version.reviewed:
        body.append('<p class="note">Note: this version was published without full review of every question.</p>')
    body += [
        f"<h2>{escape(w['respondent_details'])}</h2>",
        f'<p class="line">{escape(w["respondent_id"])}: ______________________ &#160;&#160; '
        f'{escape(w["date"])}: ____ / ____ / ________</p>',
        f'<p class="line">{escape(w["area_type"])}: ' + " &#160; ".join(
            f"{BOX} {escape(w['area_not_recorded'] if s == 'not_recorded' else w[s])}" for s in config.SETTINGS) + "</p>",
        f'<p class="line">{escape(w["interviewer"])}: ______________________</p>',
        f"<h2>{escape(w['consent'])}</h2>",
    ]
    body += [f'<p class="consent">{escape(para)}</p>' for para in version.consent_text.split("\n") if para.strip()]
    body += [f'<p class="line">{BOX} {escape(w["agree_short"])} &#160;&#160; {BOX} {escape(w["not_agree"])}</p>',
             f'<p class="line">{escape(w["signature"])}: ______________________</p>',
             f"<h2>{escape(w['questions'])}</h2>"]
    body += [_question_html(i, q, w) for i, q in enumerate(version.questions, start=1)]
    return f'<html lang="{language}"><body>' + "".join(body) + "</body></html>"


def label_of(version) -> str:
    return "draft" if getattr(version, "draft", False) else f"v{version.number}"


def form_pdf_bytes(version) -> bytes:
    """Render the blank form (a published version, or a draft) as A4 pages, with page numbers."""
    story = pymupdf.Story(html=form_html(version), user_css=CSS)
    page_rect = pymupdf.paper_rect("a4")
    where = page_rect + (50, 50, -50, -60)
    stream = io.BytesIO()
    writer = pymupdf.DocumentWriter(stream)
    more = True
    while more:
        device = writer.begin_page(page_rect)
        more, _ = story.place(where)
        story.draw(device)
        writer.end_page()
    writer.close()
    buffer = pymupdf.open("pdf", stream.getvalue())
    total = buffer.page_count
    for i, page in enumerate(buffer, start=1):
        # The title may be in an Indian script, which insert_text's built-in font cannot draw.
        page.insert_htmlbox(pymupdf.Rect(50, page_rect.height - 40, page_rect.width - 130, page_rect.height - 24),
                            f"{escape(version.title)} · {label_of(version)}",
                            css="* {font-family: sans-serif; font-size: 8pt; color: #66727f;}")
        label = f"Page {i} of {total}"
        page.insert_text((page_rect.width - 50 - pymupdf.get_text_length(label, fontsize=8),
                          page_rect.height - 30), label, fontsize=8, color=(0.4, 0.45, 0.5))
    buffer.set_metadata({"title": f"{version.title} {label_of(version)}", "creator": "Research Questionnaires"})
    data = buffer.tobytes(garbage=3, deflate=True)
    buffer.close()
    return data
