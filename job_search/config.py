"""Loads and validates config/config.yaml."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

DEFAULT_WEIGHTS = {
    "field_match": 0.35,
    "location": 0.25,
    "german_level": 0.15,
    "salary_transparency": 0.15,
    "contract_type": 0.10,
}


@dataclass
class CandidateConfig:
    name: str
    german_level: str
    home_location: str
    max_commute_minutes: int
    remote_ok: bool
    work_permit: bool


@dataclass
class SearchConfig:
    keywords: list[str]
    exclude_keywords: list[str] = field(default_factory=list)


@dataclass
class ScoringConfig:
    weights: dict
    min_score_to_report: float


@dataclass
class EmailConfig:
    imap_host: str
    imap_port: int
    username: str
    password_env: str
    mailbox: str
    senders: dict

    @property
    def password(self) -> str:
        pwd = os.environ.get(self.password_env)
        if not pwd:
            raise RuntimeError(
                f"Environment variable {self.password_env} is not set. "
                "Store the email app-password there before running the collector."
            )
        return pwd


@dataclass
class Config:
    candidate: CandidateConfig
    search: SearchConfig
    scoring: ScoringConfig
    email: EmailConfig

    @staticmethod
    def load(path: str | Path) -> "Config":
        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f)

        candidate = CandidateConfig(**raw["candidate"])
        search = SearchConfig(**raw["search"])

        scoring_raw = raw["scoring"]
        weights = {**DEFAULT_WEIGHTS, **scoring_raw.get("weights", {})}
        scoring = ScoringConfig(weights=weights, min_score_to_report=scoring_raw.get("min_score_to_report", 50))

        email = EmailConfig(**raw["email"])

        return Config(candidate=candidate, search=search, scoring=scoring, email=email)
