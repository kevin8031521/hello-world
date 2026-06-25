"""Semi-automatic application form auto-fill (human-in-the-loop).

This is the bridge for "auto data-fill when directed to the website". It opens
the application page in a real, visible browser and pre-fills the fields it can
confidently match from the candidate profile - then STOPS. It never clicks
submit. A human reviews the filled form and submits it themselves.

Why not fully automatic? Auto-submitting on StepStone/Indeed/LinkedIn (and many
company portals) violates their terms of service and risks the account being
banned; it also routinely gets CAPTCHAs and field validations wrong. Keeping a
human on the submit button is both safer and more reliable.

The field-mapping logic (map_profile_to_fields) is a pure function and unit
tested. The browser driver requires Playwright + a display and is intended to
run on the candidate's own machine, not in CI.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class FieldGuess:
    """A value to type, plus the candidate selectors/labels to match it against."""
    value: str
    # Lowercased tokens we look for in a field's name/id/label/placeholder/autocomplete.
    match_tokens: list[str]


def map_profile_to_fields(profile: dict) -> list[FieldGuess]:
    """Maps profile entries to common application-form fields. Pure / no I/O."""
    full_name = profile.get("name", "")
    first, _, last = full_name.partition(" ")
    guesses: list[FieldGuess] = []

    def add(value: str, tokens: list[str]):
        if value:
            guesses.append(FieldGuess(value=value, match_tokens=tokens))

    # Specific name fields first: a generic "name" token would otherwise also
    # match "vorname"/"nachname" and grab the full name for those fields.
    add(first, ["first name", "firstname", "given", "vorname"])
    add(last, ["last name", "lastname", "surname", "family", "nachname"])
    add(full_name, ["full name", "fullname", "name", "ihr name"])
    add(profile.get("email", ""), ["email", "e-mail", "mail"])
    add(profile.get("phone", ""), ["phone", "telephone", "tel", "telefon", "mobile", "handy"])
    add(profile.get("address", ""), ["address", "adresse", "street", "straße", "strasse"])
    add(profile.get("linkedin", ""), ["linkedin", "profil"])
    return guesses


def _field_haystack_js() -> str:
    """JS evaluated per input to build a lowercase haystack of its identifying text."""
    return """
    (el) => {
        const parts = [el.name, el.id, el.placeholder, el.getAttribute('aria-label'),
                       el.getAttribute('autocomplete')];
        let label = '';
        if (el.id) {
            const l = document.querySelector(`label[for="${el.id}"]`);
            if (l) label = l.innerText;
        }
        if (!label && el.closest('label')) label = el.closest('label').innerText;
        parts.push(label);
        return parts.filter(Boolean).join(' ').toLowerCase();
    }
    """


def prefill_application(url: str, profile: dict, *, headless: bool = False,
                        executable_path: str | None = None) -> dict:
    """Opens ``url`` and fills matching fields. Does NOT submit.

    Returns a summary dict {filled: [...], skipped: int}. Requires Playwright;
    raises RuntimeError with guidance if it isn't installed.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover - exercised only with Playwright absent
        raise RuntimeError(
            "Playwright is required for auto-fill. Install it with "
            "`pip install playwright` (the browser binary is already provided in "
            "this environment via PLAYWRIGHT_BROWSERS_PATH)."
        ) from exc

    guesses = map_profile_to_fields(profile)
    filled: list[str] = []
    skipped = 0

    with sync_playwright() as p:
        launch_kwargs = {"headless": headless}
        if executable_path:
            launch_kwargs["executable_path"] = executable_path
        browser = p.chromium.launch(**launch_kwargs)
        page = browser.new_page()
        page.goto(url, wait_until="domcontentloaded")

        inputs = page.query_selector_all("input, textarea")
        haystack_js = _field_haystack_js()
        for el in inputs:
            input_type = (el.get_attribute("type") or "text").lower()
            if input_type in ("hidden", "submit", "button", "checkbox", "radio", "file", "password"):
                continue
            haystack = el.evaluate(haystack_js)
            match = _best_match(haystack, guesses)
            if match and not el.input_value():
                el.fill(match.value)
                filled.append(match.value)
            else:
                skipped += 1

        print(f"Pre-filled {len(filled)} field(s) on {url}. "
              "Review the form and submit it yourself - this tool does not submit.")
        input("Press Enter here once you've reviewed/submitted to close the browser... ")
        browser.close()

    return {"filled": filled, "skipped": skipped}


def _best_match(haystack: str, guesses: list[FieldGuess]) -> FieldGuess | None:
    for guess in guesses:
        if any(token in haystack for token in guess.match_tokens):
            return guess
    return None
