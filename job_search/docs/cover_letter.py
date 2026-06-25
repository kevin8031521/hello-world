"""Generates a draft cover letter / application packet per job.

Produces a *draft* the human reviews and submits manually - this tool does
not auto-submit applications on StepStone/Indeed/LinkedIn.
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import yaml

from job_search.models import JobListing, Score

TEMPLATE_PATH = Path(__file__).parent / "templates" / "cover_letter_template.md"


def load_profile(path: str | Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _template_intro(job: JobListing, profile: dict) -> str:
    return (
        f"I am writing to apply for the {job.title} position at {job.company}. "
        f"{profile.get('summary', '').strip()}"
    ).strip()


def _template_skills_paragraph(job: JobListing, score: Score, profile: dict) -> str:
    skills = profile.get("skills", [])
    relevant = [s for s in skills if any(kw.lower() in s.lower() or s.lower() in kw.lower()
                                          for kw in score.matched_keywords)] or skills[:3]
    bullet_text = ", ".join(relevant)
    return (
        f"In my previous roles I have worked on {bullet_text}, which directly relates to the "
        f"requirements of this role."
    )


def _ai_tailor(job: JobListing, profile: dict) -> tuple[str, str] | None:
    """Optionally uses the candidate's own Anthropic API key to tailor the
    intro/skills paragraphs from the job description and resume summary.
    Returns None (falls back to the template) if no API key is configured
    or the call fails for any reason."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return None
    try:
        import anthropic

        client = anthropic.Anthropic(api_key=api_key)
        prompt = (
            "Write two short paragraphs (no greeting, no signature) for a German job application cover "
            "letter, in the same language as the job description below. First paragraph: why the "
            "candidate is interested in this specific role/company. Second paragraph: 2-3 concrete "
            "matching qualifications from the candidate background. Be specific, not generic.\n\n"
            f"Job title: {job.title}\nCompany: {job.company}\nJob description:\n{job.description_snippet}\n\n"
            f"Candidate background:\n{profile.get('resume_text', profile.get('summary', ''))}"
        )
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=600,
            messages=[{"role": "user", "content": prompt}],
        )
        text = response.content[0].text.strip()
        parts = [p for p in text.split("\n\n") if p.strip()]
        if len(parts) >= 2:
            return parts[0], parts[1]
        return None
    except Exception:
        return None


def generate_cover_letter(job: JobListing, score: Score, profile: dict, use_ai: bool = False) -> str:
    intro, skills_paragraph = None, None
    if use_ai:
        result = _ai_tailor(job, profile)
        if result:
            intro, skills_paragraph = result

    if intro is None:
        intro = _template_intro(job, profile)
    if skills_paragraph is None:
        skills_paragraph = _template_skills_paragraph(job, score, profile)

    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    return (
        template.replace("{{name}}", profile.get("name", ""))
        .replace("{{address}}", profile.get("address", ""))
        .replace("{{email}}", profile.get("email", ""))
        .replace("{{phone}}", profile.get("phone", ""))
        .replace("{{date}}", date.today().strftime("%d.%m.%Y"))
        .replace("{{company}}", job.company)
        .replace("{{title}}", job.title)
        .replace("{{intro_paragraph}}", intro)
        .replace("{{skills_paragraph}}", skills_paragraph)
        .replace("{{closing}}", profile.get("closing", "I look forward to hearing from you."))
    )


def save_cover_letter(text: str, job: JobListing, out_dir: str | Path = "data/applications") -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_company = "".join(c if c.isalnum() else "_" for c in job.company)[:40]
    out_path = out_dir / f"{job.job_id}_{safe_company}_cover_letter.md"
    out_path.write_text(text, encoding="utf-8")
    return out_path
