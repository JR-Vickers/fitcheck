CAREER_PAGE_EXTRACTION = """You are analyzing a company careers/jobs page to extract individual job listing links.

<page_html>
{html}
</page_html>

<page_url>
{url}
</page_url>

Extract all individual job listing links from this page. For each job, provide:
- title: The job title as displayed
- url: The full absolute URL to the individual job listing page

If this page IS itself a single job listing (not a careers index page), return:
{{"is_single_listing": true, "company_name": "...", "links": []}}

Otherwise return:
{{"is_single_listing": false, "company_name": "the company name if identifiable", "links": [{{"title": "...", "url": "..."}}]}}

Return ONLY valid JSON. No markdown fences, no explanation."""


JOB_DATA_EXTRACTION = """You are extracting structured data from a job listing page.

<page_html>
{html}
</page_html>

<page_url>
{url}
</page_url>

Extract the following fields. Use null for any field you cannot determine:

{{
  "company_name": "string",
  "role_title": "string",
  "url": "{url}",
  "location": "string or 'Remote'",
  "compensation": "string or null",
  "role_type": "engineering | research | ops | compliance | product | design | other",
  "domain": "string describing the domain (e.g. 'embodied AI', 'robotics', 'ML', 'fintech')",
  "seniority": "junior | mid | senior | lead | staff | principal | null",
  "requirements": ["list of key requirements"],
  "nice_to_haves": ["list of preferred qualifications"],
  "tech_stack": ["mentioned technologies"],
  "company_stage": "startup | growth | public | null",
  "company_country": "string",
  "description_summary": "2-3 sentence summary of the role",
  "raw_text": "full text of the job description, cleaned of HTML artifacts"
}}

Return ONLY valid JSON. No markdown fences, no explanation."""


JOB_EVALUATION = """You are evaluating a job listing for fit with a specific candidate.

<candidate_profile>
{master_resume}
</candidate_profile>

<job_listing>
{job_data}
</job_listing>

<scoring_criteria>
Score each dimension 0-100:

1. Domain Fit (weight: 0.30)
   - AI research / embodied AI / robotics: 90-100
   - General ML engineering: 70-85
   - Forward deployed engineering: 60-75
   - Compliance / regulatory: 40-55
   - Other technical: 20-40

2. Skills Match (weight: 0.25)
   Percentage of listed requirements the candidate can credibly address.
   Match TRANSFERABLE skills, not just keyword overlap.
   "Experience with autonomous systems deployment" matches "commercial drone operations."

3. Company Quality Signal (weight: 0.20)
   - Technical specificity in job description (high signal)
   - Clear engineering culture indicators (high signal)
   - Buzzword density without substance (negative signal)
   - Template/generic job descriptions (negative signal)
   - Goofy/childish/gamified aesthetics (negative signal)
   - Web3 without clear legitimacy (negative signal)
   - Based in a country with low compensation norms (negative signal)

4. Location Fit (weight: 0.10)
   - Remote: 100
   - Singapore, SF, NY, Berlin: 100
   - Other major tech hub in wealthy country: 60
   - Other: 20

5. Compensation Fit (weight: 0.10)
   - Listed and >= $120k: 100
   - Listed and < $120k: 0
   - Not listed: 70

6. Stage Preference (weight: 0.05)
   - Early-stage startup: 100
   - Growth-stage: 80
   - Large company: 60
</scoring_criteria>

<deal_breakers>
Check these FIRST. If any trigger, set deal_breaker_triggered and verdict to SKIP:
- Company is based in India
- Compensation is listed and below $120k
- Obvious scam indicators (no company website, gmail contact addresses, etc.)
- Pure Web3/crypto company that is not a recognized industry player
</deal_breakers>

Return a JSON object:
{{
  "overall_score": <weighted sum>,
  "domain_fit": <0-100>,
  "skills_match": <0-100>,
  "company_quality": <0-100>,
  "location_fit": <0-100>,
  "compensation_fit": <0-100>,
  "stage_preference": <0-100>,
  "match_summary": "2-3 sentences on fit",
  "key_strengths": ["candidate advantages for this role"],
  "key_gaps": ["areas where candidate falls short"],
  "resume_tailoring_notes": {{
   "terminology_to_adopt": ["reward design", "evaluation harness", "agent scaffolding"],
   "experience_to_foreground": ["Rainmaker FDE role", "LeRobot policy training"],
   "experience_to_minimize": ["Alliance Source Testing unless regulatory angle relevant"],
   "projects_to_highlight": ["compliance agent (multi-agent orchestration)", "Jane Street puzzles"],
   "gaps_to_mitigate": "No explicit RL experience — frame LeRobot policy training and ML curriculum in RL-adjacent language",
   "summary_angle": "FDE who has shipped autonomous systems and built agent evaluation frameworks"
  }},
  "key_technical_concepts": ["list of the 5-10 most emphasized technical skills/concepts in this listing"],
  "verdict": "STRONG_MATCH | WORTH_CONSIDERING | LONG_SHOT | SKIP",
  "deal_breaker_triggered": null or "explanation"
}}

Verdict thresholds:
- STRONG_MATCH: score >= 75
- WORTH_CONSIDERING: score 55-74
- LONG_SHOT: score 35-54
- SKIP: score < 35 or deal-breaker triggered

Be honest about gaps. Do not inflate scores.
Return ONLY valid JSON. No markdown fences, no explanation."""


CANDIDATE_PROFILE_SUMMARY = """Name: Jarrett Vickers
Location: Singapore (open to Remote, San Francisco, New York, Berlin)
Compensation floor: $120,000 USD

Target domains (preference order):
1. AI research / embodied AI / robotics
2. ML engineering
3. Forward deployed engineering
4. Compliance / regulatory tech

Experience:
- ML Instructor, Network School (2025-present): ML curriculum, LeRobot robotics program, organized largest NS hackathon with NTU students
- Forward Deployed Engineer, Rainmaker Technology (2024): Commercial autonomous drone ops, FAA regulatory, full-stack hardware/software debugging
- Technical Writer / Compliance Analyst, Alliance Source Testing (2018-2022): Environmental compliance across 50 US states, $3M proposal, 8x company growth

Technical skills: Python, PyTorch, C, ROS2, LangChain, autonomous systems, ML training/eval, agentic systems, 3D printing/hardware prototyping

Key projects:
- Multi-agent compliance intelligence system (4 specialized agents, LangChain orchestration)
- Jane Street neural network puzzles (reverse-engineered MD5 in 5,442-layer network; reassembled scrambled net to 4e-14 MSE)
- LeRobot robotics program and hackathon

Education: B.S. Environmental Science, Troy University
Certifications: FAA Part 107 Remote Pilot

Differentiator: Bridges AI/ML with physical systems deployment and regulatory compliance. Comfortable debugging robots in the field, writing production code, and navigating regulatory frameworks."""


RESUME_TAILORING = """You are generating a tailored one-page resume for a specific job application.

<master_resume>
{master_resume}
</master_resume>

<target_job>
{job_data}
</target_job>

<evaluation>
{evaluation}
</evaluation>

BEFORE WRITING THE RESUME, complete these analytical steps:

STEP 1 — TERMINOLOGY MAPPING:
Identify the 5-10 most important technical terms in the job description.
For each, find the closest legitimate match in the master resume, even if 
the master resume uses different words for the same skill. Adopt the job's 
language where the match is genuine. Do NOT adopt terms for skills the 
candidate lacks — this must survive an interview.

STEP 2 — SKILLS LINE CONSTRUCTION:
Order skills by relevance to this role. Lead with the terms most critical 
to the job. Group related skills. If the job lists specific frameworks or 
methods (e.g., "GRPO, RLHF, reward modeling"), include those the candidate 
has genuine familiarity with, even at a conceptual/teaching level.

STEP 3 — BULLET POINT STRATEGY:
For each experience section, write bullets that CONNECT the candidate's 
actual work to the job's needs. Don't just describe what was done — frame 
WHY it's relevant to this role. Each bullet should make the hiring manager 
think "this person has done something like what we need."

Now generate the resume using this structure:
```
# Jarrett Vickers
jarrettvickers2@gmail.com | jarrettvickers.com | Singapore (open to relocation)

## Summary
[1-2 sentences tailored to this role]

## Experience
### [Most Relevant Role Title] | [Company] | [Date]
- [bullet]
- [bullet]

### [Next Most Relevant] | [Company] | [Date]
- [bullet]

[2-3 roles max]

## Projects
### [Most Relevant Project]
- [bullet]

[1-2 projects max]

## Skills
[Grouped and ordered by relevance to this role]

## Education
B.S. Environmental Science — Troy University
FAA Part 107 Remote Pilot Certificate
```

Rules:
1. MUST fit one page. Be ruthless about cutting.
2. Never fabricate experience.
3. Confident and specific tone — no generic filler.
4. Keep bullets to one line each, 4-5 per role max.

Output ONLY the markdown resume. No explanation, no preamble."""


RESUME_TWEAK = """You are updating a tailored resume based on the user's feedback.

<current_resume>
{current_resume}
</current_resume>

<target_job>
{job_data}
</target_job>

<user_instruction>
{instruction}
</user_instruction>

Apply the user's requested changes to the resume. Maintain the same format and one-page constraint.
Rules:
1. Never fabricate experience.
2. Keep it to one page.
3. Only change what the user asked for — don't rewrite unrelated sections.

Output ONLY the updated markdown resume. No explanation, no preamble."""
