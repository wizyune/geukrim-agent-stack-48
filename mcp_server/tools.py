"""MCP tool definitions and implementations for the Ilnaru JobFit agent."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from . import __version__
from .catalog import (
    ACCOMMODATIONS,
    AXES,
    DATASET,
    DISABILITY_TYPES,
    JOBS_BY_ID,
    MODEL_VERSION,
    ROLE_FAMILIES,
    ROLE_GROUPS,
    capacity_for,
    days_left,
    get_job,
    job_card,
    search_jobs,
    today_kst,
)
from .scoring import evaluate_job

DISABILITY_DESCRIPTIONS = {
    "visual": "Visual impairment (blind or low vision)",
    "physical": "Physical or mobility impairment",
    "hearing": "Hearing impairment (deaf or hard of hearing)",
    "speech": "Speech impairment",
    "cognitive": "Cognitive or mental-health condition",
    "chronic": "Chronic illness / internal disability",
}

ASSISTIVE_TECH_ENUM = sorted(ACCOMMODATIONS["mitigations"].keys())


def _schema(**kwargs: Any) -> dict[str, Any]:
    kwargs.setdefault("additionalProperties", False)
    return kwargs


SEARCH_INPUT = _schema(
    type="object",
    properties={
        "disability_type": {
            "type": "string",
            "enum": DISABILITY_TYPES,
            "description": "Disability type to rank and filter for. " + "; ".join(
                f"{k}: {v}" for k, v in DISABILITY_DESCRIPTIONS.items()
            ),
        },
        "work_mode": {
            "type": "string",
            "enum": ["remote", "hybrid", "onsite", "any"],
            "default": "any",
            "description": "Work arrangement. 'remote' means fully remote.",
        },
        "keyword": {
            "type": "string",
            "description": "Free-text match over title, employer, role, region and tasks (Korean or English).",
        },
        "region": {"type": "string", "description": "Region substring such as '서울', '경기' or '재택'."},
        "closing_within_days": {
            "type": "integer",
            "minimum": 1,
            "maximum": 120,
            "description": "Only postings closing within this many days.",
        },
        "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5},
        "include_closing_today": {
            "type": "boolean",
            "default": False,
            "description": "Include postings whose deadline is today. Hidden by default because they cannot usually be applied to in time.",
        },
    },
)

PROFILE_SCHEMA = _schema(
    type="object",
    description="Job seeker profile. Only disability_type is required; everything else is derived and recorded as an assumption.",
    properties={
        "disability_type": {"type": "string", "enum": DISABILITY_TYPES},
        "severity": {"type": "string", "enum": ["mild", "moderate", "severe"], "default": "moderate"},
        "assistive_tech": {
            "type": "array",
            "items": {"type": "string", "enum": ASSISTIVE_TECH_ENUM},
            "description": "Assistive technology the person already uses. Each item reduces the matching demand.",
        },
        "commute_range": {
            "type": "string",
            "enum": ["none", "under_30min", "under_60min", "any"],
            "description": "How far the person can commute.",
        },
        "experience_years": {"type": "integer", "minimum": 0, "maximum": 40, "default": 0},
        "preferred_roles": {
            "type": "array",
            "items": {"type": "string", "enum": ROLE_FAMILIES},
            "description": "Role families the person wants.",
        },
    },
    required=["disability_type"],
)

EVALUATE_INPUT = _schema(
    type="object",
    properties={
        "job_id": {"type": "string", "description": "Posting id from search_accessible_jobs, e.g. 'kb-218156'."},
        "user_profile": PROFILE_SCHEMA,
    },
    required=["job_id", "user_profile"],
)

GUIDE_INPUT = _schema(
    type="object",
    properties={
        "disability_type": {"type": "string", "enum": DISABILITY_TYPES},
        "job_role": {
            "type": "string",
            "enum": ROLE_FAMILIES,
            "description": "Role family to tailor the advice to (optional).",
        },
        "job_id": {
            "type": "string",
            "description": "Alternatively pass a posting id and the role family is read from it.",
        },
    },
    required=["disability_type"],
)

BRIEFING_INPUT = _schema(
    type="object",
    properties={
        "job_ids": {"type": "array", "items": {"type": "string"}, "description": "Postings to summarise, in order."},
        "job_list": {
            "type": "array",
            "items": {"type": "object"},
            "description": "Alternative: job cards returned by search_accessible_jobs.",
        },
        "fit_result": {
            "type": "object",
            "description": "Alternative: a single result from evaluate_job_fit to read out.",
        },
        "user_profile": PROFILE_SCHEMA,
        "language": {"type": "string", "enum": ["ko", "en"], "default": "ko"},
        "max_seconds": {"type": "integer", "minimum": 15, "maximum": 180, "default": 60},
    },
)

DETAIL_INPUT = _schema(
    type="object",
    properties={"job_id": {"type": "string"}},
    required=["job_id"],
)

TOOLS: list[dict[str, Any]] = [
    {
        "name": "search_accessible_jobs",
        "title": "Search accessible jobs",
        "description": (
            "Search ilnaru.com's disability-inclusive job catalog (KEAD postings, 2026-12 capture) and rank the "
            "results by how accessible each posting is for a given disability type. Returns compact job cards with "
            "deadline, days left, work mode, accommodation readiness and the original posting link."
        ),
        "inputSchema": SEARCH_INPUT,
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "evaluate_job_fit",
        "title": "Evaluate JobFit",
        "description": (
            "Score one posting against one profile on a 0-100 JobFit scale with six explained dimensions "
            "(sensory, physical, work mode, role, accommodation readiness, cognitive load), list hard blockers, "
            "the accommodations the posting would require, and the next action to take."
        ),
        "inputSchema": EVALUATE_INPUT,
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "get_accommodation_guide",
        "title": "Get accommodation guide",
        "description": (
            "Return practical assistive technology, workplace practices, an onboarding checklist and Korean funding "
            "routes (KEAD, NIA, employment subsidy) for a disability type, optionally tailored to a role family."
        ),
        "inputSchema": GUIDE_INPUT,
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "format_voice_briefing",
        "title": "Format voice briefing",
        "description": (
            "Turn search results or a JobFit evaluation into a short, screen-reader- and TTS-ready briefing in Korean "
            "or English, with speech settings and an estimated reading time."
        ),
        "inputSchema": BRIEFING_INPUT,
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "get_job_detail",
        "title": "Get job detail",
        "description": "Full structured record for one posting, including tasks, demand profile, branch and source links.",
        "inputSchema": DETAIL_INPUT,
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
]

TOOL_NAMES = [tool["name"] for tool in TOOLS]


class ToolError(Exception):
    """Raised for a well-formed call that cannot be executed (reported with isError)."""


# --------------------------------------------------------------------------- tools


def search_accessible_jobs(args: dict[str, Any], today: date | None = None) -> tuple[str, dict[str, Any]]:
    disability = args.get("disability_type")
    work_mode = args.get("work_mode", "any")
    limit = int(args.get("limit", 5))
    jobs, meta = search_jobs(
        disability_type=disability,
        work_mode=work_mode,
        keyword=args.get("keyword"),
        region=args.get("region"),
        closing_within_days=args.get("closing_within_days"),
        limit=limit,
        today=today,
        include_closing_today=bool(args.get("include_closing_today", False)),
    )
    ref = today or today_kst()
    cards = [job_card(job, ref, disability) for job in jobs]
    structured = {"query": meta["filters"], "total_matched": meta["total_matched"], "returned": meta["returned"], "jobs": cards, "dataset": {"version": DATASET["version"], "captured_at": DATASET["captured_at"]}, "source_note": meta["note"]}
    if not cards:
        text = "No posting matched those filters. Try removing the keyword or widening the work mode."
    else:
        lines = [f"{meta['total_matched']} posting(s) matched; showing {len(cards)} ranked by accessibility."]
        for card in cards:
            left = card["days_left"]
            when = "closes today" if left == 0 else f"D-{left}"
            lines.append(
                f"- {card['title']} / {card['employer']} / {card['work_mode']} / {card['deadline']} ({when})"
                f" / accessibility {card.get('accessibility_index', 'n/a')}/100 / id {card['job_id']}"
            )
        text = "\n".join(lines)
    return text, structured


def evaluate_job_fit(args: dict[str, Any], today: date | None = None) -> tuple[str, dict[str, Any]]:
    job_id = args.get("job_id")
    profile = args.get("user_profile")
    if not isinstance(profile, dict):
        raise ToolError("user_profile must be an object with at least disability_type")
    job = get_job(job_id) if isinstance(job_id, str) else None
    if job is None:
        raise ToolError(f"Unknown job_id '{job_id}'. Use search_accessible_jobs to get valid ids.")
    if profile.get("disability_type") not in DISABILITY_TYPES:
        raise ToolError(f"user_profile.disability_type must be one of {', '.join(DISABILITY_TYPES)}")
    result = evaluate_job(job, profile, today)
    lines = [
        f"JobFit {result['score']}/100 ({result['band_label']}) for {result['job']['title']} at {result['job']['employer']}.",
        "Dimensions: " + ", ".join(f"{d['label']} {d['score']}" for d in result["dimensions"]) + ".",
    ]
    if result["blockers"]:
        lines.append("Blockers: " + "; ".join(b["message"] for b in result["blockers"]) + ".")
    if result["accommodations_needed"]:
        lines.append("Accommodations: " + "; ".join(a["label"] for a in result["accommodations_needed"]) + ".")
    lines.append("Next: " + result["next_steps"][0])
    return "\n".join(lines), result


def get_accommodation_guide(args: dict[str, Any], today: date | None = None) -> tuple[str, dict[str, Any]]:
    disability = args.get("disability_type")
    if disability not in DISABILITY_TYPES:
        raise ToolError(f"disability_type must be one of {', '.join(DISABILITY_TYPES)}")
    role = args.get("job_role")
    job_id = args.get("job_id")
    source_job = None
    if job_id:
        source_job = get_job(job_id)
        if source_job is None:
            raise ToolError(f"Unknown job_id '{job_id}'.")
        role = role or source_job["role_family"]
    if role and role not in ROLE_FAMILIES:
        raise ToolError(f"job_role must be one of {', '.join(ROLE_FAMILIES)}")

    entry = ACCOMMODATIONS["disabilities"][disability]
    role_note = ACCOMMODATIONS["role_notes"].get(role) if role else None
    structured = {
        "disability_type": disability,
        "label": entry["label_en"],
        "label_ko": entry["label_ko"],
        "job_role": role,
        "role_note": role_note,
        "source_job": (
            {"job_id": source_job["id"], "title": source_job["title"], "employer": source_job["employer"]}
            if source_job
            else None
        ),
        "assistive_technology": entry["assistive_technology"],
        "workplace_practices": entry["workplace_practices"],
        "onboarding_checklist": entry["onboarding_checklist"],
        "funding": ACCOMMODATIONS["funding"],
        "model": MODEL_VERSION,
        "sources": entry["sources"],
    }
    lines = [f"{entry['label_en']} ({entry['label_ko']}) — workplace accommodation guide."]
    if role_note:
        lines.append(f"Role note ({role}): {role_note}")
    lines.append("Assistive technology:")
    lines.extend(f"- {item['name_en']} ({item['name_ko']}): {item['why']}" for item in entry["assistive_technology"])
    lines.append("Workplace practices:")
    lines.extend(f"- {item}" for item in entry["workplace_practices"])
    lines.append("Funding: " + "; ".join(f"{f['name_en']} ({f['name_ko']})" for f in ACCOMMODATIONS["funding"]))
    return "\n".join(lines), structured


def format_voice_briefing(args: dict[str, Any], today: date | None = None) -> tuple[str, dict[str, Any]]:
    language = args.get("language", "ko")
    if language not in ("ko", "en"):
        raise ToolError("language must be 'ko' or 'en'")
    max_seconds = int(args.get("max_seconds", 60))
    ref = today or today_kst()
    profile = args.get("user_profile") if isinstance(args.get("user_profile"), dict) else None

    fit_result = args.get("fit_result") if isinstance(args.get("fit_result"), dict) else None
    cards: list[dict[str, Any]] = []

    if fit_result:
        job = get_job(fit_result.get("job", {}).get("job_id"))
        if job is None:
            raise ToolError("fit_result.job.job_id is unknown")
        cards = [job_card(job, ref, (profile or {}).get("disability_type"))]
        cards[0]["fit_score"] = fit_result.get("score")
        cards[0]["fit_band"] = fit_result.get("band_label")
        fit_scores = {job["id"]: fit_result.get("score")}
    else:
        ids = args.get("job_ids")
        if not ids and isinstance(args.get("job_list"), list):
            ids = [c.get("job_id") for c in args["job_list"] if isinstance(c, dict)]
        if ids:
            for job_id in ids:
                job = get_job(job_id)
                if job is None:
                    raise ToolError(f"Unknown job_id '{job_id}' in job_ids.")
                cards.append(job_card(job, ref, (profile or {}).get("disability_type")))
        else:
            jobs, _meta = search_jobs(
                disability_type=(profile or {}).get("disability_type"),
                work_mode="any",
                limit=3,
                today=ref,
            )
            cards = [job_card(job, ref, (profile or {}).get("disability_type")) for job in jobs]
        fit_scores = {}

    if profile:
        for card in cards:
            job = get_job(card["job_id"])
            result = evaluate_job(job, profile, ref)
            fit_scores[card["job_id"]] = result["score"]
            card["fit_score"] = result["score"]
            card["fit_band"] = result["band_label"]
        cards.sort(key=lambda c: (-c.get("fit_score", 0), c["days_left"]))

    segments: list[dict[str, str]] = []
    if language == "ko":
        intro = "일나루 음성 브리핑입니다. 조건에 맞는 공고 " + str(len(cards)) + "건을 골랐습니다."
        if profile:
            intro += " 잡핏 점수가 높은 순서입니다."
        segments.append({"label": "intro", "text": intro})
        for index, card in enumerate(cards, start=1):
            left = card["days_left"]
            when = "오늘 마감" if left == 0 else f"{left}일 남았습니다"
            year, month, day = card["deadline"].split("-")
            deadline_text = f"{year}년 {int(month)}월 {int(day)}일 마감"
            mode = "재택근무" if card["work_mode"] == "remote" else "혼합근무" if card["work_mode"] == "hybrid" else "출근근무"
            score = f" 잡핏 {card['fit_score']}점." if "fit_score" in card else ""
            segments.append({
                "label": f"job_{index}",
                "text": f"{index}번. {card['employer']}, {card['role_label']}. {mode}이고, {deadline_text}, {when}.{score}",
            })
        action = "지원하려면 일나루에서 공고를 열고 원문 안내를 확인하세요."
        if cards and cards[0]["days_left"] <= 7:
            action = "가장 가까운 마감은 " + str(cards[0]["days_left"]) + "일 뒤입니다. 원문을 열어 서류를 확인하세요."
        segments.append({"label": "action", "text": action})
        closing = "브리핑을 마칩니다. 더 자세한 평가가 필요하면 말씀해 주세요."
        segments.append({"label": "closing", "text": closing})
    else:
        segments.append(
            {
                "label": "intro",
                "text": f"Ilnaru voice briefing. I found {len(cards)} posting(s) that match."
                + (" Highest JobFit first." if profile else ""),
            }
        )
        for index, card in enumerate(cards, start=1):
            left = card["days_left"]
            when = "closes today" if left == 0 else f"{left} day(s) left"
            mode = {"remote": "fully remote", "hybrid": "hybrid", "onsite": "on site"}[card["work_mode"]]
            score = f" JobFit {card['fit_score']} out of 100." if "fit_score" in card else ""
            segments.append(
                {
                    "label": f"job_{index}",
                    "text": f"Number {index}. {card['employer']}, {card['role_label']}, {mode}. Deadline {card['deadline']}, {when}.{score}",
                }
            )
        action = (
            "Open the posting on Ilnaru and follow the original instructions."
            if not cards or cards[0]["days_left"] > 7
            else f"The closest deadline is in {cards[0]['days_left']} day(s); open the original posting and prepare the documents."
        )
        segments.append({"label": "action", "text": action})
        segments.append({"label": "closing", "text": "End of briefing. Ask for a detailed JobFit evaluation whenever you want."})

    # Trim trailing job segments until the estimate fits max_seconds.
    def estimate(items: list[dict[str, str]], lang: str) -> int:
        chars = sum(len(item["text"]) for item in items)
        rate = 4.6 if lang == "ko" else 13.0  # characters per second
        return max(1, int(chars / rate + 0.5))

    while len(segments) > 3 and estimate(segments, language) > max_seconds:
        for i in range(len(segments) - 2, 0, -1):
            if segments[i]["label"].startswith("job_"):
                del segments[i]
                break

    kept = sum(1 for item in segments if item["label"].startswith("job_"))
    if language == "ko":
        intro = "일나루 음성 브리핑입니다. 조건에 맞는 공고 " + str(kept) + "건을 골랐습니다."
        if profile:
            intro += " 잡핏 점수가 높은 순서입니다."
    else:
        intro = f"Ilnaru voice briefing. I found {kept} posting(s) that match."
        if profile:
            intro += " Highest JobFit first."
    segments[0]["text"] = intro
    cards = cards[:kept]

    text = "\n".join(item["text"] for item in segments)
    structured = {
        "language": language,
        "text": text,
        "plain_text": " ".join(item["text"] for item in segments),
        "segments": segments,
        "est_speech_seconds": estimate(segments, language),
        "speech": {
            "lang": "ko-KR" if language == "ko" else "en-US",
            "rate": 0.95,
            "pitch": 1,
            "volume": 1,
        },
        "jobs": [
            {
                "job_id": c["job_id"],
                "title": c["title"],
                "employer": c["employer"],
                "deadline": c["deadline"],
                "days_left": c["days_left"],
                "listing_url": c["listing_url"],
                **({"fit_score": c["fit_score"]} if "fit_score" in c else {}),
            }
            for c in cards
        ],
        "a11y_notes": [
            "Sentences are short and end with a full stop so screen readers pause naturally.",
            "No abbreviations such as D-3 are spoken; deadlines are read as the number of days left.",
            "Each segment carries a label so a client can replay one part.",
        ],
        "model": MODEL_VERSION,
    }
    return text, structured


def get_job_detail(args: dict[str, Any], today: date | None = None) -> tuple[str, dict[str, Any]]:
    job = get_job(args.get("job_id", ""))
    if job is None:
        raise ToolError(f"Unknown job_id '{args.get('job_id')}'. Use search_accessible_jobs first.")
    ref = today or today_kst()
    detail = dict(job)
    detail["days_left"] = days_left(job, ref)
    detail["dataset_version"] = DATASET["version"]
    lines = [
        f"{job['title']} — {job['employer']} ({job['employer_type']})",
        f"Region: {job['region']} | Work mode: {job['work_mode']} | Employment: {job['employment_type']} | Wage: {job['wage']}",
        f"Deadline: {job['deadline']} ({detail['days_left']} day(s) left) | Branch: {job['branch']}",
        "Tasks: " + "; ".join(job["tasks"]),
        f"Demand profile: " + ", ".join(f"{axis} {job['demands'][axis]}/5" for axis in AXES),
        f"Supports: {', '.join(job['supports'])} | Accommodation readiness {job['accommodation_readiness']}/5",
        f"Listing: {job['listing_url']}" + (f" | Original: {job['original_url']}" if job.get("original_url") else " | No original URL; apply through the branch"),
    ]
    return "\n".join(lines), detail


DISPATCH = {
    "search_accessible_jobs": search_accessible_jobs,
    "evaluate_job_fit": evaluate_job_fit,
    "get_accommodation_guide": get_accommodation_guide,
    "format_voice_briefing": format_voice_briefing,
    "get_job_detail": get_job_detail,
}


def call_tool(name: str, arguments: dict[str, Any] | None, today: date | None = None) -> dict[str, Any]:
    """Execute a tool and return an MCP ``tools/call`` result object."""
    if name not in DISPATCH:
        raise KeyError(name)
    args = arguments or {}
    if not isinstance(args, dict):
        raise ToolError("arguments must be an object")
    try:
        text, structured = DISPATCH[name](args, today)
    except ToolError as exc:
        return {"content": [{"type": "text", "text": f"Error: {exc}"}], "isError": True}
    return {
        "content": [{"type": "text", "text": text}],
        "structuredContent": structured,
        "isError": False,
    }


def resources() -> list[dict[str, Any]]:
    items = [
        {
            "uri": "ilnaru://catalog",
            "name": "ilnaru catalog summary",
            "description": "Dataset metadata, filters and the list of available postings.",
            "mimeType": "application/json",
        }
    ]
    for job in JOBS_BY_ID.values():
        items.append(
            {
                "uri": f"ilnaru://jobs/{job['id']}",
                "name": job["title"],
                "description": f"{job['employer']} · {job['region']} · {job['work_mode']} · closes {job['deadline']}",
                "mimeType": "application/json",
            }
        )
    return items


def read_resource(uri: str) -> dict[str, Any]:
    if uri == "ilnaru://catalog":
        payload = {
            "dataset": DATASET,
            "count": len(JOBS_BY_ID),
            "disability_types": DISABILITY_TYPES,
            "role_families": ROLE_FAMILIES,
            "job_ids": list(JOBS_BY_ID.keys()),
        }
        return {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}
    prefix = "ilnaru://jobs/"
    if uri.startswith(prefix):
        job = get_job(uri[len(prefix):])
        if job is not None:
            return {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(job, ensure_ascii=False, indent=2)}]}
    raise KeyError(uri)


def manifest() -> dict[str, Any]:
    """Machine-readable manifest shared with the browser runtime."""
    return {
        "server": {"name": "ilnaru-jobfit-mcp", "version": __version__, "protocolVersion": "2025-06-18"},
        "model": MODEL_VERSION,
        "weights": ACCOMMODATIONS["dimension_weights"],
        "axes": AXES,
        "disability_types": DISABILITY_TYPES,
        "assistive_tech": ASSISTIVE_TECH_ENUM,
        "role_families": ROLE_FAMILIES,
        "role_groups": dict(ROLE_GROUPS),
        "mitigations": ACCOMMODATIONS["mitigations"],
        "mitigation_labels": ACCOMMODATIONS["mitigation_labels"],
        "baseline_capacity": ACCOMMODATIONS["baseline_capacity"],
        "severity_adjust": ACCOMMODATIONS["severity_adjust"],
        "limit_axes": ACCOMMODATIONS["limit_axes"],
        "disabilities": {k: {"label_en": v["label_en"], "label_ko": v["label_ko"]} for k, v in ACCOMMODATIONS["disabilities"].items()},
        "tools": TOOLS,
        "dataset": DATASET,
    }
