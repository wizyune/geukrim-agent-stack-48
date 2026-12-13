"""JobFit model: deterministic, explainable job-fit scoring for disabled seekers.

Every number is computed with integer arithmetic so the same inputs always
produce the same output (the browser runtime in ``docs/mcp-runtime.js`` is a
line-by-line port and is tested against this module).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from .catalog import (
    ACCOMMODATIONS,
    AXES,
    MODEL_VERSION,
    ROLE_GROUPS,
    capacity_for,
    days_left,
    mitigations_for,
    today_kst,
)

WEIGHTS: dict[str, int] = ACCOMMODATIONS["dimension_weights"]

# Penalty weight per axis (how much one point of unmet demand costs).
AXIS_WEIGHT = {
    "vision": 2,
    "hearing": 2,
    "speech": 1,
    "physical": 2,
    "mobility": 2,
    "cognitive": 1,
}

GAP_ACCOMMODATIONS = {
    "vision": ["screen_reader", "screen_magnifier", "ocr_scanner"],
    "hearing": ["captioning", "text_relay"],
    "speech": ["aac_device", "text_relay"],
    "physical": ["voice_input", "ergonomic_input"],
    "mobility": ["workplace_access"],
    "cognitive": ["task_checklists"],
}

EXTRA_LABELS = {
    "workplace_access": (
        "Step-free access and a desk near the entrance",
        "무단차 동선과 출입구 가까운 자리",
    ),
}

BAND_LABELS = {
    "strong_match": ("Strong match", "지원 권장"),
    "good_match": ("Good match", "지원 가능"),
    "conditional": ("Conditional", "조건 확인 필요"),
    "low_match": ("Low match", "다른 공고 권장"),
}


def clamp(value: int, low: int = 0, high: int = 100) -> int:
    return max(low, min(high, value))


def accessibility_index(job: dict[str, Any], base_cap: dict[str, int], mitigations: dict[str, int] | None = None) -> int:
    """0-100 shortcut: how accessible this posting is for the given capacity."""
    mitig = mitigations or {axis: 0 for axis in AXES}
    penalty = 0
    for axis, weight in AXIS_WEIGHT.items():
        effective = max(1, job["demands"][axis] - mitig.get(axis, 0))
        penalty += max(0, effective - base_cap[axis]) * weight
    return clamp(100 - penalty * 6)


def normalize_profile(user_profile: dict[str, Any] | None) -> dict[str, Any]:
    """Fill defaults and record every assumption that was made."""
    raw = dict(user_profile or {})
    disability_type = raw.get("disability_type") or "physical"
    severity = raw.get("severity") or "moderate"
    assumptions: list[dict[str, str]] = []

    if "severity" not in raw:
        assumptions.append({"field": "severity", "value": severity, "reason": "not provided; moderate assumed"})
    commute = raw.get("commute_range")
    if not commute:
        commute = "under_60min" if severity != "severe" else "none"
        assumptions.append(
            {"field": "commute_range", "value": commute, "reason": "not provided; derived from severity"}
        )
    experience = raw.get("experience_years")
    if experience is None:
        experience = 0
        assumptions.append({"field": "experience_years", "value": "0", "reason": "not provided"})
    tech = [t for t in (raw.get("assistive_tech") or []) if t in ACCOMMODATIONS["mitigations"]]
    unknown = [t for t in (raw.get("assistive_tech") or []) if t not in ACCOMMODATIONS["mitigations"]]
    if unknown:
        assumptions.append(
            {
                "field": "assistive_tech",
                "value": ", ".join(unknown),
                "reason": "not in the assistive-technology catalogue; ignored",
            }
        )
    preferred = [r for r in (raw.get("preferred_roles") or []) if r in ROLE_GROUPS]
    return {
        "disability_type": disability_type,
        "severity": severity,
        "assistive_tech": tech,
        "commute_range": commute,
        "experience_years": int(experience),
        "preferred_roles": preferred,
        "capacity_overrides": raw.get("capacity_overrides") or {},
        "language": raw.get("language", "ko"),
        "assumptions": assumptions,
    }


def _skill_fit(job: dict[str, Any], profile: dict[str, Any]) -> tuple[int, str]:
    role = job["role_family"]
    preferred = profile["preferred_roles"]
    if role in preferred:
        base, reason = 90, f"{job['role_label']} is one of the roles you asked for"
    elif any(ROLE_GROUPS.get(r) == ROLE_GROUPS.get(role) for r in preferred):
        base, reason = 76, f"{job['role_label']} is close to the roles you asked for"
    else:
        base, reason = 66, f"{job['role_label']} is outside the roles you asked for"
    score = clamp(base + min(profile["experience_years"], 8))
    if profile["experience_years"]:
        reason += f"; +{min(profile['experience_years'], 8)} for experience"
    return score, reason


def _work_mode_fit(job: dict[str, Any], profile: dict[str, Any]) -> tuple[int, str]:
    commute = profile["commute_range"]
    mode = job["work_mode"]
    if mode == "remote":
        return 100, "Fully remote — no commute"
    if mode == "hybrid":
        table = {"none": 45, "under_30min": 96, "under_60min": 90, "any": 94}
        return table[commute], f"Hybrid — part of the week on site (commute: {commute})"
    table = {"none": 15, "under_30min": 96, "under_60min": 82, "any": 88}
    score = table[commute]
    if profile["severity"] == "severe":
        score = max(10, score - 8)
    return score, f"On site every day (commute: {commute})"


def evaluate_job(job: dict[str, Any], user_profile: dict[str, Any] | None, today: date | None = None) -> dict[str, Any]:
    """Score one posting against one profile and explain every dimension."""
    profile = normalize_profile(user_profile)
    cap = capacity_for(profile["disability_type"], profile["severity"])
    for axis, value in profile["capacity_overrides"].items():
        if axis in cap:
            value = int(value)
            if 1 <= value <= 5:
                cap[axis] = value
                profile["assumptions"].append(
                    {"field": f"capacity.{axis}", "value": str(value), "reason": "explicit capacity override"}
                )
    mitig = mitigations_for(profile["assistive_tech"], job.get("vision_task", "text"))
    demand = job["demands"]

    effective = {axis: max(1, demand[axis] - mitig.get(axis, 0)) for axis in AXES}
    gaps = {axis: max(0, effective[axis] - cap[axis]) for axis in AXES}

    sensory_gap = AXIS_WEIGHT["vision"] * gaps["vision"] + AXIS_WEIGHT["hearing"] * gaps["hearing"] + AXIS_WEIGHT["speech"] * gaps["speech"]
    physical_gap = AXIS_WEIGHT["physical"] * gaps["physical"] + AXIS_WEIGHT["mobility"] * gaps["mobility"]
    sensory = clamp(100 - 14 * sensory_gap)
    physical = clamp(100 - 15 * physical_gap)
    cognitive = clamp(100 - 18 * gaps["cognitive"])
    skill, skill_note = _skill_fit(job, profile)
    mode_score, mode_note = _work_mode_fit(job, profile)
    accommodation = clamp(50 + 10 * int(job["accommodation_readiness"]))

    dimensions = [
        {
            "key": "sensory",
            "label": "Sensory fit",
            "score": sensory,
            "weight": WEIGHTS["sensory"],
            "note": _sensory_note(gaps, effective, cap, profile["assistive_tech"]),
        },
        {
            "key": "physical",
            "label": "Physical fit",
            "score": physical,
            "weight": WEIGHTS["physical"],
            "note": _physical_note(gaps, effective, cap),
        },
        {
            "key": "work_mode",
            "label": "Work mode fit",
            "score": mode_score,
            "weight": WEIGHTS["work_mode"],
            "note": mode_note,
        },
        {
            "key": "skill",
            "label": "Role fit",
            "score": skill,
            "weight": WEIGHTS["skill"],
            "note": skill_note,
        },
        {
            "key": "accommodation",
            "label": "Accommodation readiness",
            "score": accommodation,
            "weight": WEIGHTS["accommodation"],
            "note": f"Employer/role readiness {job['accommodation_readiness']}/5 — {job['accommodation_notes']}",
        },
        {
            "key": "cognitive",
            "label": "Cognitive load fit",
            "score": cognitive,
            "weight": WEIGHTS["cognitive"],
            "note": f"Cognitive demand {demand['cognitive']}/5 against capacity {cap['cognitive']}/5",
        },
    ]

    total = sum(d["score"] * d["weight"] for d in dimensions)
    score = total // 100
    band = "strong_match" if score >= 85 else "good_match" if score >= 70 else "conditional" if score >= 55 else "low_match"

    blockers = _blockers(job, gaps, profile)
    accommodations = _accommodations_needed(job, gaps, profile)
    verdict = "review_before_applying" if blockers else band
    band_label, band_label_ko = BAND_LABELS[band]

    left = days_left(job, today)
    next_steps = []
    if blockers:
        next_steps.append(
            f"Ask {job['branch']} whether the flagged requirement can be adjusted before you apply."
        )
    next_steps.append(
        "Apply through the original posting." if job.get("original_url") else
        f"Apply through {job['branch']} (referral — this posting has no original URL)."
    )
    if any(g > 0 for g in gaps.values()):
        next_steps.append("Request the accommodation list in writing before the interview.")
    if left <= 7:
        next_steps.append(f"Closing in {left} day(s) — apply this week.")

    return {
        "model": MODEL_VERSION,
        "job": {
            "job_id": job["id"],
            "title": job["title"],
            "employer": job["employer"],
            "role_label": job["role_label"],
            "region": job["region"],
            "work_mode": job["work_mode"],
            "deadline": job["deadline"],
            "days_left": left,
            "listing_url": job["listing_url"],
        },
        "profile_used": {
            "disability_type": profile["disability_type"],
            "severity": profile["severity"],
            "assistive_tech": profile["assistive_tech"],
            "commute_range": profile["commute_range"],
            "experience_years": profile["experience_years"],
            "preferred_roles": profile["preferred_roles"],
            "capacity": cap,
        },
        "score": score,
        "band": band,
        "band_label": band_label,
        "band_label_ko": band_label_ko,
        "verdict": verdict,
        "dimensions": dimensions,
        "blockers": blockers,
        "accommodations_needed": accommodations,
        "next_steps": next_steps,
        "assumptions": profile["assumptions"],
        "explain": (
            f"{score}/100 — {band_label.lower()}. "
            f"Sensory {sensory}, physical {physical}, work mode {mode_score}, "
            f"accommodation {accommodation}."
        ),
    }


def _sensory_note(gaps, effective, cap, tech) -> str:
    parts = []
    for axis, label in (("vision", "vision"), ("hearing", "hearing"), ("speech", "speech")):
        if gaps[axis]:
            parts.append(f"{label} demand {effective[axis]}/5 vs capacity {cap[axis]}/5")
    if not parts:
        used = ", ".join(tech) if tech else "no assistive technology declared"
        return f"Demand within capacity with {used}"
    return "; ".join(parts)


def _physical_note(gaps, effective, cap) -> str:
    parts = []
    if gaps["physical"]:
        parts.append(f"physical demand {effective['physical']}/5 vs capacity {cap['physical']}/5")
    if gaps["mobility"]:
        parts.append(f"mobility demand {effective['mobility']}/5 vs capacity {cap['mobility']}/5")
    return "; ".join(parts) if parts else "Physical and mobility demand within capacity"


def _blockers(job: dict[str, Any], gaps: dict[str, int], profile: dict[str, Any]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    messages = {
        "vision": "Sight-dependent tasks exceed available vision support",
        "hearing": "Listening-dependent tasks exceed available hearing support",
        "speech": "Speaking-dependent tasks exceed available speech support",
        "physical": "Physical workload exceeds current capacity",
        "mobility": "Mobility demand exceeds current capacity",
        "cognitive": "Cognitive load exceeds current capacity",
    }
    for axis, message in messages.items():
        gap = gaps[axis]
        if axis == "physical":
            # Standing, carrying and moving around wear on each other: judge the
            # physical demand together with the mobility demand.
            gap = gaps["physical"] + gaps["mobility"]
        if gap >= 2:
            out.append({"code": f"{axis}_load", "message": message, "gap": str(gap)})
    if job["work_mode"] == "onsite" and profile["commute_range"] == "none":
        out.append(
            {
                "code": "commute",
                "message": "On-site role, but no commuting is possible with the current profile",
                "gap": "n/a",
            }
        )
    return out


def _accommodations_needed(job: dict[str, Any], gaps: dict[str, int], profile: dict[str, Any]) -> list[dict[str, str]]:
    labels = ACCOMMODATIONS["mitigation_labels"]
    already = set(profile["assistive_tech"])
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for axis in AXES:
        if gaps[axis] <= 0:
            continue
        for key in GAP_ACCOMMODATIONS[axis]:
            if key in seen or key in already:
                continue
            seen.add(key)
            if key in EXTRA_LABELS:
                label_en, label_ko = EXTRA_LABELS[key]
            else:
                label_en = labels[key]
                label_ko = ""
            out.append(
                {
                    "key": key,
                    "label": label_en,
                    "label_ko": label_ko,
                    "for_axis": axis,
                    "reason": f"covers a {gaps[axis]}-point {axis} gap in this posting",
                }
            )
    if out and int(job["accommodation_readiness"]) <= 2:
        out.append(
            {
                "key": "confirm_with_employer",
                "label": "Confirm adjustments with the employer before applying",
                "label_ko": "지원 전 사업주와 조정 가능 여부 확인",
                "for_axis": "general",
                "reason": "this posting shows low accommodation readiness",
            }
        )
    return out[:5]
