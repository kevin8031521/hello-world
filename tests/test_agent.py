import tempfile
from pathlib import Path

from job_search.agent import assess_pending, run_daily
from job_search.db import connect, get_assessment, upsert_job
from job_search.geo import GeoCache
from job_search.models import JobListing, Recommendation, Score, ScoreBreakdown
from tests.test_scoring import make_config

PROFILE = {"name": "Jane Doe", "email": "jane@example.com", "summary": "QM professional",
           "skills": ["ISO 9001", "Lean"]}


def _seed_job(conn, title, snippet, salary=None, url="https://stepstone.de/x"):
    job = JobListing(source="stepstone", title=title, company="ACME", url=url,
                     location_text="Remote", remote=True, salary_text=salary or "",
                     salary_min=int(salary) if salary else None,
                     description_snippet=snippet)
    score = Score(job_id=job.job_id, total=80.0,
                  breakdown=ScoreBreakdown(1, 1, 1, 1, 1), matched_keywords=["Sustainability"])
    upsert_job(conn, job, score)
    return job


def test_assess_pending_assesses_and_stores(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    config = make_config()
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "jobs.db"
        with connect(db_path) as conn:
            job = _seed_job(conn, "Sustainability Manager",
                            "Unbefristete Vollzeitstelle Sustainability ESG", salary="65000")
            assessments = assess_pending(conn, config, PROFILE, GeoCache(str(Path(tmp) / "c.json")),
                                         use_llm=False)
            assert len(assessments) == 1
            stored = get_assessment(conn, job.job_id)
            assert stored is not None
            assert stored.engine == "rules"
            # Re-running should find nothing left unassessed.
            assert assess_pending(conn, config, PROFILE, GeoCache(str(Path(tmp) / "c.json")),
                                  use_llm=False) == []


def test_run_daily_drafts_letters_for_apply_jobs(monkeypatch, tmp_path):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)  # cover letters + reports write under cwd/data
    config = make_config()
    db_path = tmp_path / "jobs.db"
    with connect(db_path) as conn:
        _seed_job(conn, "Sustainability Manager",
                  "Unbefristete Vollzeitstelle Sustainability ESG Process Manager", salary="65000")

    summary = run_daily(config, PROFILE, db_path, do_collect=False, draft=True, use_llm=False)

    assert summary["assessed"] == 1
    assert summary["recommendations"]["apply"] == 1
    assert len(summary["drafts"]) == 1
    assert Path(summary["report"]).exists()
    # The drafted letter file exists and is linked in the tracker.
    assert Path(summary["drafts"][0]).exists()


def test_run_daily_no_draft_for_skip_jobs(monkeypatch, tmp_path):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    config = make_config()
    db_path = tmp_path / "jobs.db"
    with connect(db_path) as conn:
        # Low-fit job: no keyword match, no salary -> should be 'skip', no draft.
        job = JobListing(source="indeed", title="Truck Driver", company="X",
                         url="https://indeed.com/y", location_text="Remote", remote=True,
                         description_snippet="Drive trucks")
        score = Score(job_id=job.job_id, total=20.0,
                      breakdown=ScoreBreakdown(0, 1, 1, 0, 0), matched_keywords=[])
        upsert_job(conn, job, score)

    summary = run_daily(config, PROFILE, db_path, do_collect=False, draft=True, use_llm=False)
    assert summary["recommendations"].get("skip", 0) == 1
    assert summary["drafts"] == []
