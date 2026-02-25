from __future__ import annotations

import json
import logging
import re
from io import BytesIO
from pathlib import Path

import anthropic
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageTemplate,
    Paragraph,
    Spacer,
)

from src.models import JobEvaluation, JobListing
from src.prompts import RESUME_TAILORING, RESUME_TWEAK

logger = logging.getLogger(__name__)

_CLIENT = None
TAILOR_MODEL = "claude-opus-4-20250514"


def _get_client() -> anthropic.AsyncAnthropic:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = anthropic.AsyncAnthropic(max_retries=5)
    return _CLIENT

MASTER_RESUME_PATH = Path(__file__).parent.parent / "master_resume.md"
OUTPUT_DIR = Path(__file__).parent.parent / "output" / "resumes"


def load_master_resume() -> str:
    return MASTER_RESUME_PATH.read_text()


async def generate_tailored_resume(
    job: JobListing,
    evaluation: JobEvaluation,
    master_resume: str | None = None,
) -> str:
    if master_resume is None:
        master_resume = load_master_resume()

    prompt = RESUME_TAILORING.format(
        master_resume=master_resume,
        job_data=job.model_dump_json(indent=2),
        evaluation=evaluation.model_dump_json(indent=2),
    )

    response = await _get_client().messages.create(
        model=TAILOR_MODEL,
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text.strip()


async def tweak_resume(
    current_markdown: str,
    instruction: str,
    job: JobListing,
) -> str:
    prompt = RESUME_TWEAK.format(
        current_resume=current_markdown,
        job_data=job.model_dump_json(indent=2),
        instruction=instruction,
    )

    response = await _get_client().messages.create(
        model=TAILOR_MODEL,
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text.strip()


def _build_styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "name": ParagraphStyle(
            "ResumeName",
            parent=base["Title"],
            fontSize=18,
            leading=22,
            alignment=TA_CENTER,
            spaceAfter=2,
            fontName="Helvetica-Bold",
        ),
        "contact": ParagraphStyle(
            "ResumeContact",
            parent=base["Normal"],
            fontSize=9,
            leading=11,
            alignment=TA_CENTER,
            spaceAfter=8,
            fontName="Helvetica",
            textColor="#444444",
        ),
        "section_heading": ParagraphStyle(
            "SectionHeading",
            parent=base["Heading2"],
            fontSize=11,
            leading=13,
            fontName="Helvetica-Bold",
            spaceBefore=8,
            spaceAfter=3,
            borderWidth=0,
            borderPadding=0,
            textColor="#1a1a1a",
        ),
        "role_heading": ParagraphStyle(
            "RoleHeading",
            parent=base["Heading3"],
            fontSize=10,
            leading=12,
            fontName="Helvetica-Bold",
            spaceBefore=4,
            spaceAfter=1,
            textColor="#333333",
        ),
        "body": ParagraphStyle(
            "ResumeBody",
            parent=base["Normal"],
            fontSize=9.5,
            leading=12,
            fontName="Helvetica",
            spaceBefore=0,
            spaceAfter=1,
        ),
        "bullet": ParagraphStyle(
            "ResumeBullet",
            parent=base["Normal"],
            fontSize=9.5,
            leading=12,
            fontName="Helvetica",
            leftIndent=14,
            firstLineIndent=-10,
            spaceBefore=0,
            spaceAfter=1,
        ),
        "summary": ParagraphStyle(
            "ResumeSummary",
            parent=base["Normal"],
            fontSize=9.5,
            leading=12,
            fontName="Helvetica",
            spaceBefore=0,
            spaceAfter=4,
            textColor="#333333",
        ),
    }


def _parse_markdown_to_flowables(md: str) -> list:
    styles = _build_styles()
    flowables = []
    lines = md.strip().split("\n")
    i = 0

    while i < len(lines):
        line = lines[i].rstrip()

        if not line:
            i += 1
            continue

        if line.startswith("# ") and not line.startswith("## "):
            name = line[2:].strip()
            flowables.append(Paragraph(_escape(name), styles["name"]))
            i += 1
            continue

        if re.match(r"^[a-zA-Z0-9._%+\-]+@", line) or ("|" in line and "@" in line):
            flowables.append(Paragraph(_escape(line), styles["contact"]))
            i += 1
            continue

        if line.startswith("## "):
            heading = line[3:].strip()
            flowables.append(_section_rule())
            flowables.append(Paragraph(_escape(heading).upper(), styles["section_heading"]))
            i += 1
            continue

        if line.startswith("### "):
            role = line[4:].strip()
            parts = role.split("|")
            if len(parts) > 1:
                formatted = f"<b>{_escape(parts[0].strip())}</b>"
                formatted += " — " + " | ".join(_escape(p.strip()) for p in parts[1:])
                flowables.append(Paragraph(formatted, styles["role_heading"]))
            else:
                flowables.append(Paragraph(f"<b>{_escape(role)}</b>", styles["role_heading"]))
            i += 1
            continue

        if line.startswith("- ") or line.startswith("* "):
            text = line[2:].strip()
            text = _inline_format(_escape(text))
            flowables.append(Paragraph(f"• {text}", styles["bullet"]))
            i += 1
            continue

        text = _inline_format(_escape(line))
        flowables.append(Paragraph(text, styles["summary"]))
        i += 1

    return flowables


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _inline_format(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\*(.+?)\*", r"<i>\1</i>", text)
    return text


def _section_rule():
    from reportlab.platypus import HRFlowable
    return HRFlowable(
        width="100%",
        thickness=0.5,
        color="#cccccc",
        spaceBefore=4,
        spaceAfter=2,
    )


def render_pdf(markdown: str, output_path: str | None = None) -> str:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if output_path is None:
        from datetime import datetime
        ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        output_path = str(OUTPUT_DIR / f"resume_{ts}.pdf")

    flowables = _parse_markdown_to_flowables(markdown)

    page_w, page_h = letter
    margin = 0.6 * inch

    frame = Frame(
        margin,
        margin,
        page_w - 2 * margin,
        page_h - 2 * margin,
        id="main",
    )

    doc = BaseDocTemplate(
        output_path,
        pagesize=letter,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
    )
    doc.addPageTemplates([PageTemplate(id="resume", frames=[frame])])
    doc.build(flowables)

    logger.info("Resume PDF written to %s", output_path)
    return output_path


def render_pdf_bytes(markdown: str) -> bytes:
    flowables = _parse_markdown_to_flowables(markdown)

    page_w, page_h = letter
    margin = 0.6 * inch

    buf = BytesIO()

    frame = Frame(
        margin,
        margin,
        page_w - 2 * margin,
        page_h - 2 * margin,
        id="main",
    )

    doc = BaseDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
    )
    doc.addPageTemplates([PageTemplate(id="resume", frames=[frame])])
    doc.build(flowables)

    return buf.getvalue()


async def generate_and_render(
    job: JobListing,
    evaluation: JobEvaluation,
    master_resume: str | None = None,
) -> tuple[str, str]:
    md = await generate_tailored_resume(job, evaluation, master_resume)
    safe_name = re.sub(r"[^\w\-]", "_", f"{job.company_name}_{job.role_title}")
    from datetime import datetime
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    output_path = str(OUTPUT_DIR / f"{safe_name}_{ts}.pdf")
    render_pdf(md, output_path)
    return md, output_path
