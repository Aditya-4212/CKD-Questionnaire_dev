"""The blank questionnaire form as a Word (.docx) file, so it can be edited, translated or printed locally.

Same content as the PDF form (services/form_pdf.py): respondent details, consent, then each question with tick boxes
in the questionnaire's own language. Word uses the computer's fonts for Indian scripts (installed with Windows).
"""
import io

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor

from .. import config, i18n
from .form_pdf import label_of

BOX = "☐"


def form_docx_bytes(version) -> bytes:
    language = version.language or "en"
    w = i18n.ui(language)
    group = config.RESPONDENT_GROUPS.get(version.respondent_group, version.respondent_group)
    d = docx.Document()
    style = d.styles["Normal"]
    style.font.name, style.font.size = "Calibri", Pt(11)
    d.add_heading(version.title, level=1)
    if getattr(version, "draft", False):
        stage = "Draft (not published yet)"
    else:
        stage = (f"Version {version.number} · Published {version.published_at:%d %b %Y} · "
                 f"Approved by {version.approved_by}")
    meta = d.add_paragraph(f"{stage} · For: {group} · Language: {i18n.label(language)} · "
                           f"{len(version.questions)} questions")
    meta.runs[0].font.size, meta.runs[0].font.color.rgb = Pt(9), RGBColor(0x55, 0x60, 0x6B)

    d.add_heading(w["respondent_details"], level=2)
    d.add_paragraph(f"{w['respondent_id']}: ______________________     {w['date']}: ____ / ____ / ________")
    areas = "   ".join(f"{BOX} {w['area_not_recorded'] if s == 'not_recorded' else w[s]}" for s in config.SETTINGS)
    d.add_paragraph(f"{w['area_type']}: {areas}")
    d.add_paragraph(f"{w['interviewer']}: ______________________")

    d.add_heading(w["consent"], level=2)
    for para in version.consent_text.split("\n"):
        if para.strip():
            d.add_paragraph(para.strip())
    d.add_paragraph(f"{BOX} {w['agree_short']}      {BOX} {w['not_agree']}")
    d.add_paragraph(f"{w['signature']}: ______________________")

    d.add_heading(w["questions"], level=2)
    for n, q in enumerate(version.questions, start=1):
        p = d.add_paragraph()
        p.paragraph_format.space_before, p.paragraph_format.keep_with_next = Pt(8), True
        p.add_run(f"{n}. {q['text']}").bold = True
        kind = q.get("response_type", "yes_no")
        choices = []
        if kind == "yes_no":
            choices = [w["yes"], w["no"]]
        elif kind in ("single_choice", "scale"):
            choices = [f"{i}. {o}" if kind == "scale" else o for i, o in enumerate(q.get("options") or [], start=1)]
        for c in choices:
            d.add_paragraph(f"{BOX} {c}").paragraph_format.left_indent = Pt(18)
        if kind == "number":
            d.add_paragraph(f"{w['answer']}: ______________________").paragraph_format.left_indent = Pt(18)
        extras = ([w["dont_know"]] if q.get("allow_dont_know") else []) + ([w["na"]] if q.get("allow_na") else [])
        if extras:
            line = d.add_paragraph("    ".join(f"{BOX} {e}" for e in extras))
            line.paragraph_format.left_indent = Pt(18)
            line.runs[0].font.color.rgb = RGBColor(0x55, 0x60, 0x6B)
    footer = d.sections[0].footer.paragraphs[0]
    footer.text = f"{version.title} · {label_of(version)}"
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()
