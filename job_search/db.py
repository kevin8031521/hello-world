"""SQLite-backed tracker for job listings and applications."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator, Optional

from job_search.models import Assessment, ApplicationStatus, JobListing, Score

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    url TEXT NOT NULL,
    location_text TEXT,
    remote INTEGER,
    salary_text TEXT,
    salary_min INTEGER,
    salary_max INTEGER,
    contract_type TEXT,
    description_snippet TEXT,
    posted_date TEXT,
    fetched_at TEXT NOT NULL,
    score_total REAL,
    score_breakdown_json TEXT,
    matched_keywords TEXT,
    below_threshold INTEGER DEFAULT 0,
    assessed INTEGER DEFAULT 0,
    assessment_json TEXT,
    recommendation TEXT
);

CREATE TABLE IF NOT EXISTS applications (
    job_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    applied_date TEXT,
    notes TEXT,
    cover_letter_path TEXT,
    last_updated TEXT NOT NULL,
    FOREIGN KEY (job_id) REFERENCES jobs(job_id)
);

CREATE TABLE IF NOT EXISTS status_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    status TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    FOREIGN KEY (job_id) REFERENCES jobs(job_id)
);
"""


@contextmanager
def connect(db_path: str | Path) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def upsert_job(conn: sqlite3.Connection, job: JobListing, score: Optional[Score] = None,
               below_threshold: bool = False) -> bool:
    """Insert a job if new. Returns True if it was newly inserted.

    ``below_threshold`` records listings that scored under the report cutoff
    instead of discarding them, so the weekly review can reason about what was
    filtered out and the user can audit the agent's calls.
    """
    existing = conn.execute("SELECT 1 FROM jobs WHERE job_id = ?", (job.job_id,)).fetchone()
    if existing:
        return False

    score_total = score.total if score else None
    breakdown_json = None
    matched_keywords = None
    if score:
        import json

        breakdown_json = json.dumps(score.breakdown.__dict__)
        matched_keywords = ",".join(score.matched_keywords)

    conn.execute(
        """
        INSERT INTO jobs (
            job_id, source, title, company, url, location_text, remote,
            salary_text, salary_min, salary_max, contract_type,
            description_snippet, posted_date, fetched_at,
            score_total, score_breakdown_json, matched_keywords, below_threshold
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            job.job_id, job.source, job.title, job.company, job.url, job.location_text,
            int(job.remote), job.salary_text, job.salary_min, job.salary_max, job.contract_type,
            job.description_snippet, job.posted_date, job.fetched_at,
            score_total, breakdown_json, matched_keywords, int(below_threshold),
        ),
    )
    conn.execute(
        "INSERT INTO applications (job_id, status, last_updated) VALUES (?, ?, ?)",
        (job.job_id, ApplicationStatus.NEW.value, datetime.now().isoformat(timespec="seconds")),
    )
    conn.execute(
        "INSERT INTO status_events (job_id, status, timestamp) VALUES (?, ?, ?)",
        (job.job_id, ApplicationStatus.NEW.value, datetime.now().isoformat(timespec="seconds")),
    )
    return True


def get_jobs_fetched_after(conn: sqlite3.Connection, since_iso: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM jobs WHERE fetched_at >= ? ORDER BY score_total DESC", (since_iso,)
    ).fetchall()


def set_application_status(conn: sqlite3.Connection, job_id: str, status: ApplicationStatus,
                             notes: Optional[str] = None) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    applied_date = now if status == ApplicationStatus.APPLIED else None
    row = conn.execute("SELECT applied_date FROM applications WHERE job_id = ?", (job_id,)).fetchone()
    if row and row["applied_date"]:
        applied_date = row["applied_date"]

    conn.execute(
        """
        UPDATE applications
        SET status = ?, last_updated = ?, notes = COALESCE(?, notes),
            applied_date = COALESCE(applied_date, ?)
        WHERE job_id = ?
        """,
        (status.value, now, notes, applied_date, job_id),
    )
    conn.execute(
        "INSERT INTO status_events (job_id, status, timestamp) VALUES (?, ?, ?)",
        (job_id, status.value, now),
    )


def set_cover_letter_path(conn: sqlite3.Connection, job_id: str, path: str) -> None:
    conn.execute(
        "UPDATE applications SET cover_letter_path = ?, last_updated = ? WHERE job_id = ?",
        (path, datetime.now().isoformat(timespec="seconds"), job_id),
    )


def list_applications(conn: sqlite3.Connection, status: Optional[ApplicationStatus] = None) -> list[sqlite3.Row]:
    if status:
        return conn.execute(
            """
            SELECT j.*, a.status, a.applied_date, a.notes, a.cover_letter_path
            FROM jobs j JOIN applications a ON j.job_id = a.job_id
            WHERE a.status = ?
            ORDER BY a.last_updated DESC
            """,
            (status.value,),
        ).fetchall()
    return conn.execute(
        """
        SELECT j.*, a.status, a.applied_date, a.notes, a.cover_letter_path
        FROM jobs j JOIN applications a ON j.job_id = a.job_id
        ORDER BY a.last_updated DESC
        """
    ).fetchall()


def get_status_events_since(conn: sqlite3.Connection, since_iso: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM status_events WHERE timestamp >= ? ORDER BY timestamp", (since_iso,)
    ).fetchall()


def store_assessment(conn: sqlite3.Connection, assessment: Assessment) -> None:
    import json

    conn.execute(
        "UPDATE jobs SET assessed = 1, assessment_json = ?, recommendation = ? WHERE job_id = ?",
        (json.dumps(assessment.to_dict()), assessment.recommendation.value, assessment.job_id),
    )


def get_assessment(conn: sqlite3.Connection, job_id: str) -> Optional[Assessment]:
    import json

    row = conn.execute("SELECT assessment_json FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
    if not row or not row["assessment_json"]:
        return None
    return Assessment.from_dict(json.loads(row["assessment_json"]))


def get_unassessed_jobs(conn: sqlite3.Connection, include_below_threshold: bool = False) -> list[sqlite3.Row]:
    query = "SELECT * FROM jobs WHERE assessed = 0"
    if not include_below_threshold:
        query += " AND below_threshold = 0"
    return conn.execute(query + " ORDER BY score_total DESC").fetchall()


def row_to_job(row: sqlite3.Row) -> JobListing:
    """Reconstructs a JobListing from a jobs-table row."""
    return JobListing(
        source=row["source"], title=row["title"], company=row["company"], url=row["url"],
        location_text=row["location_text"] or "", remote=bool(row["remote"]),
        salary_text=row["salary_text"] or "", salary_min=row["salary_min"], salary_max=row["salary_max"],
        contract_type=row["contract_type"] or "", description_snippet=row["description_snippet"] or "",
    )
