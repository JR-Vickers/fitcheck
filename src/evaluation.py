from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import anthropic

from src.models import JobCandidate, JobEvaluation, JobListing, RankedJob, Verdict
from src.prompts import JOB_EVALUATION

logger = logging.getLogger(__name__)

_CLIENT = None
MODEL = "claude-sonnet-4-20250514"


def _get_client() -> anthropic.AsyncAnthropic:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = anthropic.AsyncAnthropic()
    return _CLIENT

MASTER_RESUME_PATH = Path(__file__).parent.parent / "master_resume.md"
_MASTER_RESUME: str | None = None


def _load_master_resume() -> str:
    global _MASTER_RESUME
    if _MASTER_RESUME is None:
        _MASTER_RESUME = MASTER_RESUME_PATH.read_text()
    return _MASTER_RESUME

WEIGHTS = {
    "domain_fit": 0.30,
    "skills_match": 0.25,
    "company_quality": 0.20,
    "location_fit": 0.10,
    "compensation_fit": 0.10,
    "stage_preference": 0.05,
}

TITLE_HIGH = {
    "machine learning", "ml engineer", "ai engineer", "robotics", "robot",
    "autonomous", "research engineer", "research scientist", "forward deployed",
    "forward-deployed", "field engineer", "embodied", "reinforcement learning",
    "applied research", "rl ", "agents", "unconventional", "unorthodox"
}
TITLE_MEDIUM = {
    "software engineer", "software developer", "platform engineer",
    "infrastructure", "backend", "systems engineer", "data scientist",
    "applied scientist", "open application",
}
TITLE_NEGATIVE = {
    "hr", "human resources", "people ops", "marketing", "growth hacker",
    "content", "design", "ux", "ui", "sales", "business development",
    "account executive", "finance", "accounting", "legal", "counsel",
    "recruiter", "talent acquisition", "customer success", "support",
    "office manager", "executive assistant", "social media",
}
DESC_BONUS = {
    "python", "pytorch", "tensorflow", "reinforcement learning",
    "robotics", "ros", "autonomous", "llm", "language model",
    "distributed training", "deployment", "computer vision",
    "transformer", "drone", "agentic",
}


def _parse_json(raw: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw.strip())
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def load_master_resume() -> str:
    return MASTER_RESUME_PATH.read_text()


def _heuristic_score(candidate: JobCandidate) -> float:
    score = 50.0
    title = candidate.title.lower().replace("-", " ")
    desc = candidate.description_text.lower()[:3000]

    for kw in TITLE_HIGH:
        if kw in title:
            score += 25
    for kw in TITLE_MEDIUM:
        if kw in title:
            score += 10
    for kw in TITLE_NEGATIVE:
        if kw in title:
            score -= 40

    for kw in DESC_BONUS:
        if kw in desc:
            score += 5

    loc = (candidate.location or "").lower()
    if any(l in loc for l in ["remote", "singapore", "san francisco", "new york", "berlin"]):
        score += 10

    return score


def pre_filter_jobs(candidates: list[JobCandidate], top_n: int = 5) -> list[JobCandidate]:
    scored = [(c, _heuristic_score(c)) for c in candidates]
    scored.sort(key=lambda x: x[1], reverse=True)

    filtered = scored[:top_n]
    for c, s in filtered:
        logger.info("Pre-filter: %.0f — %s", s, c.title)

    return [c for c, _ in filtered]


def _verdict_from_score(score: int, deal_breaker: str | None) -> Verdict:
    if deal_breaker:
        return Verdict.SKIP
    if score >= 75:
        return Verdict.STRONG_MATCH
    if score >= 55:
        return Verdict.WORTH_CONSIDERING
    if score >= 35:
        return Verdict.LONG_SHOT
    return Verdict.SKIP


async def evaluate_job(job: JobListing, profile: str | None = None) -> JobEvaluation:
    if profile is None:
        profile = _load_master_resume()

    job_data = job.model_dump_json(indent=2)
    prompt = JOB_EVALUATION.format(master_resume=profile, job_data=job_data)

    response = await _get_client().messages.create(
        model=MODEL,
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = response.content[0].text.strip()

    try:
        data = _parse_json(raw)
    except (json.JSONDecodeError, ValueError):
        logger.error("Failed to parse evaluation response: %s", raw[:500])
        raise ValueError(f"Could not parse evaluation for {job.role_title} at {job.company_name}")

    computed_score = round(
        data.get("domain_fit", 0) * WEIGHTS["domain_fit"]
        + data.get("skills_match", 0) * WEIGHTS["skills_match"]
        + data.get("company_quality", 0) * WEIGHTS["company_quality"]
        + data.get("location_fit", 0) * WEIGHTS["location_fit"]
        + data.get("compensation_fit", 0) * WEIGHTS["compensation_fit"]
        + data.get("stage_preference", 0) * WEIGHTS["stage_preference"]
    )

    deal_breaker = data.get("deal_breaker_triggered")
    verdict = _verdict_from_score(computed_score, deal_breaker)

    return JobEvaluation(
        job_id=job.id,
        overall_score=computed_score,
        domain_fit=data.get("domain_fit", 0),
        skills_match=data.get("skills_match", 0),
        company_quality=data.get("company_quality", 0),
        location_fit=data.get("location_fit", 0),
        compensation_fit=data.get("compensation_fit", 0),
        stage_preference=data.get("stage_preference", 0),
        match_summary=data.get("match_summary", ""),
        key_strengths=data.get("key_strengths", []),
        key_gaps=data.get("key_gaps", []),
        resume_tailoring_notes=json.dumps(data.get("resume_tailoring_notes", "")) if isinstance(data.get("resume_tailoring_notes"), dict) else data.get("resume_tailoring_notes", ""),
        verdict=verdict,
        deal_breaker_triggered=deal_breaker,
    )
