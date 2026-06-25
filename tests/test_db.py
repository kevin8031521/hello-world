import tempfile
from pathlib import Path

from job_search.db import connect, get_jobs_fetched_after, set_application_status, upsert_job
from job_search.models import ApplicationStatus, JobListing, Score, ScoreBreakdown


def make_job(url="https://stepstone.de/x"):
    return JobListing(source="stepstone", title="Process Manager", company="X", url=url)


def make_score(job):
    return Score(job_id=job.job_id, total=80.0,
                 breakdown=ScoreBreakdown(1, 1, 1, 1, 1), matched_keywords=["Process Manager"])


def test_upsert_job_inserts_once_and_skips_duplicates():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "jobs.db"
        job = make_job()
        score = make_score(job)
        with connect(db_path) as conn:
            assert upsert_job(conn, job, score) is True
            assert upsert_job(conn, job, score) is False
            rows = conn.execute("SELECT * FROM jobs").fetchall()
            assert len(rows) == 1
            assert rows[0]["score_total"] == 80.0


def test_set_application_status_records_event_and_applied_date():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "jobs.db"
        job = make_job()
        score = make_score(job)
        with connect(db_path) as conn:
            upsert_job(conn, job, score)
            set_application_status(conn, job.job_id, ApplicationStatus.APPLIED)
            row = conn.execute("SELECT * FROM applications WHERE job_id = ?", (job.job_id,)).fetchone()
            assert row["status"] == "applied"
            assert row["applied_date"] is not None

            events = conn.execute("SELECT * FROM status_events WHERE job_id = ?", (job.job_id,)).fetchall()
            assert len(events) == 2  # new + applied


def test_get_jobs_fetched_after_filters_by_timestamp():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "jobs.db"
        job = make_job()
        score = make_score(job)
        with connect(db_path) as conn:
            upsert_job(conn, job, score)
            rows = get_jobs_fetched_after(conn, "2000-01-01T00:00:00")
            assert len(rows) == 1
            rows = get_jobs_fetched_after(conn, "2999-01-01T00:00:00")
            assert len(rows) == 0
