from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

import anthropic

from src import db
from src.evaluation import evaluate_job, pre_filter_jobs
from src.ingestion import extract_job_from_candidate, ingest_careers_page
from src.models import ActionType, JobStatus, RankedJob, Verdict
from src.tailor import generate_and_render, render_pdf_bytes, tweak_resume

logger = logging.getLogger(__name__)

AWAITING_TWEAK = 1

SESSION: dict[str, Any] = {}


def _verdict_emoji(verdict: Verdict) -> str:
    return {
        Verdict.STRONG_MATCH: "\U0001f7e2",
        Verdict.WORTH_CONSIDERING: "\U0001f7e1",
        Verdict.LONG_SHOT: "\U0001f7e0",
        Verdict.SKIP: "\U0001f534",
    }.get(verdict, "\u26aa")


def _format_evaluation_card(ranked: RankedJob) -> str:
    j = ranked.job
    e = ranked.evaluation
    emoji = _verdict_emoji(e.verdict)

    location = j.location or "Not specified"
    comp = j.compensation or "Not listed"
    stage = j.company_stage or "Unknown"

    strengths = "\n".join(f"  \u2022 {_esc(s)}" for s in e.key_strengths[:4])
    gaps = "\n".join(f"  \u2022 {_esc(g)}" for g in e.key_gaps[:3])

    verdict_label = _esc(e.verdict.value.replace("_", " "))

    return (
        f"\U0001f4cb *{_esc(j.role_title)}* \u2014 {_esc(j.company_name)}\n"
        f"\U0001f4cd {_esc(location)} \\| \U0001f4b0 {_esc(comp)} \\| \U0001f3e2 {_esc(stage)}\n\n"
        f"Score: *{e.overall_score}/100* \u2014 {emoji} {verdict_label}\n\n"
        f"\u2705 *Strengths:*\n{strengths}\n\n"
        f"\u274c *Gaps:*\n{gaps}\n\n"
        f"\U0001f4a1 _{_esc(e.resume_tailoring_notes[:300])}_"
    )


def _esc(text: str) -> str:
    for ch in ("_", "*", "[", "]", "(", ")", "~", "`", ">", "#", "+", "-", "=", "|", "{", "}", ".", "!"):
        text = text.replace(ch, f"\\{ch}")
    return text


def _job_keyboard(job_id: str, show_next: bool = False) -> InlineKeyboardMarkup:
    buttons = [
        [
            InlineKeyboardButton("\U0001f4c4 Generate Resume", callback_data=f"resume:{job_id}"),
            InlineKeyboardButton("\u23ed Skip", callback_data=f"skip:{job_id}"),
        ],
        [
            InlineKeyboardButton("\U0001f4dd Notes", callback_data=f"notes:{job_id}"),
        ],
    ]
    if show_next:
        buttons[1].append(
            InlineKeyboardButton("\u23ed Next Match", callback_data=f"next:{job_id}")
        )
    return InlineKeyboardMarkup(buttons)


def _resume_keyboard(job_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("\u2705 Looks good", callback_data=f"approve:{job_id}"),
            InlineKeyboardButton("\u270f\ufe0f Tweak", callback_data=f"tweak:{job_id}"),
        ],
        [
            InlineKeyboardButton("\U0001f504 Regenerate", callback_data=f"regen:{job_id}"),
        ],
    ])


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Welcome to *Fitcheck* \U0001f454\n\n"
        "Paste a careers page URL or use /submit <url> to evaluate job listings\\.\n\n"
        "Commands:\n"
        "/submit \\<url\\> \u2014 evaluate jobs from a careers page\n"
        "/queue \u2014 show pending evaluations\n"
        "/history \u2014 past evaluations\n"
        "/stats \u2014 application stats",
        parse_mode=ParseMode.MARKDOWN_V2,
    )


async def cmd_submit(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Usage: /submit <url>")
        return
    url = context.args[0]
    await _process_url(update, context, url)


async def handle_url_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text.strip()
    url_match = re.search(r"https?://\S+", text)
    if url_match:
        await _process_url(update, context, url_match.group(0))


async def _process_url(update: Update, context: ContextTypes.DEFAULT_TYPE, url: str) -> None:
    chat_id = update.effective_chat.id
    msg = await update.message.reply_text("Fetching careers page\\.\\.\\.", parse_mode=ParseMode.MARKDOWN_V2)

    try:
        candidates = await ingest_careers_page(url)
    except Exception:
        logger.error("Failed to ingest %s", url, exc_info=True)
        await msg.edit_text("Failed to fetch or parse that URL\\. Please check it and try again\\.", parse_mode=ParseMode.MARKDOWN_V2)
        return

    if not candidates:
        await msg.edit_text("No job listings found on that page\\.", parse_mode=ParseMode.MARKDOWN_V2)
        return

    filtered = pre_filter_jobs(candidates, top_n=5)

    await msg.edit_text(
        f"Found *{len(candidates)}* listing\\(s\\), evaluating top *{len(filtered)}*\\.\\.\\.",
        parse_mode=ParseMode.MARKDOWN_V2,
    )

    async def _extract_and_evaluate(cand):
        job = await extract_job_from_candidate(cand)
        evaluation = await evaluate_job(job)
        return RankedJob(job=job, evaluation=evaluation)

    tasks = [_extract_and_evaluate(cand) for cand in filtered]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    ranked: list[RankedJob] = []
    for i, result in enumerate(results):
        if isinstance(result, Exception):
            logger.warning("Failed to process: %s", filtered[i].title, exc_info=result)
            continue
        ranked.append(result)
        db.insert_job(result.job, result.evaluation)

    ranked.sort(key=lambda r: r.evaluation.overall_score, reverse=True)

    if not ranked:
        await msg.edit_text("Could not evaluate any of the listings\\.", parse_mode=ParseMode.MARKDOWN_V2)
        return

    session_key = str(chat_id)
    SESSION[session_key] = {
        "ranked": ranked,
        "current_index": 0,
        "resume_markdown": {},
    }

    top = ranked[0]
    card = _format_evaluation_card(top)
    show_next = len(ranked) > 1

    summary = ""
    if len(ranked) > 1:
        summary = f"\U0001f4ca *{len(ranked)} listings evaluated and ranked:*\n\n"
        for idx, r in enumerate(ranked[:5]):
            emoji = _verdict_emoji(r.evaluation.verdict)
            summary += f"{idx+1}\\. {emoji} *{r.evaluation.overall_score}* \u2014 {_esc(r.job.role_title)} @ {_esc(r.job.company_name)}\n"
        summary += f"\nShowing top match:\n\n"

    await msg.edit_text(
        summary + card,
        parse_mode=ParseMode.MARKDOWN_V2,
        reply_markup=_job_keyboard(top.job.id, show_next=show_next),
    )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int | None:
    query = update.callback_query
    await query.answer()
    data = query.data
    chat_id = update.effective_chat.id
    session_key = str(chat_id)

    if data.startswith("resume:"):
        job_id = data.split(":", 1)[1]
        return await _handle_generate_resume(query, context, session_key, job_id)

    if data.startswith("skip:"):
        job_id = data.split(":", 1)[1]
        db.update_job_status(job_id, JobStatus.SKIPPED)
        db.log_action(job_id, ActionType.SKIPPED)
        await query.edit_message_text("Skipped\\.", parse_mode=ParseMode.MARKDOWN_V2)
        return None

    if data.startswith("next:"):
        return await _handle_next(query, context, session_key)

    if data.startswith("notes:"):
        job_id = data.split(":", 1)[1]
        rec = db.get_job(job_id)
        if rec and rec.get("evaluation"):
            ev = json.loads(rec["evaluation"])
            notes = ev.get("resume_tailoring_notes", "No notes available")
            await query.message.reply_text(f"Tailoring notes:\n\n{notes}")
        return None

    if data.startswith("approve:"):
        job_id = data.split(":", 1)[1]
        db.update_job_status(job_id, JobStatus.APPLIED)
        db.log_action(job_id, ActionType.APPLIED)
        await query.edit_message_text("\u2705 Resume approved\\! Good luck with the application\\.", parse_mode=ParseMode.MARKDOWN_V2)
        return None

    if data.startswith("tweak:"):
        job_id = data.split(":", 1)[1]
        session = SESSION.get(session_key, {})
        session["tweak_job_id"] = job_id
        SESSION[session_key] = session
        await query.message.reply_text("What would you like to change? Send me your instructions.")
        return AWAITING_TWEAK

    if data.startswith("regen:"):
        job_id = data.split(":", 1)[1]
        return await _handle_generate_resume(query, context, session_key, job_id)

    return None


async def handle_tweak_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    chat_id = update.effective_chat.id
    session_key = str(chat_id)
    session = SESSION.get(session_key, {})
    job_id = session.get("tweak_job_id")

    if not job_id:
        await update.message.reply_text("No resume to tweak\\. Submit a URL first\\.", parse_mode=ParseMode.MARKDOWN_V2)
        return ConversationHandler.END

    current_md = session.get("resume_markdown", {}).get(job_id)
    if not current_md:
        await update.message.reply_text("No resume found to tweak\\. Generate one first\\.", parse_mode=ParseMode.MARKDOWN_V2)
        return ConversationHandler.END

    rec = db.get_job(job_id)
    if not rec:
        await update.message.reply_text("Job not found\\.", parse_mode=ParseMode.MARKDOWN_V2)
        return ConversationHandler.END

    await update.message.reply_text("Tweaking resume\\.\\.\\.", parse_mode=ParseMode.MARKDOWN_V2)

    job_data = json.loads(rec["raw_data"])
    from src.models import JobListing
    job = JobListing(**job_data)

    instruction = update.message.text
    new_md = await tweak_resume(current_md, instruction, job)

    session.setdefault("resume_markdown", {})[job_id] = new_md
    SESSION[session_key] = session

    pdf_bytes = render_pdf_bytes(new_md)
    db.log_action(job_id, ActionType.TWEAKED, instruction[:200])

    await update.message.reply_document(
        document=pdf_bytes,
        filename=f"resume_tweaked_{job.company_name}_{job.role_title}.pdf".replace(" ", "_"),
        caption="Updated resume:",
        reply_markup=_resume_keyboard(job_id),
    )
    return ConversationHandler.END


async def _handle_generate_resume(query, context, session_key: str, job_id: str):
    session = SESSION.get(session_key, {})
    ranked_list = session.get("ranked", [])

    target = None
    for r in ranked_list:
        if r.job.id == job_id:
            target = r
            break

    if not target:
        rec = db.get_job(job_id)
        if rec:
            from src.models import JobEvaluation, JobListing
            job = JobListing(**json.loads(rec["raw_data"]))
            evaluation = JobEvaluation(**json.loads(rec["evaluation"]))
            target = RankedJob(job=job, evaluation=evaluation)

    if not target:
        await query.edit_message_text("Job not found\\.", parse_mode=ParseMode.MARKDOWN_V2)
        return None

    await query.edit_message_text("Generating tailored resume\\.\\.\\.", parse_mode=ParseMode.MARKDOWN_V2)

    try:
        md, pdf_path = await generate_and_render(target.job, target.evaluation)
    except anthropic.APIStatusError as e:
        logger.error("Anthropic API error during resume generation: %s", e)
        await query.edit_message_text(
            f"Resume generation failed: API returned {e.status_code}. Try again in a minute.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Retry", callback_data=f"gen_resume:{job_id}")]]),
        )
        return None

    session.setdefault("resume_markdown", {})[job_id] = md
    SESSION[session_key] = session

    db.update_job_status(job_id, JobStatus.RESUME_GENERATED, pdf_path)
    db.log_action(job_id, ActionType.RESUME_GENERATED, pdf_path)

    pdf_bytes = render_pdf_bytes(md)

    await query.message.reply_document(
        document=pdf_bytes,
        filename=f"resume_{target.job.company_name}_{target.job.role_title}.pdf".replace(" ", "_"),
        caption=f"Tailored resume for {target.job.role_title} at {target.job.company_name}",
        reply_markup=_resume_keyboard(job_id),
    )
    return None


async def _handle_next(query, context, session_key: str):
    session = SESSION.get(session_key, {})
    ranked = session.get("ranked", [])
    idx = session.get("current_index", 0) + 1

    if idx >= len(ranked):
        await query.edit_message_text("No more listings to show\\.", parse_mode=ParseMode.MARKDOWN_V2)
        return None

    session["current_index"] = idx
    SESSION[session_key] = session

    r = ranked[idx]
    card = _format_evaluation_card(r)
    show_next = idx < len(ranked) - 1

    await query.edit_message_text(
        card,
        parse_mode=ParseMode.MARKDOWN_V2,
        reply_markup=_job_keyboard(r.job.id, show_next=show_next),
    )
    return None


async def cmd_queue(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    jobs = db.list_jobs(status=JobStatus.PENDING, limit=10)
    if not jobs:
        await update.message.reply_text("No pending jobs\\.", parse_mode=ParseMode.MARKDOWN_V2)
        return

    lines = ["\U0001f4cb *Pending evaluations:*\n"]
    for j in jobs:
        score = j.get("overall_score", "?")
        lines.append(f"\u2022 *{score}* \u2014 {_esc(j['role_title'])} @ {_esc(j['company_name'])}")

    await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.MARKDOWN_V2)


async def cmd_history(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    jobs = db.list_jobs(limit=20)
    if not jobs:
        await update.message.reply_text("No job history yet\\.", parse_mode=ParseMode.MARKDOWN_V2)
        return

    lines = ["\U0001f4da *Job history:*\n"]
    for j in jobs:
        score = j.get("overall_score", "?")
        status = j.get("status", "?")
        lines.append(
            f"\u2022 *{score}* \u2014 {_esc(j['role_title'])} @ {_esc(j['company_name'])} \\[{_esc(status)}\\]"
        )

    await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.MARKDOWN_V2)


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    stats = db.get_stats()

    lines = [
        "\U0001f4ca *Application Stats*\n",
        f"Total jobs evaluated: *{stats['total']}*",
        f"Average score: *{stats['avg_score']}*\n",
        "*By status:*",
    ]
    for status, count in stats["by_status"].items():
        lines.append(f"  \u2022 {_esc(status)}: {count}")

    lines.append("\n*By verdict:*")
    for verdict, count in stats["by_verdict"].items():
        lines.append(f"  \u2022 {_esc(verdict)}: {count}")

    await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.MARKDOWN_V2)


def build_app(token: str) -> Application:
    app = Application.builder().token(token).build()

    tweak_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(handle_callback, pattern=r"^tweak:")],
        states={
            AWAITING_TWEAK: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_tweak_message)],
        },
        fallbacks=[CommandHandler("cancel", cmd_start)],
        per_chat=True,
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("submit", cmd_submit))
    app.add_handler(CommandHandler("queue", cmd_queue))
    app.add_handler(CommandHandler("history", cmd_history))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(tweak_handler)
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_url_message))

    return app
