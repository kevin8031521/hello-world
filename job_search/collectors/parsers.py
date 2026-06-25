"""Best-effort parsers for StepStone/Indeed/LinkedIn job-alert emails.

Email templates change over time and these are heuristic (anchor + nearby
text), not a guaranteed schema. If a platform redesigns its alert email,
matches may drop to zero - use `dump_blocks()` to inspect the raw text
blocks the parser is seeing and adjust the regexes/markers below.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from job_search.models import JobListing

SALARY_RE = re.compile(r"(\d{1,3}(?:[.,]\d{3})*)\s*(?:€|EUR)", re.IGNORECASE)
REMOTE_RE = re.compile(r"remote|homeoffice|home office", re.IGNORECASE)

HREF_MARKERS = {
    "stepstone": ["stepstone.de"],
    "indeed": ["indeed.com"],
    "linkedin": ["linkedin.com/jobs", "linkedin.com/comm/jobs"],
}


def _job_anchors(soup: BeautifulSoup, markers: list[str]):
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if any(marker in href for marker in markers) and a.get_text(strip=True):
            yield a


def _nearby_text_lines(anchor, all_anchors: list, max_ancestors: int = 4) -> list[str]:
    """Collects text lines from the anchor's surrounding block (table row / div).

    Stops climbing before an ancestor would swallow a *different* job anchor,
    so two listings sitting next to each other in the same email don't bleed
    into each other's text block.
    """
    node = anchor
    for _ in range(max_ancestors):
        if node.parent is None:
            break
        candidate = node.parent
        siblings_anchors = [a for a in all_anchors if a is not anchor and a in candidate.find_all("a", href=True)]
        if siblings_anchors:
            break
        node = candidate
    text = node.get_text("\n", strip=True)
    lines = [line for line in text.split("\n") if line.strip()]
    return lines


def _extract_salary(lines: list[str]) -> tuple[str, int | None, int | None]:
    for line in lines:
        matches = SALARY_RE.findall(line)
        if matches:
            numbers = [int(m.replace(".", "").replace(",", "")) for m in matches]
            if len(numbers) >= 2:
                return line, min(numbers), max(numbers)
            return line, numbers[0], numbers[0]
    return "", None, None


def _extract_location(lines: list[str], title: str, company: str) -> tuple[str, bool]:
    for line in lines:
        if line in (title, company):
            continue
        if REMOTE_RE.search(line):
            return line, True
        # Heuristic: a short line that isn't a salary line is likely the location.
        if len(line) < 60 and not SALARY_RE.search(line):
            return line, False
    return "", False


def _parse_generic(html: str, source: str, markers: list[str]) -> list[JobListing]:
    soup = BeautifulSoup(html, "html.parser")
    listings: list[JobListing] = []
    seen_urls: set[str] = set()
    all_anchors = list(_job_anchors(soup, markers))

    for anchor in all_anchors:
        url = anchor["href"]
        if url in seen_urls:
            continue
        seen_urls.add(url)

        title = anchor.get_text(strip=True)
        lines = _nearby_text_lines(anchor, all_anchors)
        company = next((line for line in lines if line and line != title), "")
        location_text, remote = _extract_location(lines, title, company)
        salary_text, salary_min, salary_max = _extract_salary(lines)

        listings.append(
            JobListing(
                source=source,
                title=title,
                company=company,
                url=url,
                location_text=location_text,
                remote=remote,
                salary_text=salary_text,
                salary_min=salary_min,
                salary_max=salary_max,
                description_snippet=" ".join(lines),
            )
        )

    return listings


def parse_stepstone_email(html: str) -> list[JobListing]:
    return _parse_generic(html, "stepstone", HREF_MARKERS["stepstone"])


def parse_indeed_email(html: str) -> list[JobListing]:
    return _parse_generic(html, "indeed", HREF_MARKERS["indeed"])


def parse_linkedin_email(html: str) -> list[JobListing]:
    return _parse_generic(html, "linkedin", HREF_MARKERS["linkedin"])


PARSERS = {
    "stepstone": parse_stepstone_email,
    "indeed": parse_indeed_email,
    "linkedin": parse_linkedin_email,
}


def dump_blocks(html: str, source: str) -> list[str]:
    """Debug helper: returns the raw text block for every matched anchor, so you
    can see exactly what the parser extracted and tune the heuristics above."""
    soup = BeautifulSoup(html, "html.parser")
    markers = HREF_MARKERS.get(source, [])
    all_anchors = list(_job_anchors(soup, markers))
    return ["\n".join(_nearby_text_lines(a, all_anchors)) for a in all_anchors]
