from __future__ import annotations

import asyncio
import json
import logging
import re
import urllib.parse
from html import unescape
from urllib.parse import unquote

import anthropic
import httpx
from bs4 import BeautifulSoup

from src.models import CareerPageLink, CareerPageResult, JobCandidate, JobListing
from src.prompts import CAREER_PAGE_EXTRACTION, JOB_DATA_EXTRACTION

logger = logging.getLogger(__name__)

_CLIENT = None
MODEL = "claude-sonnet-4-20250514"
MAX_HTML_CHARS = 120_000
MAX_CONCURRENT_LLM = 5

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
}


def _get_client() -> anthropic.AsyncAnthropic:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = anthropic.AsyncAnthropic()
    return _CLIENT


def _parse_json(raw: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw.strip())
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def _html_to_text(html: str) -> str:
    soup = BeautifulSoup(unescape(html), "html.parser")
    for t in soup(["style", "script"]):
        t.decompose()
    return soup.get_text(" ", strip=True)


def _detect_platform(url: str) -> str | None:
    host = urllib.parse.urlsplit(url).hostname or ""
    if "ashbyhq.com" in host:
        return "ashby"
    if "lever.co" in host:
        return "lever"
    if "greenhouse.io" in host:
        return "greenhouse"
    return None


def _extract_slug(url: str) -> str:
    path = urllib.parse.urlsplit(url).path
    slug = path.strip("/").split("/")[0]
    if not slug:
        raise ValueError(f"Could not parse board slug from URL: {url}")
    return slug


# ---------------------------------------------------------------------------
# Ashby API → JobCandidate (no LLM)
# ---------------------------------------------------------------------------

ASHBY_GQL_LIST = """
query ApiJobBoardWithTeams($organizationHostedJobsPageName: String!) {
  jobBoard: jobBoardWithTeams(
    organizationHostedJobsPageName: $organizationHostedJobsPageName
  ) {
    jobPostings { id title teamId locationName }
  }
}
"""

ASHBY_GQL_DETAIL = """
query ApiJobPosting(
  $organizationHostedJobsPageName: String!,
  $jobPostingId: String!
) {
  jobPosting(
    organizationHostedJobsPageName: $organizationHostedJobsPageName,
    jobPostingId: $jobPostingId
  ) { descriptionHtml }
}
"""


async def _fetch_ashby(url: str, max_listings: int) -> list[JobCandidate]:
    slug = _extract_slug(url)
    slug = unquote(slug).lower().replace(" ", "-")
    gql_url = "https://jobs.ashbyhq.com/api/non-user-graphql"

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            gql_url,
            params={"op": "ApiJobBoardWithTeams"},
            json={"query": ASHBY_GQL_LIST, "variables": {"organizationHostedJobsPageName": slug}},
        )
        resp.raise_for_status()
        data = resp.json()

        if "data" not in data or data["data"]["jobBoard"] is None:
            logger.error("Ashby API error for %s: %s", slug, data.get("errors", data))
            return []

        postings = data["data"]["jobBoard"]["jobPostings"][:max_listings]
        logger.info("Ashby: found %d postings for %s", len(postings), slug)

        async def _fetch_detail(p):
            det_resp = await client.post(
                gql_url,
                params={"op": "ApiJobPosting"},
                json={
                    "query": ASHBY_GQL_DETAIL,
                    "variables": {
                        "organizationHostedJobsPageName": slug,
                        "jobPostingId": p["id"],
                    },
                },
            )
            if det_resp.status_code != 200 or "data" not in det_resp.json():
                return None
            desc_html = det_resp.json()["data"]["jobPosting"]["descriptionHtml"]
            job_url = f"https://jobs.ashbyhq.com/{slug}/{p['id']}"
            return JobCandidate(
                title=p["title"],
                url=job_url,
                location=p.get("locationName"),
                team=p.get("teamId"),
                description_text=_html_to_text(desc_html),
            )

        results = await asyncio.gather(*[_fetch_detail(p) for p in postings])
        return [r for r in results if r is not None]


# ---------------------------------------------------------------------------
# Lever API → JobCandidate (no LLM)
# ---------------------------------------------------------------------------

async def _fetch_lever(url: str, max_listings: int) -> list[JobCandidate]:
    slug = _extract_slug(url)
    api_url = f"https://api.lever.co/v0/postings/{slug}?mode=json"

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(api_url)
        resp.raise_for_status()
        postings = resp.json()[:max_listings]
        logger.info("Lever: found %d postings for %s", len(postings), slug)

        candidates: list[JobCandidate] = []
        for p in postings:
            candidates.append(JobCandidate(
                title=p["text"],
                url=p.get("hostedUrl", url),
                location=p["categories"].get("location"),
                team=p["categories"].get("team"),
                description_text=_html_to_text(p.get("description", "")),
            ))

        return candidates


# ---------------------------------------------------------------------------
# Greenhouse API → JobCandidate (no LLM)
# ---------------------------------------------------------------------------

async def _fetch_greenhouse(url: str, max_listings: int) -> list[JobCandidate]:
    slug = _extract_slug(url)
    api_url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(api_url)
        resp.raise_for_status()
        postings = resp.json().get("jobs", [])[:max_listings]
        logger.info("Greenhouse: found %d postings for %s", len(postings), slug)

        candidates: list[JobCandidate] = []
        for p in postings:
            candidates.append(JobCandidate(
                title=p["title"],
                url=p.get("absolute_url", url),
                location=p.get("location", {}).get("name"),
                description_text=_html_to_text(p.get("content", "")),
            ))

        return candidates


# ---------------------------------------------------------------------------
# Generic HTML fallback → JobCandidate
# ---------------------------------------------------------------------------

async def _fetch_generic(url: str, max_listings: int) -> list[JobCandidate]:
    html = await fetch_page(url)
    cleaned = _clean_html(html)

    career_result = await _extract_career_page_links(cleaned, url)

    if career_result.is_single_listing:
        logger.info("URL is a single job listing, creating candidate directly")
        return [JobCandidate(
            title="Unknown",
            url=url,
            description_text=cleaned[:MAX_HTML_CHARS],
        )]

    logger.info("Found %d job links on careers page", len(career_result.links))
    links = career_result.links[:max_listings]

    async def _fetch_link(link):
        try:
            logger.info("Fetching job listing: %s", link.url)
            job_html = await fetch_page(link.url)
            job_text = _clean_html(job_html)
            return JobCandidate(
                title=link.title,
                url=link.url,
                description_text=job_text[:MAX_HTML_CHARS],
            )
        except Exception:
            logger.warning("Failed to fetch: %s", link.url, exc_info=True)
            return None

    results = await asyncio.gather(*[_fetch_link(link) for link in links])
    return [r for r in results if r is not None]


# ---------------------------------------------------------------------------
# LLM extraction: JobCandidate → JobListing (1 LLM call per candidate)
# ---------------------------------------------------------------------------

async def extract_job_from_candidate(candidate: JobCandidate) -> JobListing:
    combined = f"Title: {candidate.title}\nLocation: {candidate.location or 'Not specified'}\nTeam: {candidate.team or 'N/A'}\n\n{candidate.description_text}"

    if len(combined) > MAX_HTML_CHARS:
        combined = combined[:MAX_HTML_CHARS]

    prompt = JOB_DATA_EXTRACTION.format(html=combined, url=candidate.url)

    response = await _get_client().messages.create(
        model=MODEL,
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = response.content[0].text.strip()

    try:
        data = _parse_json(raw)
    except (json.JSONDecodeError, ValueError):
        logger.error("Failed to parse job data: %s", raw[:500])
        raise ValueError(f"Could not parse job data from {candidate.url}")

    data["url"] = candidate.url
    if not data.get("role_title"):
        data["role_title"] = candidate.title
    if not data.get("location") and candidate.location:
        data["location"] = candidate.location
    return JobListing(**data)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

async def fetch_page(url: str) -> str:
    async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:
        resp = await client.get(url, headers=HEADERS)
        resp.raise_for_status()
        return resp.text


def _clean_html(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "svg", "img"]):
        tag.decompose()
    text = soup.get_text(separator="\n", strip=True)
    if len(text) > MAX_HTML_CHARS:
        text = text[:MAX_HTML_CHARS]
    return text


async def _extract_career_page_links(cleaned_text: str, url: str) -> CareerPageResult:
    prompt = CAREER_PAGE_EXTRACTION.format(html=cleaned_text, url=url)

    response = await _get_client().messages.create(
        model=MODEL,
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = response.content[0].text.strip()

    try:
        data = _parse_json(raw)
    except (json.JSONDecodeError, ValueError):
        logger.error("Failed to parse career page extraction: %s", raw[:500])
        return CareerPageResult(is_single_listing=True)

    if data.get("is_single_listing"):
        return CareerPageResult(
            company_name=data.get("company_name"),
            is_single_listing=True,
        )

    links = [CareerPageLink(**link) for link in data.get("links", [])]
    return CareerPageResult(
        company_name=data.get("company_name"),
        links=links,
        is_single_listing=False,
    )


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

async def ingest_careers_page(url: str, max_listings: int = 30) -> list[JobCandidate]:
    platform = _detect_platform(url)
    logger.info("Ingesting %s (platform: %s)", url, platform or "generic")

    if platform == "ashby":
        return await _fetch_ashby(url, max_listings)
    elif platform == "lever":
        return await _fetch_lever(url, max_listings)
    elif platform == "greenhouse":
        return await _fetch_greenhouse(url, max_listings)
    else:
        return await _fetch_generic(url, max_listings)
