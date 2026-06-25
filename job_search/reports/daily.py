"""Daily digest of newly-collected job matches."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path

from job_search.config import Config


def generate_daily_report(conn: sqlite3.Connection, config: Config, since_iso: str,
                            out_dir: str | Path = "data/reports") -> Path:
    rows = conn.execute(
        "SELECT * FROM jobs WHERE fetched_at >= ? ORDER BY score_total DESC", (since_iso,)
    ).fetchall()

    today = date.today().isoformat()
    lines = [f"# Daily job matches - {today}", ""]

    if not rows:
        lines.append("No new matching listings since the last run.")
    else:
        lines.append(f"{len(rows)} new listing(s) scored at or above {config.scoring.min_score_to_report}.")
        lines.append("")
        lines.append("| Score | Title | Company | Location | Salary | Source | Link |")
        lines.append("|---|---|---|---|---|---|---|")
        for r in rows:
            salary = r["salary_text"] or "-"
            location = "Remote" if r["remote"] else (r["location_text"] or "-")
            lines.append(
                f"| {r['score_total']:.0f} | {r['title']} | {r['company']} | {location} | "
                f"{salary} | {r['source']} | [link]({r['url']}) |"
            )

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"daily_{today}.md"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path
