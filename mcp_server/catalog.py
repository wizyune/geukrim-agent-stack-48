"""Catalog of accessible job postings and accommodation knowledge.

Data comes from two JSON files (no third-party dependencies):

* ``data/jobs.json`` — postings captured from ilnaru.com, which aggregates the
  Korea Employment Agency for Persons with Disabilities (KEAD) job board.
* ``data/accommodations.json`` — the JobFit model parameters plus practical
  assistive-technology and workplace-adjustment guidance.

Posting identity (title, employer, region, work mode, deadline, wage, branch)
is taken from the public listing. The demand ratings, tasks, tools and
accommodation-readiness scores are Geukrim AI's enrichment for the JobFit
model and are labelled as such in the dataset metadata; they are not claims
about the original posting.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

DATA_DIR = Path(__file__).resolve().parent / "data"
KST = timezone(timedelta(hours=9))

with (DATA_DIR / "jobs.json").open(encoding="utf-8") as fh:
    _JOBS_DOC: dict[str, Any] = json.load(fh)
with (DATA_DIR / "accommodations.json").open(encoding="utf-8") as fh:
    ACCOMMODATIONS: dict[str, Any] = json.load(fh)

JOBS: list[dict[str, Any]] = _JOBS_DOC["jobs"]
DATASET: dict[str, Any] = _JOBS_DOC["dataset"]
JOBS_BY_ID: dict[str, dict[str, Any]] = {job["id"]: job for job in JOBS}

AXES: list[str] = ACCOMMODATIONS["axes"]
MODEL_VERSION: str = ACCOMMODATIONS["model_version"]
DISABILITY_TYPES: list[str] = list(ACCOMMODATIONS["disabilities"].keys())
ROLE_FAMILIES: list[str] = sorted({job["role_family"] for job in JOBS})

# Role families that share a skill profile (used for skill_fit).
ROLE_GROUPS: dict[str, str] = {
    "admin_office": "office",
    "research_survey": "office",
    "content_management": "office",
    "content_monitoring": "office",
    "customer_support": "service",
    "education": "service",
    "data_labeling": "tech",
    "it_development": "tech",
    "security_monitoring": "tech",
    "facility_cleaning": "hands",
    "food_service": "hands",
    "hospital_support": "hands",
    "arts_culture": "arts",
}


def today_kst() -> date:
    """Current date in Korea Standard Time."""
    return datetime.now(KST).date()


def parse_date(value: str) -> date:
    return date.fromisoformat(value)


def days_left(job: dict[str, Any], today: date | None = None) -> int:
    ref = today or today_kst()
    return (parse_date(job["deadline"]) - ref).days


def get_job(job_id: str) -> dict[str, Any] | None:
    return JOBS_BY_ID.get(job_id)


def capacity_for(disability_type: str, severity: str) -> dict[str, int]:
    """Baseline functional capacity per axis (1 low .. 5 high)."""
    base = ACCOMMODATIONS["baseline_capacity"][disability_type]
    adjust = ACCOMMODATIONS["severity_adjust"].get(severity, 0)
    limited = set(ACCOMMODATIONS["limit_axes"][disability_type])
    out: dict[str, int] = {}
    for axis in AXES:
        value = base[axis] + (adjust if axis in limited else 0)
        out[axis] = max(1, min(5, value))
    return out


def mitigations_for(assistive_tech: Iterable[str], vision_task: str = "text") -> dict[str, int]:
    """Aggregate the demand reduction each assistive technology provides.

    Vision technologies are scaled by whether the sight-dependent part of the
    role is text, image or mixed work: a screen reader turns text into speech
    but cannot describe a photo, so it earns no reduction on image-heavy roles.
    """
    table = ACCOMMODATIONS["mitigations"]
    effectiveness = ACCOMMODATIONS.get("vision_task_effectiveness", {})
    out = {axis: 0 for axis in AXES}
    for tech in assistive_tech or []:
        for axis, amount in table.get(tech, {}).items():
            if axis == "vision" and tech in effectiveness:
                ratio = effectiveness[tech].get(vision_task, 100)
                amount = (amount * ratio) // 100
            out[axis] += amount
    return out


def search_jobs(
    disability_type: str | None = None,
    work_mode: str = "any",
    keyword: str | None = None,
    region: str | None = None,
    closing_within_days: int | None = None,
    limit: int = 5,
    today: date | None = None,
    include_expired: bool = False,
    include_closing_today: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Filter and rank postings by accessibility for the given disability type."""
    from .scoring import accessibility_index

    ref = today or today_kst()
    base_cap = capacity_for(disability_type, "moderate") if disability_type else None
    needle = (keyword or "").strip().lower()
    region_needle = (region or "").strip().lower()

    matched: list[tuple[int, int, dict[str, Any]]] = []
    for job in JOBS:
        left = days_left(job, ref)
        if not include_expired and left < 0:
            continue
        if not include_closing_today and left == 0:
            continue
        if work_mode and work_mode != "any" and job["work_mode"] != work_mode:
            continue
        if disability_type and disability_type not in job["supports"]:
            continue
        if closing_within_days is not None and left > closing_within_days:
            continue
        if region_needle and region_needle not in job["region"].lower() and region_needle != "any":
            continue
        if needle:
            haystack = " ".join(
                [
                    job["title"],
                    job["employer"],
                    job["role_label"],
                    job["region"],
                    job["employer_type"],
                    " ".join(job.get("tasks", [])),
                    " ".join(job.get("tools", [])),
                ]
            ).lower()
            if needle not in haystack:
                continue
        if base_cap is None:
            accessibility = accessibility_index(job, {axis: 4 for axis in AXES})
        else:
            accessibility = accessibility_index(job, base_cap)
        matched.append((-accessibility, left, job))

    matched.sort(key=lambda row: (row[0], row[1]))
    total = len(matched)
    selected = matched[: max(1, min(limit, 20))]
    filters = {
        "disability_type": disability_type,
        "work_mode": work_mode,
        "keyword": keyword,
        "region": region,
        "closing_within_days": closing_within_days,
        "include_closing_today": include_closing_today,
    }
    meta = {
        "total_matched": total,
        "returned": len(selected),
        "filters": filters,
        "dataset": DATASET["version"],
        "captured_at": DATASET["captured_at"],
        "note": "Posting identity is from ilnaru.com; demand ratings are Geukrim AI enrichment. Apply through each original posting.",
    }
    return [row[2] for row in selected], meta


def job_card(job: dict[str, Any], today: date | None = None, disability_type: str | None = None) -> dict[str, Any]:
    """Compact, voice-friendly projection of a posting."""
    from .scoring import accessibility_index

    ref = today or today_kst()
    card: dict[str, Any] = {
        "job_id": job["id"],
        "title": job["title"],
        "employer": job["employer"],
        "employer_type": job["employer_type"],
        "role_family": job["role_family"],
        "role_label": job["role_label"],
        "vision_task": job.get("vision_task", "text"),
        "region": job["region"],
        "work_mode": job["work_mode"],
        "employment_type": job["employment_type"],
        "wage": job["wage"],
        "deadline": job["deadline"],
        "days_left": days_left(job, ref),
        "accommodation_readiness": job["accommodation_readiness"],
        "supports": list(job["supports"]),
        "listing_url": job["listing_url"],
        "original_url": job.get("original_url"),
        "branch": job["branch"],
        "tasks": list(job.get("tasks", [])),
    }
    if disability_type:
        card["accessibility_index"] = accessibility_index(job, capacity_for(disability_type, "moderate"))
    else:
        # Neutral baseline: capacity 4 on every axis, so the index ranks postings by
        # how light their demands are without assuming a disability type.
        card["accessibility_index"] = accessibility_index(job, {axis: 4 for axis in AXES})
    return card
