"""Thin wrapper around the Anthropic API.

Everything here is optional: if ANTHROPIC_API_KEY is unset or the SDK isn't
installed, callers fall back to deterministic rule-based behaviour so the
whole tool still runs fully offline.
"""
from __future__ import annotations

import json
import os
import re
from typing import Optional

DEFAULT_MODEL = "claude-sonnet-4-6"


def available() -> bool:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def complete(prompt: str, *, system: Optional[str] = None, max_tokens: int = 1024,
             model: str = DEFAULT_MODEL) -> Optional[str]:
    """Returns the model's text, or None if the API is unavailable or errors."""
    if not available():
        return None
    try:
        import anthropic

        client = anthropic.Anthropic()
        kwargs = {"model": model, "max_tokens": max_tokens,
                  "messages": [{"role": "user", "content": prompt}]}
        if system:
            kwargs["system"] = system
        response = client.messages.create(**kwargs)
        return response.content[0].text.strip()
    except Exception:
        return None


def complete_json(prompt: str, *, system: Optional[str] = None, max_tokens: int = 1024,
                  model: str = DEFAULT_MODEL) -> Optional[dict]:
    """Like complete(), but parses a JSON object out of the response."""
    text = complete(prompt, system=system, max_tokens=max_tokens, model=model)
    if text is None:
        return None
    return _extract_json(text)


def _extract_json(text: str) -> Optional[dict]:
    # Strip ```json fences if present, then grab the first {...} block.
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    candidate = fenced.group(1) if fenced else None
    if candidate is None:
        brace = re.search(r"\{.*\}", text, re.DOTALL)
        candidate = brace.group(0) if brace else None
    if candidate is None:
        return None
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        return None
