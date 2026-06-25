"""Orchestrates one collection run: fetch alert emails -> parse -> score -> store."""
from __future__ import annotations

import sqlite3

from job_search.collectors.email_client import fetch_alert_emails, get_html_body
from job_search.collectors.parsers import PARSERS
from job_search.config import Config
from job_search.db import upsert_job
from job_search.geo import GeoCache
from job_search.scoring import score_job, should_exclude


def collect_and_score(config: Config, conn: sqlite3.Connection) -> dict:
    """Fetches new alert emails, parses/scores/stores listings. Returns run stats."""
    geo_cache = GeoCache()
    stats = {"emails": 0, "parsed": 0, "excluded": 0, "new": 0, "duplicate": 0, "below_threshold": 0}

    raw_emails = fetch_alert_emails(config.email, mark_seen=True)
    stats["emails"] = len(raw_emails)

    for raw in raw_emails:
        parser = PARSERS.get(raw.source)
        if not parser:
            continue
        html = get_html_body(raw)
        listings = parser(html)
        stats["parsed"] += len(listings)

        for job in listings:
            if should_exclude(job, config.search.exclude_keywords):
                stats["excluded"] += 1
                continue
            score = score_job(job, config, geo_cache)
            below = score.total < config.scoring.min_score_to_report
            inserted = upsert_job(conn, job, score, below_threshold=below)
            if not inserted:
                stats["duplicate"] += 1
            elif below:
                stats["below_threshold"] += 1
            else:
                stats["new"] += 1

    return stats
