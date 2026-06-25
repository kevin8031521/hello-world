"""Weekly funnel report + rule-based suggestions for improving the application strategy."""
from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import date
from pathlib import Path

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


def generate_weekly_report(conn: sqlite3.Connection, config: Config, since_iso: str,
                             out_dir: str | Path = "data/reports") -> Path:
    new_listings = conn.execute(
        "SELECT COUNT(*) as c FROM jobs WHERE fetched_at >= ?", (since_iso,)
    ).fetchone()["c"]
    funnel = _funnel_counts(conn)
    suggestions = _suggestions(conn, funnel, since_iso, config)

    today = date.today().isoformat()
    lines = [f"# Weekly report - week ending {today}", ""]
    lines.append(f"New listings collected this week: **{new_listings}**")
    lines.append("")
    lines.append("## Application funnel (all-time totals)")
    lines.append("")
    lines.append("| Status | Count |")
    lines.append("|---|---|")
    for status in ApplicationStatus:
        lines.append(f"| {status.value} | {funnel.get(status.value, 0)} |")
    lines.append("")
    lines.append("## Suggestions")
    lines.append("")
    for s in suggestions:
        lines.append(f"- {s}")

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"weekly_{today}.md"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path
