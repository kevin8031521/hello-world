"""The job-search agent: one autonomous cycle over the whole pipeline.

A daily run does, end to end, what the candidate would otherwise do by hand:
  1. collect new job-alert emails,
  2. read and judge each new listing (LLM when available, rules otherwise),
  3. extract conditions / compensation transparency and flag concerns,
  4. write a briefing of what to apply to and why,
  5. auto-draft cover letters for the strong matches it recommends applying to.

The weekly run reviews the funnel and suggests how to improve the strategy
and the resume. Nothing is auto-submitted to job sites - the agent stops at a
reviewable draft (see autofill.py for the optional human-in-the-loop bridge).
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from job_search.assessment import assess_job
from job_search.collectors.run import collect_and_score
from job_search.config import Config
from job_search.db import (
    connect,
    get_unassessed_jobs,
    list_applications,
    row_to_job,
    set_cover_letter_path,
    store_assessment,
)
from job_search.docs.cover_letter import generate_cover_letter, save_cover_letter
from job_search.geo import GeoCache
from job_search.models import (
    Assessment,
    JobListing,
    Recommendation,
    Score,
    ScoreBreakdown,
)
from job_search.reports.daily import generate_daily_report
from job_search.reports.weekly import generate_weekly_report


def _iso_hours_ago(hours: int) -> str:
    return (datetime.now() - timedelta(hours=hours)).isoformat(timespec="seconds")


def assess_pending(conn: sqlite3.Connection, config: Config, profile: Optional[dict],
                   geo_cache: GeoCache, use_llm: bool = True,
                   include_below_threshold: bool = False) -> list[Assessment]:
    """Judges every not-yet-assessed job and stores the verdicts."""
    assessments: list[Assessment] = []
    for row in get_unassessed_jobs(conn, include_below_threshold=include_below_threshold):
        job = row_to_job(row)
        assessment = assess_job(job, config, profile=profile, geo_cache=geo_cache, use_llm=use_llm)
        store_assessment(conn, assessment)
        assessments.append(assessment)
    return assessments


def _score_from_row(row: sqlite3.Row) -> Score:
    matched = (row["matched_keywords"] or "").split(",") if row["matched_keywords"] else []
    return Score(job_id=row["job_id"], total=row["score_total"] or 0,
                 breakdown=ScoreBreakdown(0, 0, 0, 0, 0), matched_keywords=matched)


def _auto_draft_letters(conn: sqlite3.Connection, profile: Optional[dict], use_llm: bool) -> list[str]:
    """Drafts a cover letter for every 'apply' job that doesn't have one yet."""
    if not profile:
        return []
    drafted: list[str] = []
    rows = conn.execute(
        """
        SELECT j.*, a.cover_letter_path
        FROM jobs j JOIN applications a ON j.job_id = a.job_id
        WHERE j.recommendation = ? AND (a.cover_letter_path IS NULL OR a.cover_letter_path = '')
        """,
        (Recommendation.APPLY.value,),
    ).fetchall()
    for row in rows:
        job = row_to_job(row)
        score = _score_from_row(row)
        text = generate_cover_letter(job, score, profile, use_ai=use_llm)
        path = save_cover_letter(text, job)
        set_cover_letter_path(conn, job.job_id, str(path))
        drafted.append(str(path))
    return drafted


def run_daily(config: Config, profile: Optional[dict], db_path: str | Path = "data/jobs.db",
              *, do_collect: bool = True, draft: bool = True, use_llm: bool = True) -> dict:
    """One full daily agent cycle. Returns a summary of what it did."""
    geo_cache = GeoCache()
    summary: dict = {"collect": None, "assessed": 0, "recommendations": {}, "drafts": []}

    with connect(db_path) as conn:
        if do_collect:
            summary["collect"] = collect_and_score(config, conn)

        assessments = assess_pending(conn, config, profile, geo_cache, use_llm=use_llm)
        summary["assessed"] = len(assessments)
        for rec in Recommendation:
            summary["recommendations"][rec.value] = sum(
                1 for a in assessments if a.recommendation == rec
            )

        if draft:
            summary["drafts"] = _auto_draft_letters(conn, profile, use_llm=use_llm)

        report_path = generate_daily_report(conn, config, _iso_hours_ago(24))
        summary["report"] = str(report_path)

    return summary


def run_weekly(config: Config, profile: Optional[dict], db_path: str | Path = "data/jobs.db",
               *, use_llm: bool = True) -> dict:
    with connect(db_path) as conn:
        report_path = generate_weekly_report(conn, config, _iso_hours_ago(24 * 7),
                                             profile=profile, use_llm=use_llm)
    return {"report": str(report_path)}
