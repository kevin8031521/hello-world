"""Daily briefing: the agent's recommendations on newly-collected listings."""
from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path

from job_search.config import Config
from job_search.models import Assessment, Recommendation

REC_ORDER = {Recommendation.APPLY.value: 0, Recommendation.CONSIDER.value: 1, Recommendation.SKIP.value: 2}
REC_LABEL = {
    Recommendation.APPLY.value: "✅ Apply",
    Recommendation.CONSIDER.value: "🤔 Consider",
    Recommendation.SKIP.value: "⏭️ Skip",
}


def _assessment_for(row: sqlite3.Row) -> Assessment | None:
    if not row["assessment_json"]:
        return None
    return Assessment.from_dict(json.loads(row["assessment_json"]))


def generate_daily_report(conn: sqlite3.Connection, config: Config, since_iso: str,
                            out_dir: str | Path = "data/reports") -> Path:
    rows = conn.execute(
        "SELECT * FROM jobs WHERE fetched_at >= ? AND below_threshold = 0 ORDER BY score_total DESC",
        (since_iso,),
    ).fetchall()

    today = date.today().isoformat()
    lines = [f"# Daily job briefing — {today}", ""]

    if not rows:
        lines.append("No new matching listings since the last run.")
        return _write(lines, out_dir, f"daily_{today}.md")

    # Sort by recommendation (apply first), then score.
    def sort_key(r):
        a = _assessment_for(r)
        rec = a.recommendation.value if a else Recommendation.CONSIDER.value
        return (REC_ORDER.get(rec, 1), -(r["score_total"] or 0))

    rows = sorted(rows, key=sort_key)

    counts = {}
    for r in rows:
        a = _assessment_for(r)
        rec = a.recommendation.value if a else "unassessed"
        counts[rec] = counts.get(rec, 0) + 1
    summary = ", ".join(f"{REC_LABEL.get(k, k)}: {v}" for k, v in counts.items())
    lines.append(f"{len(rows)} new listing(s). {summary}.")
    lines.append("")

    for r in rows:
        a = _assessment_for(r)
        rec_label = REC_LABEL.get(a.recommendation.value, "—") if a else "— (not assessed)"
        score = r["score_total"] or 0
        lines.append(f"## {rec_label} · {score:.0f}/100 · {r['title']}")
        lines.append(f"**{r['company']}** · {r['source']} · [open posting]({r['url']})")
        lines.append("")
        if a:
            lines.append(a.rationale)
            lines.append("")
            c = a.conditions
            lines.append(
                f"- **Compensation:** {c.salary_text or 'not stated'} "
                f"({'transparent' if c.salary_transparent else 'not transparent'})"
            )
            lines.append(f"- **Contract:** {c.contract_type or 'unknown'} · **Hours:** {c.working_hours or 'unknown'}")
            lines.append(f"- **Location:** {c.remote_arrangement or 'unknown'} ({r['location_text'] or '—'})")
            lines.append(f"- **German required:** {c.german_required or 'unknown'}")
            if a.concerns:
                lines.append(f"- **Concerns:** {'; '.join(a.concerns)}")
        lines.append("")

    return _write(lines, out_dir, f"daily_{today}.md")


def _write(lines: list[str], out_dir: str | Path, filename: str) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / filename
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path
