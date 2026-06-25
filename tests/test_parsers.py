from pathlib import Path

from job_search.collectors.parsers import parse_indeed_email, parse_linkedin_email, parse_stepstone_email

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_stepstone_email_extracts_two_distinct_listings():
    html = (FIXTURES / "stepstone_alert_sample.html").read_text()
    jobs = parse_stepstone_email(html)

    assert len(jobs) == 2
    assert jobs[0].title == "Prozessmanager (m/w/d)"
    assert jobs[0].company == "ExampleCorp GmbH"
    assert jobs[0].location_text == "Freiburg im Breisgau"
    assert jobs[0].salary_min == 50000
    assert jobs[0].salary_max == 60000
    assert jobs[0].remote is False

    assert jobs[1].title == "Qualitätsmanager / Sustainability Lead"
    assert jobs[1].company == "GreenTech AG"
    assert jobs[1].remote is True


def test_parse_indeed_email_extracts_separate_companies():
    html = (FIXTURES / "indeed_alert_sample.html").read_text()
    jobs = parse_indeed_email(html)

    assert len(jobs) == 2
    assert jobs[0].company == "Muster Industrie GmbH"
    assert jobs[1].company == "Beispiel AG"
    assert jobs[0].location_text == "Waldkirch, Baden-Württemberg"


def test_parse_linkedin_email_extracts_listing():
    html = (FIXTURES / "linkedin_alert_sample.html").read_text()
    jobs = parse_linkedin_email(html)

    assert len(jobs) == 1
    assert jobs[0].title == "Sustainability Manager DACH"
    assert jobs[0].company == "Nordic Energy Solutions"
    assert "muttersprachlich" in jobs[0].description_snippet.lower()


def test_duplicate_links_are_deduplicated():
    html = """
    <div><a href="https://www.indeed.com/rc/clk?jk=same">Title A</a><span>Company A</span></div>
    <div><a href="https://www.indeed.com/rc/clk?jk=same">Title A</a><span>Company A</span></div>
    """
    jobs = parse_indeed_email(html)
    assert len(jobs) == 1
