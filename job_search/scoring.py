"""Suitability scoring for a JobListing against the configured criteria."""
from __future__ import annotations

import re
from typing import Optional

from job_search.config import Config
from job_search.geo import GeoCache, location_score
from job_search.models import JobListing, Score, ScoreBreakdown

# Phrases that signal a hard German-language bar above B2-C1 (native/C2 only).
NATIVE_GERMAN_HINTS = [
    "muttersprach", "native german", "native-level german", "c2", "muttersprachniveau",
]
PERMANENT_HINTS = ["unbefristet", "permanent", "festanstellung", "vollzeit, unbefristet"]
TEMPORARY_HINTS = ["befristet", "temporary", "praktikum", "werkstudent", "internship", "trainee"]


def should_exclude(job: JobListing, exclude_keywords: list[str]) -> bool:
    haystack = f"{job.title} {job.description_snippet}".lower()
    return any(kw.lower() in haystack for kw in exclude_keywords)


def _field_match(job: JobListing, keywords: list[str]) -> tuple[float, list[str]]:
    haystack = f"{job.title} {job.description_snippet}".lower()
    matched = [kw for kw in keywords if kw.lower() in haystack]
    if not matched:
        return 0.0, []
    score = min(1.0, len(matched) / 2)
    return score, matched


def _german_level_score(job: JobListing, candidate_level: str) -> float:
    haystack = f"{job.title} {job.description_snippet}".lower()
    candidate_max = candidate_level.split("-")[-1].strip().upper()  # "B2-C1" -> "C1"
    requires_native = any(hint in haystack for hint in NATIVE_GERMAN_HINTS)
    if requires_native and candidate_max != "C2":
        return 0.4
    return 1.0


def _contract_type_score(job: JobListing) -> float:
    haystack = f"{job.title} {job.contract_type} {job.description_snippet}".lower()
    # Permanent first: "unbefristet" contains the substring "befristet", so a
    # temporary-first check would misclassify permanent roles.
    if any(hint in haystack for hint in PERMANENT_HINTS):
        return 1.0
    if any(hint in haystack for hint in TEMPORARY_HINTS):
        return 0.0
    return 0.5


def _salary_transparency_score(job: JobListing) -> float:
    if job.salary_min or job.salary_max or job.salary_text:
        return 1.0
    return 0.0


def score_job(job: JobListing, config: Config, geo_cache: Optional[GeoCache] = None) -> Score:
    field_score, matched_keywords = _field_match(job, config.search.keywords)
    loc_score, _explanation = location_score(
        location_text=job.location_text,
        remote_flag=job.remote,
        home_location=config.candidate.home_location,
        max_commute_minutes=config.candidate.max_commute_minutes,
        remote_ok=config.candidate.remote_ok,
        cache=geo_cache,
    )
    german_score = _german_level_score(job, config.candidate.german_level)
    salary_score = _salary_transparency_score(job)
    contract_score = _contract_type_score(job)

    breakdown = ScoreBreakdown(
        field_match=field_score,
        location=loc_score,
        german_level=german_score,
        salary_transparency=salary_score,
        contract_type=contract_score,
    )
    total = breakdown.weighted_total(config.scoring.weights)

    return Score(job_id=job.job_id, total=total, breakdown=breakdown, matched_keywords=matched_keywords)
