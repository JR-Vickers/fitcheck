from __future__ import annotations

import enum
import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class Verdict(str, enum.Enum):
    STRONG_MATCH = "STRONG_MATCH"
    WORTH_CONSIDERING = "WORTH_CONSIDERING"
    LONG_SHOT = "LONG_SHOT"
    SKIP = "SKIP"


class JobStatus(str, enum.Enum):
    PENDING = "pending"
    RESUME_GENERATED = "resume_generated"
    APPLIED = "applied"
    SKIPPED = "skipped"
    REJECTED = "rejected"


class ActionType(str, enum.Enum):
    EVALUATED = "evaluated"
    RESUME_GENERATED = "resume_generated"
    TWEAKED = "tweaked"
    APPLIED = "applied"
    SKIPPED = "skipped"


class CareerPageLink(BaseModel):
    title: str
    url: str


class CareerPageResult(BaseModel):
    company_name: str | None = None
    links: list[CareerPageLink] = Field(default_factory=list)
    is_single_listing: bool = False


class JobCandidate(BaseModel):
    title: str
    url: str
    location: str | None = None
    team: str | None = None
    description_text: str


class JobListing(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    company_name: str
    role_title: str
    url: str
    location: str | None = None
    compensation: str | None = None
    role_type: str | None = None
    domain: str | None = None
    seniority: str | None = None
    requirements: list[str] = Field(default_factory=list)
    nice_to_haves: list[str] = Field(default_factory=list)
    tech_stack: list[str] = Field(default_factory=list)
    company_stage: str | None = None
    company_country: str | None = None
    description_summary: str | None = None
    raw_text: str | None = None


class JobEvaluation(BaseModel):
    job_id: str
    overall_score: int
    domain_fit: int
    skills_match: int
    company_quality: int
    location_fit: int
    compensation_fit: int
    stage_preference: int
    match_summary: str
    key_strengths: list[str] = Field(default_factory=list)
    key_gaps: list[str] = Field(default_factory=list)
    resume_tailoring_notes: str
    verdict: Verdict
    deal_breaker_triggered: str | None = None


class RankedJob(BaseModel):
    job: JobListing
    evaluation: JobEvaluation


class JobRecord(BaseModel):
    id: str
    url: str
    company_name: str
    role_title: str
    raw_data: dict | None = None
    evaluation: dict | None = None
    overall_score: int | None = None
    verdict: str | None = None
    status: JobStatus = JobStatus.PENDING
    tailored_resume_path: str | None = None
    notes: str | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class ApplicationLogEntry(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    job_id: str
    action: ActionType
    details: str | None = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)
