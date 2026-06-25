"""The agent's reasoning layer: turns a raw listing into a judged recommendation.

Two engines:
  * "llm"   - asks Claude to read the listing against the candidate profile and
              return a structured judgement (used when ANTHROPIC_API_KEY is set).
  * "rules" - deterministic fallback built on the weighted scorer plus regex
              extraction, so the agent still produces a useful call offline.
Both return the same Assessment shape, so the rest of the pipeline is engine-agnostic.
"""
from __future__ import annotations

import re
from typing import Optional

from job_search import llm
from job_search.config import Config
from job_search.geo import GeoCache, is_remote_text
from job_search.models import (
    Assessment,
    JobConditions,
    JobListing,
    Recommendation,
)
from job_search.scoring import score_job

# Salary ranges below this annual figure usually signal junior/temp roles for
# the management-track searches this tool targets; surfaced as a concern.
LOW_SALARY_FLOOR = 40000

GERMAN_LEVEL_RE = re.compile(r"\b([ABC][12])\b")
SHIFT_HINTS = ["schicht", "shift", "wechselschicht", "nachtschicht"]
PARTTIME_HINTS = ["teilzeit", "part-time", "part time"]
HYBRID_HINTS = ["hybrid", "teilweise remote", "mobiles arbeiten", "mobile working"]


def _extract_conditions(job: JobListing) -> JobConditions:
    text = f"{job.title} {job.contract_type} {job.description_snippet}".lower()

    # Contract type. Check permanent first: "unbefristet" (permanent) contains
    # the substring "befristet" (fixed-term), so a temporary-first check would
    # misread every permanent posting as temporary.
    if any(h in text for h in ["unbefristet", "permanent", "festanstellung"]):
        contract = "permanent"
    elif any(h in text for h in ["befristet", "temporary", "praktikum", "werkstudent",
                                  "internship", "trainee"]):
        contract = "temporary"
    else:
        contract = "unknown"

    # German requirement (highest stated level, or native, or none)
    if any(h in text for h in ["muttersprach", "native german", "muttersprachniveau"]):
        german = "native"
    else:
        levels = GERMAN_LEVEL_RE.findall(f"{job.description_snippet}".upper())
        german = max(levels) if levels else "none stated"

    # Remote arrangement
    if job.remote or is_remote_text(text):
        remote = "remote"
    elif any(h in text for h in HYBRID_HINTS):
        remote = "hybrid"
    elif job.location_text:
        remote = "onsite"
    else:
        remote = "unknown"

    # Working hours
    if any(h in text for h in SHIFT_HINTS):
        hours = "shift"
    elif any(h in text for h in PARTTIME_HINTS):
        hours = "part-time"
    elif "vollzeit" in text or "full-time" in text or "full time" in text:
        hours = "full-time"
    else:
        hours = ""

    return JobConditions(
        salary_text=job.salary_text,
        salary_transparent=bool(job.salary_min or job.salary_max or job.salary_text),
        contract_type=contract,
        german_required=german,
        remote_arrangement=remote,
        working_hours=hours,
    )


def _rules_assessment(job: JobListing, config: Config, geo_cache: Optional[GeoCache]) -> Assessment:
    score = score_job(job, config, geo_cache)
    conditions = _extract_conditions(job)

    concerns: list[str] = []
    if not conditions.salary_transparent:
        concerns.append("No salary stated - compensation transparency is low.")
    if conditions.contract_type == "temporary":
        concerns.append("Listing looks temporary/fixed-term or junior (Werkstudent/Praktikum/befristet).")
    if conditions.german_required == "native":
        concerns.append("Native-level German is requested, above the candidate's B2-C1.")
    if conditions.remote_arrangement == "onsite" and score.breakdown.location < 0.5:
        concerns.append("Onsite role likely beyond the commute limit and not marked remote.")
    if job.salary_min and job.salary_min < LOW_SALARY_FLOOR:
        concerns.append(f"Stated salary floor (~{job.salary_min}) is on the low side for the target roles.")

    if score.total >= max(config.scoring.min_score_to_report + 20, 70) and not concerns:
        rec = Recommendation.APPLY
    elif score.total >= config.scoring.min_score_to_report:
        rec = Recommendation.CONSIDER
    else:
        rec = Recommendation.SKIP

    matched = ", ".join(score.matched_keywords) if score.matched_keywords else "no keyword overlap"
    rationale = (
        f"Rule-based score {score.total:.0f}/100 "
        f"(field {score.breakdown.field_match:.2f}, location {score.breakdown.location:.2f}, "
        f"German {score.breakdown.german_level:.2f}, salary-transparency {score.breakdown.salary_transparency:.2f}, "
        f"contract {score.breakdown.contract_type:.2f}). Keyword match: {matched}."
    )

    return Assessment(
        job_id=job.job_id,
        suitability=score.total,
        recommendation=rec,
        rationale=rationale,
        conditions=conditions,
        concerns=concerns,
        engine="rules",
    )


_LLM_SYSTEM = (
    "You are a job-search assistant evaluating a single job listing for a specific candidate. "
    "Be concrete and skeptical: reward genuine fit, penalize vague postings, temporary/junior roles, "
    "missing salary, and language bars above the candidate's level. Reply with a single JSON object only."
)


def _llm_assessment(job: JobListing, config: Config,
                    geo_cache: Optional[GeoCache], profile: Optional[dict]) -> Optional[Assessment]:
    # Seed the model with the deterministic signals so its judgement is grounded.
    base = _rules_assessment(job, config, geo_cache)
    cand = config.candidate
    profile_text = ""
    if profile:
        profile_text = profile.get("resume_text") or profile.get("summary") or ""

    prompt = f"""Candidate:
- German level: {cand.german_level}
- Home base: {cand.home_location}, max commute {cand.max_commute_minutes} min, remote ok: {cand.remote_ok}
- Target fields/keywords: {", ".join(config.search.keywords)}
- Background: {profile_text or "(not provided)"}

Job listing:
- Title: {job.title}
- Company: {job.company}
- Location: {job.location_text} (remote flag: {job.remote})
- Salary text: {job.salary_text or "(none)"}
- Description: {job.description_snippet}

Deterministic pre-analysis (you may override with reasoning):
- score {base.suitability:.0f}/100, conditions {base.conditions.__dict__}, concerns {base.concerns}

Return JSON with exactly these keys:
{{
  "suitability": <0-100 integer>,
  "recommendation": "apply" | "consider" | "skip",
  "rationale": "<2-3 sentences on fit, in English>",
  "concerns": ["<short concern>", ...],
  "conditions": {{
     "salary_text": "", "salary_transparent": true/false,
     "contract_type": "permanent|temporary|unknown",
     "german_required": "<e.g. B2, C1, native, none stated>",
     "remote_arrangement": "remote|hybrid|onsite|unknown",
     "working_hours": "full-time|part-time|shift|"
  }}
}}"""

    data = llm.complete_json(prompt, system=_LLM_SYSTEM, max_tokens=900)
    if not data:
        return None
    try:
        conditions = JobConditions.from_dict({**base.conditions.__dict__, **data.get("conditions", {})})
        return Assessment(
            job_id=job.job_id,
            suitability=float(data["suitability"]),
            recommendation=Recommendation(data["recommendation"]),
            rationale=str(data["rationale"]),
            conditions=conditions,
            concerns=list(data.get("concerns", [])),
            engine="llm",
        )
    except (KeyError, ValueError, TypeError):
        return None


def assess_job(job: JobListing, config: Config, *, profile: Optional[dict] = None,
               geo_cache: Optional[GeoCache] = None, use_llm: bool = True) -> Assessment:
    """Returns the agent's judgement, using the LLM when available, else rules."""
    if use_llm and llm.available():
        result = _llm_assessment(job, config, geo_cache, profile)
        if result is not None:
            return result
    return _rules_assessment(job, config, geo_cache)
