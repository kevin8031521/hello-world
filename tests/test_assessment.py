from job_search.assessment import _extract_conditions, assess_job
from job_search.models import JobListing, Recommendation
from tests.test_scoring import make_config


def test_extract_conditions_permanent_remote_fulltime():
    job = JobListing(
        source="stepstone", title="Sustainability Manager", company="GreenTech",
        url="https://stepstone.de/x", location_text="Remote", remote=True,
        salary_text="60.000 - 70.000 EUR", salary_min=60000, salary_max=70000,
        description_snippet="Unbefristete Vollzeitstelle, B2 Deutsch erwünscht",
    )
    c = _extract_conditions(job)
    assert c.contract_type == "permanent"
    assert c.remote_arrangement == "remote"
    assert c.working_hours == "full-time"
    assert c.salary_transparent is True
    assert c.german_required == "B2"


def test_extract_conditions_temporary_shift_native_german():
    job = JobListing(
        source="indeed", title="Werkstudent QM", company="X", url="https://indeed.com/y",
        location_text="Freiburg",
        description_snippet="Befristet, Wechselschicht, muttersprachliches Deutsch erforderlich",
    )
    c = _extract_conditions(job)
    assert c.contract_type == "temporary"
    assert c.working_hours == "shift"
    assert c.german_required == "native"
    assert c.salary_transparent is False


def test_rules_assessment_strong_job_recommends_apply():
    config = make_config()
    job = JobListing(
        source="stepstone", title="Sustainability Manager", company="GreenTech",
        url="https://stepstone.de/z", location_text="Remote", remote=True,
        salary_text="65.000 EUR", salary_min=65000, salary_max=65000,
        description_snippet="Unbefristete Vollzeitstelle, Sustainability reporting, ESG, Process Manager",
    )
    a = assess_job(job, config, use_llm=False)
    assert a.engine == "rules"
    assert a.recommendation == Recommendation.APPLY
    assert a.suitability >= 70
    assert a.concerns == []


def test_rules_assessment_flags_missing_salary_and_temp():
    config = make_config()
    job = JobListing(
        source="indeed", title="Sustainability Werkstudent", company="X",
        url="https://indeed.com/w", location_text="Remote", remote=True,
        description_snippet="Werkstudent Sustainability, befristet",
    )
    a = assess_job(job, config, use_llm=False)
    assert any("salary" in c.lower() for c in a.concerns)
    assert any("temporary" in c.lower() or "junior" in c.lower() for c in a.concerns)


def test_assess_job_without_api_key_uses_rules(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    config = make_config()
    job = JobListing(source="indeed", title="Process Manager", company="X",
                     url="https://indeed.com/a", location_text="Freiburg",
                     description_snippet="Process Manager, unbefristet")
    a = assess_job(job, config)
    assert a.engine == "rules"
