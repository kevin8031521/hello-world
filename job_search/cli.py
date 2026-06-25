"""Command-line entrypoint.

    python -m job_search.cli agent run [--no-collect] [--no-draft] [--no-ai]
    python -m job_search.cli agent weekly [--no-ai]
    python -m job_search.cli collect
    python -m job_search.cli report daily
    python -m job_search.cli report weekly
    python -m job_search.cli application list [--status applied]
    python -m job_search.cli application set-status <job_id> applied --notes "..."
    python -m job_search.cli application generate-letter <job_id> [--use-ai]
    python -m job_search.cli application autofill <job_id>
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

from job_search.agent import run_daily, run_weekly
from job_search.collectors.run import collect_and_score
from job_search.config import Config
from job_search.db import (
    connect,
    list_applications,
    set_application_status,
    set_cover_letter_path,
)
from job_search.docs.cover_letter import generate_cover_letter, load_profile, save_cover_letter
from job_search.models import ApplicationStatus
from job_search.reports.daily import generate_daily_report
from job_search.reports.weekly import generate_weekly_report

DEFAULT_CONFIG = "config/config.yaml"
DEFAULT_PROFILE = "config/profile.yaml"
DEFAULT_DB = "data/jobs.db"


def _iso_hours_ago(hours: int) -> str:
    return (datetime.now() - timedelta(hours=hours)).isoformat(timespec="seconds")


def _maybe_load_profile(path: str) -> dict | None:
    try:
        return load_profile(path)
    except FileNotFoundError:
        print(f"(profile {path} not found - skipping resume-aware features)", file=sys.stderr)
        return None


def cmd_agent_run(args: argparse.Namespace) -> None:
    config = Config.load(args.config)
    profile = _maybe_load_profile(args.profile)
    summary = run_daily(
        config, profile, args.db,
        do_collect=not args.no_collect, draft=not args.no_draft, use_llm=not args.no_ai,
    )
    if summary["collect"]:
        c = summary["collect"]
        print(f"Collected: {c['new']} new, {c['below_threshold']} below threshold, "
              f"{c['duplicate']} duplicate, {c['excluded']} excluded.")
    recs = summary["recommendations"]
    print(f"Assessed {summary['assessed']} listing(s): "
          f"{recs.get('apply', 0)} apply, {recs.get('consider', 0)} consider, {recs.get('skip', 0)} skip.")
    if summary["drafts"]:
        print(f"Auto-drafted {len(summary['drafts'])} cover letter(s).")
    print(f"Briefing: {summary['report']}")


def cmd_agent_weekly(args: argparse.Namespace) -> None:
    config = Config.load(args.config)
    profile = _maybe_load_profile(args.profile)
    summary = run_weekly(config, profile, args.db, use_llm=not args.no_ai)
    print(f"Wrote {summary['report']}")


def cmd_collect(args: argparse.Namespace) -> None:
    config = Config.load(args.config)
    with connect(args.db) as conn:
        stats = collect_and_score(config, conn)
    print(f"Fetched {stats['emails']} email(s), parsed {stats['parsed']} listing(s): "
          f"{stats['new']} new, {stats['below_threshold']} below threshold, "
          f"{stats['duplicate']} duplicate, {stats['excluded']} excluded.")


def cmd_report(args: argparse.Namespace) -> None:
    config = Config.load(args.config)
    with connect(args.db) as conn:
        if args.period == "daily":
            path = generate_daily_report(conn, config, _iso_hours_ago(24))
        else:
            path = generate_weekly_report(conn, config, _iso_hours_ago(24 * 7))
    print(f"Wrote {path}")


def cmd_application_list(args: argparse.Namespace) -> None:
    status = ApplicationStatus(args.status) if args.status else None
    with connect(args.db) as conn:
        rows = list_applications(conn, status)
    for r in rows:
        print(f"{r['job_id']}  [{r['status']:10}]  {r['title']} @ {r['company']}  (score {r['score_total']})")


def cmd_application_set_status(args: argparse.Namespace) -> None:
    with connect(args.db) as conn:
        set_application_status(conn, args.job_id, ApplicationStatus(args.status), notes=args.notes)
    print(f"Updated {args.job_id} -> {args.status}")


def cmd_application_generate_letter(args: argparse.Namespace) -> None:
    from job_search.db import row_to_job
    from job_search.models import Score, ScoreBreakdown

    profile = load_profile(args.profile)
    with connect(args.db) as conn:
        row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (args.job_id,)).fetchone()
        if not row:
            print(f"No job found with id {args.job_id}", file=sys.stderr)
            sys.exit(1)

        job = row_to_job(row)
        matched_keywords = (row["matched_keywords"] or "").split(",") if row["matched_keywords"] else []
        score = Score(
            job_id=job.job_id, total=row["score_total"] or 0,
            breakdown=ScoreBreakdown(0, 0, 0, 0, 0), matched_keywords=matched_keywords,
        )

        text = generate_cover_letter(job, score, profile, use_ai=args.use_ai)
        path = save_cover_letter(text, job)
        set_cover_letter_path(conn, args.job_id, str(path))

    print(f"Wrote draft cover letter to {path}")


def cmd_application_autofill(args: argparse.Namespace) -> None:
    from job_search.autofill import prefill_application

    profile = load_profile(args.profile)
    with connect(args.db) as conn:
        row = conn.execute("SELECT url, title FROM jobs WHERE job_id = ?", (args.job_id,)).fetchone()
    if not row:
        print(f"No job found with id {args.job_id}", file=sys.stderr)
        sys.exit(1)
    print(f"Opening application page for: {row['title']}")
    result = prefill_application(row["url"], profile)
    print(f"Pre-filled {len(result['filled'])} field(s); {result['skipped']} field(s) left for you.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="job_search")
    parser.add_argument("--config", default=DEFAULT_CONFIG)
    parser.add_argument("--db", default=DEFAULT_DB)
    sub = parser.add_subparsers(dest="command", required=True)

    agent_parser = sub.add_parser("agent", help="run the autonomous agent cycle")
    agent_sub = agent_parser.add_subparsers(dest="agent_command", required=True)

    agent_run = agent_sub.add_parser("run", help="daily cycle: collect, assess, brief, draft")
    agent_run.add_argument("--profile", default=DEFAULT_PROFILE)
    agent_run.add_argument("--no-collect", action="store_true", help="skip the email-collection step")
    agent_run.add_argument("--no-draft", action="store_true", help="don't auto-draft cover letters")
    agent_run.add_argument("--no-ai", action="store_true", help="force rule-based engine, no LLM calls")
    agent_run.set_defaults(func=cmd_agent_run)

    agent_weekly = agent_sub.add_parser("weekly", help="weekly funnel + strategy/resume review")
    agent_weekly.add_argument("--profile", default=DEFAULT_PROFILE)
    agent_weekly.add_argument("--no-ai", action="store_true")
    agent_weekly.set_defaults(func=cmd_agent_weekly)

    sub.add_parser("collect").set_defaults(func=cmd_collect)

    report_parser = sub.add_parser("report")
    report_parser.add_argument("period", choices=["daily", "weekly"])
    report_parser.set_defaults(func=cmd_report)

    app_parser = sub.add_parser("application")
    app_sub = app_parser.add_subparsers(dest="app_command", required=True)

    list_parser = app_sub.add_parser("list")
    list_parser.add_argument("--status", choices=[s.value for s in ApplicationStatus])
    list_parser.set_defaults(func=cmd_application_list)

    set_status_parser = app_sub.add_parser("set-status")
    set_status_parser.add_argument("job_id")
    set_status_parser.add_argument("status", choices=[s.value for s in ApplicationStatus])
    set_status_parser.add_argument("--notes")
    set_status_parser.set_defaults(func=cmd_application_set_status)

    letter_parser = app_sub.add_parser("generate-letter")
    letter_parser.add_argument("job_id")
    letter_parser.add_argument("--profile", default=DEFAULT_PROFILE)
    letter_parser.add_argument("--use-ai", action="store_true")
    letter_parser.set_defaults(func=cmd_application_generate_letter)

    autofill_parser = app_sub.add_parser("autofill", help="open the posting and pre-fill the form (you submit)")
    autofill_parser.add_argument("job_id")
    autofill_parser.add_argument("--profile", default=DEFAULT_PROFILE)
    autofill_parser.set_defaults(func=cmd_application_autofill)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
