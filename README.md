# Job search automation (Freiburg / Waldkirch area)

A local tool that helps reduce the manual grind of job hunting on
StepStone, Indeed and LinkedIn: it reads the job-alert emails you already
receive, scores each listing against your criteria, tracks applications,
and generates daily/weekly reports plus draft cover letters.

**What it does NOT do:** scrape StepStone/Indeed/LinkedIn directly, or
auto-submit applications on those sites. Both would risk violating those
platforms' terms of service and getting the account flagged. Instead it
reads the alert *emails* you opted into, and drafts cover letters for a
human to review and submit by hand.

## How it works

1. **Collect** — connects to your inbox over IMAP and parses unread
   StepStone/Indeed/LinkedIn job-alert emails into structured listings.
2. **Score** — rates each listing 0-100 against your criteria: field/keyword
   match, commute distance or remote, German-language requirement, salary
   transparency, contract type (see `config/config.example.yaml`).
3. **Track** — stores listings and application status
   (new → reviewing → applied → interview → offer/rejected) in a local
   SQLite database (`data/jobs.db`).
4. **Report** — `report daily` writes a Markdown digest of new matches;
   `report weekly` writes a funnel summary plus rule-based suggestions
   (e.g. "5 applications, 0 interviews → resume probably isn't passing
   the first screen").
5. **Draft documents** — `application generate-letter` fills a cover
   letter template from `config/profile.yaml`; with `--use-ai` and an
   `ANTHROPIC_API_KEY` set, it asks Claude to tailor the intro/skills
   paragraphs to the specific job description.

## Setup

```bash
pip install -r requirements.txt
cp config/config.example.yaml config/config.yaml      # edit with real criteria
cp config/profile.example.yaml config/profile.yaml     # edit with real resume info
```

1. **Set up job alerts** on StepStone/Indeed/LinkedIn for the desired
   keywords and location, delivered to an email account you control.
2. **Create an app password** for that mailbox (e.g. Gmail App Passwords,
   since most providers block plain-password IMAP login) and export it:
   ```bash
   export JOBSEARCH_EMAIL_PASSWORD="..."
   ```
3. Adjust `config/config.yaml`'s `email.senders` if the alert emails come
   from different addresses than the defaults.

## Usage

```bash
python -m job_search.cli collect                 # fetch + score new alert emails
python -m job_search.cli report daily             # new matches digest
python -m job_search.cli report weekly            # funnel + suggestions
python -m job_search.cli application list
python -m job_search.cli application list --status applied
python -m job_search.cli application set-status <job_id> applied --notes "applied via StepStone"
python -m job_search.cli application generate-letter <job_id> [--use-ai]
```

Wire `collect` + `report daily` into a daily cron job, and `report weekly`
into a weekly one:

```cron
0 7 * * *  cd /path/to/repo && python -m job_search.cli collect && python -m job_search.cli report daily
0 8 * * 1  cd /path/to/repo && python -m job_search.cli report weekly
```

## Known limitations / next steps

- **Email parsers are heuristic.** StepStone/Indeed/LinkedIn alert email
  HTML changes over time and varies by region. The parsers in
  `job_search/collectors/parsers.py` work against the sample structure in
  `tests/fixtures/`; once you see your family member's real alert emails,
  use `job_search.collectors.parsers.dump_blocks(html, source)` to inspect
  what's being extracted and adjust the regexes/markers if matches come up
  empty or wrong.
- **Geocoding** uses a small built-in table for towns near
  Freiburg/Waldkirch, falling back to Nominatim (OpenStreetMap) for
  anything else, cached to `data/geocode_cache.json` to respect its usage
  policy.
- **Auto-fill on the job sites themselves and full deployment automation
  are intentionally out of scope** for the ToS reasons above — the
  cover-letter draft is the hand-off point to a human.
