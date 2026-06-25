# Job search assistant agent (Freiburg / Waldkirch area)

An autonomous job-search assistant that takes over the manual grind of
hunting on StepStone, Indeed and LinkedIn. One command — `agent run` —
does the full daily cycle: reads the job-alert emails you already receive,
**reasons about each listing** against your criteria, extracts the
conditions/compensation, tracks everything, writes you a briefing of what
to apply to and *why*, and auto-drafts cover letters for the strong
matches. A weekly run reviews your funnel and suggests how to improve the
resume and strategy.

**What it does NOT do:** scrape StepStone/Indeed/LinkedIn directly, or
auto-submit applications on those sites. Both would risk violating those
platforms' terms of service and getting the account banned. Instead it
reads the alert *emails* you opted into, and stops at a reviewable draft
(or a pre-filled form you submit yourself — see Auto-fill below).

## The agent cycle

`python -m job_search.cli agent run` performs, end to end:

1. **Collect** — connects to your inbox over IMAP and parses unread
   StepStone/Indeed/LinkedIn job-alert emails into structured listings.
   Listings below the score threshold are kept (flagged), not discarded,
   so the weekly review can reason about what was filtered out.
2. **Assess** — the reasoning layer judges each new listing: a suitability
   score, an **apply / consider / skip** recommendation, a plain-language
   rationale, extracted conditions (salary transparency, contract type,
   German level required, remote/onsite, hours), and concerns. With
   `ANTHROPIC_API_KEY` set it uses Claude; otherwise it falls back to a
   deterministic rule-based engine so it still runs fully offline.
3. **Track** — stores listings, assessments and application status
   (new → reviewing → applied → interview → offer/rejected) in a local
   SQLite database (`data/jobs.db`).
4. **Brief** — writes a daily Markdown briefing sorted by recommendation,
   with the rationale and conditions for each role.
5. **Draft** — auto-drafts a cover letter for every role it recommends
   applying to (template-based, or Claude-tailored with `--use-ai`).

`agent weekly` adds a funnel summary plus rule-based suggestions and, when
the API key is set, an AI strategy/resume review based on your rejections.

The individual steps are also exposed as standalone commands (`collect`,
`report`, `application ...`) if you want to run them piecemeal.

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
4. *(Optional, recommended)* Set `ANTHROPIC_API_KEY` to enable reasoned LLM
   assessment and AI-tailored cover letters / resume review. Without it the
   agent uses its rule-based engine.

## Usage

The one command that does everything:

```bash
python -m job_search.cli agent run        # collect → assess → brief → draft
python -m job_search.cli agent weekly      # funnel + strategy/resume review
```

Useful flags on `agent run`: `--no-collect` (assess/report only, skip email
fetch), `--no-draft` (don't write cover letters), `--no-ai` (force the
offline rule-based engine).

Individual steps and the application tracker:

```bash
python -m job_search.cli collect                  # fetch + score new alert emails
python -m job_search.cli report daily             # briefing only
python -m job_search.cli report weekly
python -m job_search.cli application list [--status applied]
python -m job_search.cli application set-status <job_id> applied --notes "applied via StepStone"
python -m job_search.cli application generate-letter <job_id> [--use-ai]
python -m job_search.cli application autofill <job_id>   # open posting + pre-fill form (you submit)
```

Wire the daily and weekly cycles into cron:

```cron
0 7 * * *  cd /path/to/repo && python -m job_search.cli agent run
0 8 * * 1  cd /path/to/repo && python -m job_search.cli agent weekly
```

## Auto-fill (semi-automatic, human-in-the-loop)

`application autofill <job_id>` opens the posting's application page in a
real browser and pre-fills the fields it can confidently match from your
profile (name, email, phone, address, …), then **stops** — you review and
click submit. It never auto-submits: that would violate the job sites' ToS
and routinely trips CAPTCHAs/validation. Requires Playwright and a display,
so run it on your own machine. The field-matching logic is in
`job_search/autofill.py`.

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
- **The rule-based engine is a fallback, not the star.** Offline it scores
  on keyword overlap and German town distances; the reasoned
  apply/consider/skip judgement and resume review are much stronger with
  `ANTHROPIC_API_KEY` set.
- **Auto-submitting on the job sites and headless mass-application are
  intentionally out of scope** for the ToS/ban reasons above. The agent
  stops at a reviewable draft or a pre-filled form — a human always presses
  submit.

## Architecture

```
collectors/   IMAP fetch + per-site alert-email parsers
scoring.py    deterministic weighted score (field/location/german/salary/contract)
assessment.py reasoning layer → apply/consider/skip + rationale + conditions (LLM or rules)
agent.py      orchestrator: run_daily / run_weekly
db.py         SQLite tracker (jobs, applications, status history, assessments)
reports/      daily briefing + weekly funnel/strategy review
docs/         cover-letter drafting (template or AI-tailored)
autofill.py   semi-automatic browser form pre-fill
llm.py        optional Anthropic wrapper (no-ops cleanly when no API key)
```

## Tests

```bash
python -m pytest tests/ -q
```

All tests run fully offline (no network, no API key) — the LLM paths are
exercised through their rule-based fallbacks.
