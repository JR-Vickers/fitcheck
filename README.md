# Fitcheck

AI-powered job application pipeline. Paste a company's careers page URL into a Telegram bot, and Fitcheck will fetch all listings, rank them against your profile, and generate a tailored one-page resume for the best matches.

## How it works

```
Careers URL -> Fetch listings -> Keyword pre-filter (top 5) -> LLM evaluation -> Ranked results in Telegram
                                                                                        |
                                                                          Generate tailored PDF resume
```

- **Ingestion**: Native API support for Ashby, Lever, and Greenhouse job boards. Falls back to HTML scraping for other sites.
- **Pre-filter**: Keyword heuristics rank all listings and select the top 5 — no LLM cost for this step.
- **Evaluation**: Each job is scored on 6 weighted dimensions (domain fit, skills match, company quality, location, compensation, stage preference). Deal-breakers auto-reject.
- **Resume tailoring**: Generates a one-page PDF by selectively drawing from your master resume, reframing experience to match the job's terminology.
- **Telegram bot**: Interactive inline buttons for reviewing matches, generating resumes, tweaking, and approving.

## Setup

### 1. Install dependencies

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` with your keys:

- `ANTHROPIC_API_KEY` — get one at [console.anthropic.com](https://console.anthropic.com/)
- `TELEGRAM_BOT_TOKEN` — create a bot via [@BotFather](https://t.me/BotFather)
- `TELEGRAM_CHAT_ID` — send a message to your bot, then check `https://api.telegram.org/bot<TOKEN>/getUpdates` to find your chat ID

### 3. Create your master resume

Create a `master_resume.md` file in the project root. This is your comprehensive source-of-truth document — include everything about your experience, projects, skills, and education. The tailoring engine draws selectively from this file for each application.

Structure it however you like, but cover:
- Contact info
- All work experience with detailed bullet points
- Projects with technical details
- Full skills list
- Education and certifications
- Career narrative / positioning notes

The more detail you provide, the better the tailored resumes will be. This file is gitignored and never leaves your machine (it's sent to the Anthropic API for resume generation only).

### 4. Customize your profile

Edit `src/prompts.py` to update:
- `CANDIDATE_PROFILE_SUMMARY` — condensed version of your background used for quick evaluation
- Scoring criteria in `JOB_EVALUATION` — adjust weights, location preferences, compensation floor, deal-breakers
- Keyword sets in `src/evaluation.py` — `TITLE_HIGH`, `TITLE_MEDIUM`, `TITLE_NEGATIVE`, `DESC_BONUS` for pre-filtering

### 5. Run

```bash
uv run python main.py
```

## Usage

In Telegram, send your bot a careers page URL (or use `/submit <url>`):

- `/start` — welcome message and command list
- `/submit <url>` — evaluate jobs from a careers page
- `/queue` — show pending evaluations
- `/history` — past evaluations
- `/stats` — application stats

After evaluation, use the inline buttons to generate resumes, skip listings, view tailoring notes, or navigate between matches. Generated resumes can be tweaked with natural language instructions.
