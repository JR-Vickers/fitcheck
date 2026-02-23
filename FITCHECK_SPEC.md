# Job Application Automation System — Claude Code Spec

## Overview

An AI-powered job application pipeline that reduces the time from "interesting job listing" to "submitted application" from ~30 minutes to ~5 minutes of human judgment. The system evaluates job listings, ranks them by fit, tailors resumes, and manages the workflow through an interactive Telegram bot.

**Design philosophy:** The human stays in the judgment loop. The system handles discovery evaluation, resume tailoring, and workflow management. The user makes yes/no decisions and reviews outputs — nothing else.

---

## Architecture

```
[Input Sources] → [Evaluation Engine] → [Resume Tailor] → [Telegram Bot Interface]
      │                    │                    │                      │
  URL paste          LLM scoring        Master resume +          Interactive:
  (manual)           + ranking          job description →        review, approve,
  RSS/API feeds      + filtering        targeted resume          skip, tweak
  (later versions)
```

### Core Components

1. **Job Ingestion Module** — accepts job listings and extracts structured data
2. **Evaluation Engine** — scores and ranks jobs against user profile
3. **Resume Tailor** — generates targeted resumes from master document
4. **Telegram Bot** — interactive interface for review and action
5. **Master Resume Document** — comprehensive source-of-truth for all experience

---

## Component 1: Job Ingestion Module

### MVP Input Method
The user pastes a URL to a job listing (company career page, Lever, Greenhouse, Ashby, etc.) into the Telegram bot. The system:

1. Fetches the page content
2. Extracts structured job data using LLM parsing
3. Returns a structured object

### Extracted Fields
```json
{
  "company_name": "string",
  "role_title": "string",
  "url": "string",
  "location": "string | remote",
  "compensation": "string | null (if listed)",
  "role_type": "string (engineering, research, ops, compliance, etc.)",
  "domain": "string (embodied AI, robotics, ML, compliance, etc.)",
  "seniority": "string (junior, mid, senior, lead, staff)",
  "requirements": ["list of key requirements"],
  "nice_to_haves": ["list of preferred qualifications"],
  "tech_stack": ["mentioned technologies"],
  "company_stage": "string (startup, growth, public, etc.)",
  "company_country": "string",
  "description_summary": "2-3 sentence LLM summary of the role",
  "raw_text": "full job description text"
}
```

### Batch Input (Later Version)
- RSS feeds from specific company career pages
- Periodic scraping of target company career pages
- Integration with aggregator APIs (if available)

---

## Component 2: Evaluation Engine

### Scoring Dimensions

Each job is scored on a 0-100 scale across multiple weighted dimensions. The final score is a weighted sum.

#### Domain Fit (weight: 0.30)
How well the role aligns with target domains, scored by category:
- AI research / embodied AI / robotics: 90-100
- General ML engineering: 70-85
- Forward deployed engineering: 60-75
- Compliance / regulatory: 40-55
- Other technical: 20-40

#### Skills Match (weight: 0.25)
Percentage of listed requirements that the master resume can credibly address. The LLM evaluates each requirement against the full master resume and returns a match confidence per item. Important: this should match *transferable* skills, not just keyword overlap. "Experience with autonomous systems deployment" matches even though the resume says "drone operations."

#### Company Quality Signal (weight: 0.20)
LLM-assessed quality of the company based on available signals:
- Technical specificity in the job description (high signal)
- Clear engineering culture indicators (high signal)
- Buzzword density without substance (negative signal)
- Template/generic job descriptions (negative signal)
- Goofy/childish/gamified aesthetics on company site (negative signal)
- Web3 without clear legitimacy (negative signal)
- Based in a country with low compensation norms (negative signal)

#### Location Fit (weight: 0.10)
- Remote: 100
- Singapore, SF, NY, Berlin: 100
- Other major tech hub in wealthy country: 60
- Other: 20

#### Compensation Fit (weight: 0.10)
- If listed and >= $120k: 100
- If listed and < $120k: 0 (deal-breaker, but flag — some roles underlist)
- If not listed: 70 (assume competitive unless red flags)

#### Stage Preference (weight: 0.05)
- Early-stage startup: 100
- Growth-stage: 80
- Large company: 60

### Deal-Breaker Filters (Auto-Reject)
Before scoring, apply hard filters. If any trigger, the job is auto-rejected with a reason:
- Company is based in India
- Compensation is listed and below $120k (with override option)
- Obvious scam indicators (no company website, gmail contact addresses, etc.)
- Pure Web3/crypto company that is not a recognized industry player

### Output Per Job
```json
{
  "overall_score": 82,
  "domain_fit": 95,
  "skills_match": 78,
  "company_quality": 75,
  "location_fit": 100,
  "compensation_fit": 70,
  "stage_preference": 100,
  "match_summary": "Strong fit. Embodied AI role at early-stage robotics company in SF. 
    Your drone ops and LeRobot experience map directly to their deployment engineering needs. 
    Gap: they want 3+ years ML engineering, you have ~1 year formal but strong project portfolio.",
  "key_strengths": ["autonomous systems ops", "hardware-software bridge", "regulatory knowledge"],
  "key_gaps": ["years of ML engineering experience", "no publications"],
  "resume_tailoring_notes": "Lead with drone ops and LeRobot work. Emphasize field debugging 
    and full-stack autonomous systems. Downplay compliance unless role mentions regulatory.",
  "verdict": "STRONG MATCH — worth applying"
}
```

### Verdict Categories
- **STRONG MATCH** (score >= 75): Definitely apply. Telegram sends full details + auto-generates tailored resume.
- **WORTH CONSIDERING** (score 55-74): Probably apply. Telegram sends summary + notes on gaps.
- **LONG SHOT** (score 35-54): Apply only if slow week. Brief summary only.
- **SKIP** (score < 35 or deal-breaker): Auto-archived with one-line reason.

---

## Component 3: Resume Tailor

### Master Resume Document
A comprehensive markdown file containing ALL of Jarrett's experience, projects, skills, and context — much more detailed than any single resume would contain. This is the "source of truth" from which targeted resumes are generated.

**The master resume document should be built separately and maintained over time. It should include:**

- Full work history with granular detail on each role
- All projects with technical depth (what was built, what tools, what was learned)
- Teaching curriculum details and outcomes
- Network School context and community roles (hackathon organizing, talent spotting, etc.)
- Stanford collaboration thread (if/when it materializes)
- Compliance expertise details (Coinbase era, multi-jurisdictional knowledge)
- Drone operations technical details (specific systems, certifications, regulatory work)
- Robotics lab inventory and capabilities
- Jane Street puzzle solutions with methodology
- Soft skills evidence: teaching, community building, cross-cultural experience (SE Asia), anthropological observation
- Career narrative: the through-line connecting environmental science → compliance → drones → AI/robotics

**Format:** Markdown file, structured by category, tagged for easy retrieval.
**Location:** `master_resume.md` in the project root.

### Tailoring Process
Given a job listing's extracted data and evaluation output, the system:

1. Selects the most relevant items from the master resume based on `resume_tailoring_notes`
2. Reorders and reweights experience to foreground what matters for this role
3. Adjusts the summary/headline to mirror the role's language
4. Generates a one-page PDF resume
5. Sends it to Telegram for review

### Tailoring Rules
- Never fabricate experience. Only reframe and foreground what's real.
- Mirror the job description's terminology where the underlying skill genuinely matches. ("Autonomous systems deployment" ↔ "Commercial drone operations" — same skill, different words.)
- The summary line should be rewritten per application to directly address what the role needs.
- Keep to one page. Ruthlessly cut anything that doesn't serve this specific application.
- Output format: clean, professional PDF. No flashy design — just clear typography and good hierarchy.

---

## Component 4: Telegram Bot

### Setup
- Dedicated bot via BotFather (separate from existing bot)
- Bot token stored in `.env`
- Persistent conversation state stored locally (SQLite or JSON)

### Interaction Flows

#### Flow 1: Submit a Job
```
User sends: URL to job listing
Bot responds: "Fetching and evaluating..."
Bot responds: [Evaluation card]
  📋 Senior Robotics Engineer — Figure AI
  📍 SF (on-site) | 💰 $150-200k | 🏢 Growth-stage
  
  Score: 84/100 — STRONG MATCH
  
  ✅ Strengths: autonomous systems ops, hardware debugging, regulatory
  ❌ Gaps: 3+ yrs ML eng (you have ~1yr formal)
  
  💡 "Lead with drone ops + LeRobot. Frame compliance as 
  differentiator for regulated deployment."
  
  [📄 Generate Resume] [⏭ Skip] [📝 Notes]
```

#### Flow 2: Generate Resume
```
User taps: [📄 Generate Resume]
Bot responds: "Generating tailored resume..."
Bot responds: [PDF attachment]
  "Here's your tailored resume for Figure AI. 
  Key changes from base:
  - Summary rewritten for robotics deployment focus
  - Drone ops moved to top, expanded
  - LeRobot project expanded with technical detail
  - Compliance mentioned briefly as differentiator
  
  [✅ Looks good] [✏️ Tweak] [🔄 Regenerate]"
```

#### Flow 3: Tweak
```
User taps: [✏️ Tweak]
Bot responds: "What would you like to change?"
User sends: "Emphasize the Jane Street puzzle more, they seem to care about problem-solving"
Bot responds: [Updated PDF]
  "Updated. Added Jane Street puzzle to Selected Projects 
  with emphasis on systematic problem decomposition."
  
  [✅ Looks good] [✏️ Tweak] [🔄 Regenerate]"
```

#### Flow 4: Daily Summary (Later Version)
```
Bot sends (morning): 
  "🌅 3 new listings matched your profile overnight:
  
  1. 🟢 84 — Robotics Eng @ Figure AI (SF)
  2. 🟡 68 — ML Eng @ Skild AI (Pittsburgh, remote ok)  
  3. 🟡 61 — FDE @ Palantir (NY)
  
  Reply with a number for details, or /skip_all"
```

#### Bot Commands
- `/submit [url]` — evaluate a new job listing
- `/queue` — show pending evaluations
- `/history` — show past evaluations and their status
- `/stats` — show application stats (submitted, skipped, response rate)
- `/settings` — adjust scoring weights, deal-breakers, etc.
- `/export` — export application history as CSV

---

## Technical Stack

### Language & Runtime
- **Python 3.11+** — primary language
- **asyncio** — for concurrent job fetching and bot operations

### Key Dependencies
- `python-telegram-bot` — Telegram bot framework (async)
- `anthropic` or `openai` — LLM API for evaluation and tailoring
- `httpx` or `aiohttp` — async HTTP for fetching job pages
- `beautifulsoup4` — HTML parsing for job page extraction
- `weasyprint` or `reportlab` — PDF generation for resumes
- `sqlite3` (stdlib) — local persistence for job history and state
- `pydantic` — data validation for job and evaluation objects
- `python-dotenv` — environment variable management

### Project Structure
```
job-auto/
├── .env                    # API keys, bot token
├── master_resume.md        # Comprehensive experience document
├── src/
│   ├── __init__.py
│   ├── bot.py              # Telegram bot handlers and interaction flows
│   ├── ingestion.py        # URL fetching and job data extraction
│   ├── evaluation.py       # Scoring engine and deal-breaker filters
│   ├── tailor.py           # Resume tailoring and PDF generation
│   ├── prompts.py          # All LLM prompts (centralized)
│   ├── models.py           # Pydantic models for job, evaluation, resume
│   └── db.py               # SQLite persistence layer
├── templates/
│   └── resume_template.html  # HTML template for PDF resume generation
├── output/
│   └── resumes/            # Generated resume PDFs
├── requirements.txt
└── README.md
```

### LLM Usage
- **Evaluation:** One LLM call per job listing (job description + user profile → structured evaluation JSON)
- **Resume tailoring:** One LLM call per resume generation (master resume + job description + evaluation notes → tailored resume markdown)
- **Tweaks:** One LLM call per tweak request (current resume + tweak instruction → updated resume)
- Model recommendation: Claude Sonnet for evaluation (fast, cheap, good enough), Claude Opus for resume tailoring (higher quality writing matters here)

---

## Data Persistence

### SQLite Schema
```sql
CREATE TABLE jobs (
    id TEXT PRIMARY KEY,           -- UUID
    url TEXT UNIQUE,
    company_name TEXT,
    role_title TEXT,
    raw_data JSON,                 -- full extracted job data
    evaluation JSON,               -- full evaluation output
    overall_score INTEGER,
    verdict TEXT,                   -- STRONG_MATCH, WORTH_CONSIDERING, LONG_SHOT, SKIP
    status TEXT DEFAULT 'pending',  -- pending, resume_generated, applied, skipped, rejected
    tailored_resume_path TEXT,
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE application_log (
    id TEXT PRIMARY KEY,
    job_id TEXT REFERENCES jobs(id),
    action TEXT,                    -- evaluated, resume_generated, tweaked, applied, skipped
    details TEXT,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

---

## Build Order (Recommended)

### Phase 1: Core Pipeline (Week 1)
1. Set up project structure and dependencies
2. Build `models.py` — Pydantic schemas for job data and evaluations
3. Build `ingestion.py` — URL → structured job data
4. Build `prompts.py` — evaluation and tailoring prompts
5. Build `evaluation.py` — scoring engine
6. Test with 5-10 real job URLs to calibrate scoring

### Phase 2: Resume Generation (Week 1-2)
1. Create `master_resume.md` (separate workstream — do this in parallel)
2. Build `tailor.py` — master resume + evaluation → tailored resume
3. Build resume HTML template and PDF generation
4. Test with the same 5-10 jobs — review tailored resumes for quality

### Phase 3: Telegram Bot (Week 2)
1. Set up new Telegram bot via BotFather
2. Build `bot.py` — implement `/submit` flow first
3. Add interactive buttons (Generate Resume, Skip, Tweak)
4. Add `/queue`, `/history`, `/stats` commands
5. Build `db.py` — wire up persistence

### Phase 4: Polish & Extend (Week 3+)
1. Calibrate scoring weights based on real usage
2. Add daily digest (RSS/scraper for target company career pages)
3. Add `/settings` for adjusting weights and filters on the fly
4. Add application tracking (did you hear back? interview? offer?)
5. Export functionality

---

## Prompts (Draft — Refine During Build)

### Job Evaluation Prompt
```
You are evaluating a job listing for fit with a specific candidate. 

<candidate_profile>
{master_resume_summary}
</candidate_profile>

<job_listing>
{extracted_job_data}
</job_listing>

<scoring_criteria>
{scoring_dimensions_and_weights}
</scoring_criteria>

<deal_breakers>
{deal_breaker_list}
</deal_breakers>

Evaluate this job listing against the candidate profile. Return a JSON object with:
- Scores for each dimension (0-100)
- Overall weighted score
- match_summary (2-3 sentences on fit)
- key_strengths (list of candidate advantages)
- key_gaps (list of areas where candidate falls short)
- resume_tailoring_notes (specific instructions for how to tailor the resume)
- verdict (STRONG_MATCH, WORTH_CONSIDERING, LONG_SHOT, or SKIP)
- deal_breaker_triggered (null or string explaining which deal-breaker)

Be honest about gaps. Do not inflate scores. The candidate benefits more from 
accurate assessment than from false encouragement.
```

### Resume Tailoring Prompt
```
You are generating a tailored one-page resume for a specific job application.

<master_resume>
{full_master_resume_markdown}
</master_resume>

<target_job>
{extracted_job_data}
</target_job>

<evaluation>
{evaluation_output_including_tailoring_notes}
</evaluation>

Generate a tailored resume in markdown format. Rules:
1. One page maximum when rendered to PDF
2. Never fabricate experience — only reframe and foreground what's real
3. Mirror the job description's terminology where the underlying skill genuinely matches
4. Rewrite the summary line to directly address what this role needs
5. Order sections and bullet points by relevance to THIS specific role
6. Cut anything that doesn't serve this application
7. The tone should be confident and specific, not generic

Output the resume in clean markdown format.
```

---

## Open Questions / Future Considerations

- **Cover letter generation:** Some applications require them. Add as optional output alongside resume?
- **Application form autofill:** Many applications use standard platforms (Lever, Greenhouse). Could potentially pre-fill common fields. Complex but high-value.
- **Response tracking:** After applying, track outcomes (no response, interview, offer) to refine scoring calibration over time.
- **Network integration:** Flag if anyone in a contacts list works at the target company (would require a separate contacts database).
- **Multi-user potential:** The core system is generic enough to serve other job seekers. Potential sovereign builder product if it works well.

---

## Notes

This system is built for a specific user with specific criteria, but the architecture is deliberately general. The scoring weights, deal-breakers, and master resume are all configurable. If this tool works well for Jarrett, it could work for others — and that optionality should be preserved in the design.

The most important thing is to get the evaluation → tailored resume → Telegram review loop working end to end. Everything else is polish. Ship the core loop first, then iterate.