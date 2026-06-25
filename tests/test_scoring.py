from job_search.config import CandidateConfig, Config, EmailConfig, ScoringConfig, SearchConfig
from job_search.models import JobListing
from job_search.scoring import score_job, should_exclude


def make_config(**overrides) -> Config:
    candidate = CandidateConfig(
        name="Test Candidate", german_level="B2-C1", home_location="Waldkirch, Germany",
        max_commute_minutes=45, remote_ok=True, work_permit=True,
    )
    search = SearchConfig(keywords=["Process Manager", "Quality Manager", "Sustainability"],
                           exclude_keywords=["Werkstudent", "Praktikum"])
    scoring = ScoringConfig(
        weights={"field_match": 0.35, "location": 0.25, "german_level": 0.15,
                 "salary_transparency": 0.15, "contract_type": 0.10},
        min_score_to_report=50,
    )
    email = EmailConfig(imap_host="x", imap_port=993, username="x", password_env="X",
                        mailbox="INBOX", senders={})
    return Config(candidate=candidate, search=search, scoring=scoring, email=email)


def test_remote_job_with_field_match_and_salary_scores_high():
    config = make_config()
    job = JobListing(
        source="stepstone", title="Sustainability Manager", company="GreenTech AG",
        url="https://stepstone.de/x", location_text="Remote", remote=True,
        salary_text="60.000 - 70.000 EUR", salary_min=60000, salary_max=70000,
        description_snippet="unbefristete Vollzeitstelle, Sustainability reporting, ESG",
    )
    score = score_job(job, config)
    assert score.total >= 70
    assert "Sustainability" in score.matched_keywords


def test_far_away_onsite_job_scores_lower_on_location():
    config = make_config()
    job = JobListing(
        source="stepstone", title="Process Manager", company="FarCorp",
        url="https://stepstone.de/y", location_text="Basel", remote=False,
        description_snippet="Process Manager role",
    )
    score = score_job(job, config)
    assert score.breakdown.location < 0.5


def test_native_german_requirement_lowers_german_level_score():
    config = make_config()
    job = JobListing(
        source="linkedin", title="Quality Manager", company="DACH GmbH",
        url="https://linkedin.com/z", location_text="Freiburg",
        description_snippet="Muttersprachliches Deutsch erforderlich",
    )
    score = score_job(job, config)
    assert score.breakdown.german_level < 1.0


def test_exclude_keyword_flags_internship_postings():
    config = make_config()
    job = JobListing(
        source="indeed", title="Werkstudent Qualitätsmanagement", company="X",
        url="https://indeed.com/a",
    )
    assert should_exclude(job, config.search.exclude_keywords) is True


def test_no_field_match_scores_zero_on_field_match():
    config = make_config()
    job = JobListing(
        source="indeed", title="Truck Driver", company="X", url="https://indeed.com/b",
        description_snippet="Drive trucks across Germany",
    )
    score = score_job(job, config)
    assert score.breakdown.field_match == 0.0
