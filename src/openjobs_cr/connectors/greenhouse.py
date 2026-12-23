"""Greenhouse Job Board API: download jobs and turn them into Job objects."""

import html
from html.parser import HTMLParser

import httpx
from pydantic import ValidationError

from openjobs_cr.http import get_json
from openjobs_cr.models import Company, Job

BASE_URL = "https://boards-api.greenhouse.io/v1/boards"

# Tags that start a new block of text, so their words must not stick together.
BLOCK_TAGS = {"p", "br", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr"}


def fetch_greenhouse(token: str, client: httpx.Client) -> dict:
    """Download every open job of a Greenhouse board, descriptions included."""
    return get_json(client, f"{BASE_URL}/{token}/jobs", params={"content": "true"})


def fetch_greenhouse_board(token: str, client: httpx.Client) -> dict:
    """Download the board itself: the name of the organization that owns it."""
    return get_json(client, f"{BASE_URL}/{token}")


def normalize_greenhouse(raw: dict, company: Company) -> list[Job]:
    """Convert a Greenhouse "list jobs" response into jobs, skipping invalid ones."""
    jobs = []
    for item in raw.get("jobs", []):
        try:
            jobs.append(_to_job(item, company))
        except (KeyError, ValidationError):
            # One bad job must not stop the rest. run.py counts the difference.
            continue
    return jobs


def _to_job(item: dict, company: Company) -> Job:
    """Map one Greenhouse job to the Job model."""
    location = (item.get("location") or {}).get("name")
    departments = item.get("departments") or []
    return Job(
        source="greenhouse",
        source_job_id=str(item["id"]),
        company=company.name,
        title=item.get("title") or "",
        location_raw=location,
        remote_type=_remote_type(location),
        url=item["absolute_url"],
        description_text=html_to_text(item.get("content")),
        department=departments[0]["name"] if departments else None,
        published_at=item.get("first_published"),
    )


def _remote_type(location: str | None) -> str:
    """Read the work mode from texts like "Curitiba | On-site"."""
    text = (location or "").lower()
    if "remote" in text:
        return "remote"
    if "hybrid" in text:
        return "hybrid"
    if "on-site" in text or "onsite" in text:
        return "onsite"
    return "unknown"


def html_to_text(content: str | None) -> str | None:
    """Turn Greenhouse's escaped HTML into plain text, one paragraph per line."""
    if not content:
        return None
    parser = _TextExtractor()
    parser.feed(html.unescape(content))
    lines = (line.strip() for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line) or None


class _TextExtractor(HTMLParser):
    """Collect the text of an HTML document and drop its tags."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)
