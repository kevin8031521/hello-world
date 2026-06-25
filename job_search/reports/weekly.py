"""Weekly funnel report + rule-based suggestions for improving the application strategy."""
from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Optional

from job_search import llm
from job_search.config import Config
from job_search.models import ApplicationStatus


def _funnel_counts(conn: sqlite3.Connection) -> Counter:
    rows = conn.execute("SELECT status, COUNT(*) as c FROM applications GROUP BY status").fetchall()
    return Counter({r["status"]: r["c"] for r in rows})


def _suggestions(conn: sqlite3.Connection, funnel: Counter, since_iso: str, config: Config) -> list[str]:
    suggestions: list[str] = []

    applied = funnel.get(ApplicationStatus.APPLIED.value, 0)
    interview = funnel.get(ApplicationStatus.INTERVIEW.value, 0)
    offer = funnel.get(ApplicationStatus.OFFER.value, 0)
    rejected = funnel.get(ApplicationStatus.REJECTED.value, 0)

    if applied >= 5 and interview == 0:
        suggestions.append(
            "5+ applications submitted with zero interview invitations so far - this usually points to the "
            "resume/cover letter not passing the first screen. Consider tailoring the top 3 bullet points to "
            "the exact keywords in each posting (the matched_keywords column in the tracker shows what scored)."
        )
    if applied > 0 and rejected / max(applied, 1) > 0.7:
        suggestions.append(
            f"{rejected}/{applied} applied jobs were rejected. Worth reviewing whether the applications are "
            "going out to listings where the field-match score was borderline (close to the minimum threshold)."
        )
    if interview > 0 and offer == 0 and interview >= 3:
        suggestions.append(
            "Getting interviews but no offers yet - this is usually an interview-prep gap rather than a resume "
            "gap. Consider mock interviews focused on the recurring questions from past rounds."
        )

    stale = conn.execute(
        """
        SELECT COUNT(*) as c FROM jobs j JOIN applications a ON j.job_id = a.job_id
        WHERE a.status IN ('new', 'reviewing') AND j.score_total >= ? AND j.fetched_at < ?
        """,
        (config.scoring.min_score_to_report + 20, since_iso),
    ).fetchone()["c"]
    if stale > 0:
        suggestions.append(
            f"{stale} high-scoring listing(s) from before this week are still sitting in 'new'/'reviewing'. "
            "High-fit roles tend to fill fast - worth triaging those first."
        )

    if not suggestions:
        suggestions.append("No clear pattern yet - keep tracking; suggestions get more useful with more data.")

    return suggestions


def _rejection_examples(conn: sqlite3.Connection, limit: int = 8) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT j.title, j.company, j.matched_keywords, j.score_total
        FROM jobs j JOIN applications a ON j.job_id = a.job_id
        WHERE a.status = 'rejected'
        ORDER BY a.last_updated DESC LIMIT ?
        """,
        (limit,),
    ).fetchall()


def _llm_strategy_review(conn: sqlite3.Connection, funnel: Counter,
                         profile: Optional[dict]) -> Optional[str]:
    """Asks Claude to review the funnel + resume and suggest concrete improvements."""
    if not llm.available():
        return None
    rejections = _rejection_examples(conn)
    rejection_text = "\n".join(
        f"- {r['title']} @ {r['company']} (score {r['score_total']}, matched: {r['matched_keywords']})"
        for r in rejections
    ) or "(none recorded yet)"
    resume = ""
    if profile:
        resume = profile.get("resume_text") or profile.get("summary") or ""

    funnel_text = ", ".join(f"{k}: {v}" for k, v in funnel.items()) or "(no applications yet)"
    prompt = f"""You are reviewing a candidate's job-search performance this week and advising how to improve.

Application funnel (all-time): {funnel_text}

Recently rejected applications:
{rejection_text}

Candidate resume / summary:
{resume or "(not provided)"}

Give specific, actionable advice in 4-6 bullet points covering: (1) whether the
resume/cover-letter is likely the bottleneck vs. targeting vs. interview stage,
(2) concrete resume edits (skills/keywords/phrasing) to try, (3) whether to
widen or narrow the search. Be direct and specific to this data, not generic."""
    return llm.complete(prompt, max_tokens=700)


def generate_weekly_report(conn: sqlite3.Connection, config: Config, since_iso: str,
                             out_dir: str | Path = "data/reports", *,
                             profile: Optional[dict] = None, use_llm: bool = True) -> Path:
    new_listings = conn.execute(
        "SELECT COUNT(*) as c FROM jobs WHERE fetched_at >= ? AND below_threshold = 0", (since_iso,)
    ).fetchone()["c"]
    filtered_out = conn.execute(
        "SELECT COUNT(*) as c FROM jobs WHERE fetched_at >= ? AND below_threshold = 1", (since_iso,)
    ).fetchone()["c"]
    funnel = _funnel_counts(conn)
    suggestions = _suggestions(conn, funnel, since_iso, config)

    today = date.today().isoformat()
    lines = [f"# Weekly report — week ending {today}", ""]
    lines.append(f"New matching listings this week: **{new_listings}** "
                 f"(plus {filtered_out} collected but below the score threshold).")
    lines.append("")
    lines.append("## Application funnel (all-time totals)")
    lines.append("")
    lines.append("| Status | Count |")
    lines.append("|---|---|")
    for status in ApplicationStatus:
        lines.append(f"| {status.value} | {funnel.get(status.value, 0)} |")
    lines.append("")
    lines.append("## Suggestions (rule-based)")
    lines.append("")
    for s in suggestions:
        lines.append(f"- {s}")

    if use_llm:
        review = _llm_strategy_review(conn, funnel, profile)
        if review:
            lines.append("")
            lines.append("## Strategy & resume review (AI)")
            lines.append("")
            lines.append(review)

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"weekly_{today}.md"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path
