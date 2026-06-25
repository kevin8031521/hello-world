"""Core data structures shared across the job-search pipeline."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class ApplicationStatus(str, Enum):
    NEW = "new"
    REVIEWING = "reviewing"
    APPLIED = "applied"
    INTERVIEW = "interview"
    OFFER = "offer"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


def make_job_id(source: str, url: str) -> str:
    """Stable id for a listing, derived from source + canonical URL."""
    digest = hashlib.sha256(f"{source}:{url}".encode("utf-8")).hexdigest()
    return digest[:16]


@dataclass
class JobListing:
    source: str  # "stepstone" | "indeed" | "linkedin"
    title: str
    company: str
    url: str
    location_text: str = ""
    remote: bool = False
    salary_text: str = ""
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    contract_type: str = ""  # "permanent" | "temporary" | "internship" | ""
    description_snippet: str = ""
    posted_date: Optional[str] = None
    fetched_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    job_id: str = field(init=False, default="")

    def __post_init__(self) -> None:
        self.job_id = make_job_id(self.source, self.url)


@dataclass
class ScoreBreakdown:
    field_match: float
    location: float
    german_level: float
    salary_transparency: float
    contract_type: float

    def weighted_total(self, weights: dict) -> float:
        total = (
            self.field_match * weights["field_match"]
            + self.location * weights["location"]
            + self.german_level * weights["german_level"]
            + self.salary_transparency * weights["salary_transparency"]
            + self.contract_type * weights["contract_type"]
        )
        return round(total * 100, 1)


@dataclass
class Score:
    job_id: str
    total: float
    breakdown: ScoreBreakdown
    matched_keywords: list[str] = field(default_factory=list)


class Recommendation(str, Enum):
    APPLY = "apply"
    CONSIDER = "consider"
    SKIP = "skip"


@dataclass
class JobConditions:
    """Structured employment conditions extracted from a listing."""
    salary_text: str = ""
    salary_transparent: bool = False
    contract_type: str = ""  # "permanent" | "temporary" | "unknown"
    german_required: str = ""  # e.g. "B2", "C1", "native", "none stated"
    remote_arrangement: str = ""  # "remote" | "hybrid" | "onsite" | "unknown"
    working_hours: str = ""  # "full-time" | "part-time" | "shift" | ""

    @staticmethod
    def from_dict(d: dict) -> "JobConditions":
        return JobConditions(**{k: v for k, v in d.items() if k in JobConditions.__dataclass_fields__})


@dataclass
class Assessment:
    """The agent's reasoned judgement about a single job."""
    job_id: str
    suitability: float  # 0..100
    recommendation: Recommendation
    rationale: str
    conditions: JobConditions
    concerns: list[str] = field(default_factory=list)
    engine: str = "rules"  # "llm" | "rules"

    def to_dict(self) -> dict:
        return {
            "job_id": self.job_id,
            "suitability": self.suitability,
            "recommendation": self.recommendation.value,
            "rationale": self.rationale,
            "conditions": self.conditions.__dict__,
            "concerns": self.concerns,
            "engine": self.engine,
        }

    @staticmethod
    def from_dict(d: dict) -> "Assessment":
        return Assessment(
            job_id=d["job_id"],
            suitability=d["suitability"],
            recommendation=Recommendation(d["recommendation"]),
            rationale=d["rationale"],
            conditions=JobConditions.from_dict(d.get("conditions", {})),
            concerns=d.get("concerns", []),
            engine=d.get("engine", "rules"),
        )


@dataclass
class ApplicationRecord:
    job_id: str
    status: ApplicationStatus = ApplicationStatus.NEW
    applied_date: Optional[str] = None
    notes: str = ""
    cover_letter_path: Optional[str] = None
    last_updated: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
