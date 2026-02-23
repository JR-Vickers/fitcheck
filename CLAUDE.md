# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Fitcheck is an AI-powered job application pipeline that evaluates job listings, scores them against a user profile, generates tailored resumes, and manages the workflow through a Telegram bot. The human stays in the judgment loop — the system handles evaluation, resume tailoring, and workflow management.

## Architecture

```
[Job URL] → [Ingestion] → [Evaluation Engine] → [Resume Tailor] → [Telegram Bot]
```

Four core components:
1. **Ingestion** (`src/ingestion.py`) — fetches job listing URLs, extracts structured data via LLM parsing
2. **Evaluation** (`src/evaluation.py`) — scores jobs on 6 weighted dimensions (domain fit, skills match, company quality, location, compensation, stage), applies deal-breaker filters, produces verdict (STRONG_MATCH / WORTH_CONSIDERING / LONG_SHOT / SKIP)
3. **Resume Tailor** (`src/tailor.py`) — selects from `master_resume.md`, reframes experience, generates one-page PDF via HTML template
4. **Telegram Bot** (`src/bot.py`) — interactive interface with inline buttons for review/approve/tweak cycle

Supporting modules:
- `src/models.py` — Pydantic models for job data, evaluations, resumes
- `src/prompts.py` — all LLM prompts (centralized)
- `src/db.py` — SQLite persistence (jobs table + application_log table)

## Tech Stack

- **uv** package manager
- **Python 3.11+** with asyncio
- **python-telegram-bot** (async) for bot interface
- **anthropic** or **openai** SDK for LLM calls (Claude Sonnet for evaluation, Opus for resume tailoring)
- **httpx** or **aiohttp** for async HTTP
- **beautifulsoup4** for HTML parsing
- **weasyprint** or **reportlab** for PDF generation
- **pydantic** for data validation
- **SQLite** for persistence
- **python-dotenv** for env vars

## Key Files

- `master_resume.md` — comprehensive source-of-truth document for all experience; the tailoring engine draws selectively from this
- `FITCHECK_SPEC.md` — full system specification with scoring criteria, prompt drafts, interaction flows, and build order
- `templates/resume_template.html` — HTML template for PDF resume rendering
- `.env` — API keys and Telegram bot token (never commit)

## Important Design Decisions

- Scoring uses 6 weighted dimensions: domain fit (0.30), skills match (0.25), company quality (0.20), location (0.10), compensation (0.10), stage preference (0.05)
- Deal-breaker filters run before scoring and auto-reject (company in India, comp below $120k, scam indicators, unrecognized Web3)
- Resume tailoring must never fabricate experience — only reframe and foreground real experience
- LLM prompts should mirror job description terminology where the underlying skill genuinely matches
- All generated resumes must fit on one page
