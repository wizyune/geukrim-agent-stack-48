"""Behaviour tests for the five MCP tools on fixed dates (deterministic)."""

from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mcp_server import tools  # noqa: E402

TODAY = date(2026, 12, 13)

BLIND = {
    "disability_type": "visual",
    "severity": "severe",
    "assistive_tech": ["screen_reader"],
    "preferred_roles": ["research_survey", "admin_office"],
    "experience_years": 3,
    "commute_range": "none",
}
WHEELCHAIR = {
    "disability_type": "physical",
    "severity": "moderate",
    "assistive_tech": ["voice_input", "ergonomic_input"],
    "preferred_roles": ["admin_office"],
    "experience_years": 5,
    "commute_range": "none",
}
DEAF = {
    "disability_type": "hearing",
    "severity": "severe",
    "assistive_tech": ["captioning", "text_relay"],
    "preferred_roles": ["data_labeling"],
    "experience_years": 2,
    "commute_range": "under_60min",
}


def run(name: str, args: dict) -> dict:
    text, structured = tools.DISPATCH[name](args, TODAY)
    return {"text": text, "data": structured}


class TestSearch(unittest.TestCase):
    def test_remote_filter_and_order(self) -> None:
        out = run("search_accessible_jobs", {"work_mode": "remote", "limit": 20})
        jobs = out["data"]["jobs"]
        self.assertTrue(jobs)
        self.assertTrue(all(job["work_mode"] == "remote" for job in jobs))
        indexes = [job["accessibility_index"] for job in jobs]
        self.assertEqual(indexes, sorted(indexes, reverse=True))

    def test_disability_filter(self) -> None:
        out = run("search_accessible_jobs", {"disability_type": "hearing", "limit": 20})
        self.assertTrue(all("hearing" in job["supports"] for job in out["data"]["jobs"]))

    def test_keyword_and_closing_window(self) -> None:
        out = run("search_accessible_jobs", {"keyword": "리서치", "closing_within_days": 30})
        self.assertTrue(all(job["days_left"] <= 30 for job in out["data"]["jobs"]))
        self.assertTrue(any("리서치" in job["title"] or "리서치" in job["tasks"][0] for job in out["data"]["jobs"]))

    def test_expired_postings_excluded(self) -> None:
        out = run("search_accessible_jobs", {"limit": 20})
        self.assertTrue(all(job["days_left"] >= 0 for job in out["data"]["jobs"]))

    def test_no_match_returns_empty_list(self) -> None:
        out = run("search_accessible_jobs", {"keyword": "우주비행사", "limit": 5})
        self.assertEqual(out["data"]["jobs"], [])
        self.assertIn("No posting", out["text"])

    def test_limit_bounds(self) -> None:
        out = run("search_accessible_jobs", {"limit": 1})
        self.assertEqual(len(out["data"]["jobs"]), 1)


class TestJobFit(unittest.TestCase):
    def test_text_role_fits_a_screen_reader_user(self) -> None:
        data = run("evaluate_job_fit", {"job_id": "kb-218136", "user_profile": BLIND})["data"]
        self.assertGreaterEqual(data["score"], 85)
        self.assertEqual(data["blockers"], [])
        self.assertEqual(data["band"], "strong_match")
        self.assertEqual(data["job"]["days_left"], 10)

    def test_image_role_is_flagged_for_a_blind_user(self) -> None:
        data = run("evaluate_job_fit", {"job_id": "kb-218156", "user_profile": BLIND})["data"]
        self.assertIn("vision_load", [b["code"] for b in data["blockers"]])
        self.assertEqual(data["verdict"], "review_before_applying")
        self.assertLess(data["dimensions"][0]["score"], 60)

    def test_modality_changes_the_same_job_score(self) -> None:
        text_role = run("evaluate_job_fit", {"job_id": "kb-218136", "user_profile": BLIND})["data"]
        image_role = run("evaluate_job_fit", {"job_id": "kb-218058", "user_profile": BLIND})["data"]
        self.assertGreater(text_role["score"], image_role["score"])

    def test_wheelchair_user_blocked_by_cleaning_role(self) -> None:
        data = run("evaluate_job_fit", {"job_id": "kb-217889", "user_profile": WHEELCHAIR})["data"]
        codes = {b["code"] for b in data["blockers"]}
        self.assertIn("physical_load", codes)
        self.assertIn("commute", codes)
        self.assertLess(data["score"], 60)

    def test_deaf_user_needs_captioning_to_open_a_watching_role(self) -> None:
        unassisted = run(
            "evaluate_job_fit",
            {"job_id": "kb-218058", "user_profile": {**DEAF, "assistive_tech": []}},
        )["data"]
        self.assertIn("hearing_load", [b["code"] for b in unassisted["blockers"]])
        self.assertIn("captioning", [a["key"] for a in unassisted["accommodations_needed"]])
        assisted = run("evaluate_job_fit", {"job_id": "kb-218058", "user_profile": DEAF})["data"]
        self.assertGreater(assisted["score"], unassisted["score"])
        self.assertNotIn("hearing_load", [b["code"] for b in assisted["blockers"]])

    def test_assistive_tech_improves_fit(self) -> None:
        without = run("evaluate_job_fit", {"job_id": "kb-218136", "user_profile": {**BLIND, "assistive_tech": []}})["data"]
        with_tech = run("evaluate_job_fit", {"job_id": "kb-218136", "user_profile": BLIND})["data"]
        self.assertGreater(with_tech["score"], without["score"])

    def test_severity_changes_capacity(self) -> None:
        mild = run("evaluate_job_fit", {"job_id": "kb-218136", "user_profile": {**BLIND, "severity": "mild"}})["data"]
        severe = run("evaluate_job_fit", {"job_id": "kb-218136", "user_profile": BLIND})["data"]
        self.assertEqual(mild["profile_used"]["capacity"]["vision"], 3)
        self.assertEqual(severe["profile_used"]["capacity"]["vision"], 1)

    def test_assumptions_are_recorded(self) -> None:
        data = run("evaluate_job_fit", {"job_id": "kb-218136", "user_profile": {"disability_type": "visual"}})["data"]
        fields = {a["field"] for a in data["assumptions"]}
        self.assertIn("severity", fields)
        self.assertIn("commute_range", fields)
        self.assertIn("experience_years", fields)

    def test_deterministic(self) -> None:
        first = run("evaluate_job_fit", {"job_id": "kb-218136", "user_profile": BLIND})["data"]
        second = run("evaluate_job_fit", {"job_id": "kb-218136", "user_profile": BLIND})["data"]
        self.assertEqual(first, second)

    def test_score_is_bounded_and_weighted(self) -> None:
        for job_id in ("kb-218156", "kb-217889", "kb-218117", "kead-465c09cb94e86363"):
            data = run("evaluate_job_fit", {"job_id": job_id, "user_profile": BLIND})["data"]
            self.assertGreaterEqual(data["score"], 0)
            self.assertLessEqual(data["score"], 100)
            weighted = sum(d["score"] * d["weight"] for d in data["dimensions"]) // 100
            self.assertEqual(data["score"], weighted)


class TestGuide(unittest.TestCase):
    def test_guide_for_each_disability(self) -> None:
        for disability in ("visual", "physical", "hearing", "speech", "cognitive", "chronic"):
            data = run("get_accommodation_guide", {"disability_type": disability})["data"]
            self.assertTrue(data["assistive_technology"])
            self.assertTrue(data["workplace_practices"])
            self.assertTrue(data["funding"])
            self.assertEqual(data["disability_type"], disability)

    def test_role_note_from_job(self) -> None:
        data = run("get_accommodation_guide", {"disability_type": "visual", "job_id": "kb-218156"})["data"]
        self.assertEqual(data["job_role"], "data_labeling")
        self.assertIn("audio-described", data["role_note"])

    def test_unknown_role_rejected(self) -> None:
        with self.assertRaises(tools.ToolError):
            run("get_accommodation_guide", {"disability_type": "visual", "job_role": "astronaut"})


class TestBriefing(unittest.TestCase):
    def test_korean_briefing_shape(self) -> None:
        data = run("format_voice_briefing", {"job_ids": ["kb-218156", "kb-218136"], "language": "ko"})["data"]
        self.assertTrue(data["text"].startswith("일나루 음성 브리핑"))
        self.assertEqual(data["speech"]["lang"], "ko-KR")
        self.assertEqual(len(data["jobs"]), 2)
        self.assertTrue(all(seg["label"] for seg in data["segments"]))

    def test_profile_sorts_by_fit(self) -> None:
        data = run(
            "format_voice_briefing",
            {"job_ids": ["kb-218156", "kb-218136"], "language": "ko", "user_profile": BLIND},
        )["data"]
        self.assertEqual(data["jobs"][0]["job_id"], "kb-218136")
        self.assertEqual(data["jobs"][0]["fit_score"], 96)

    def test_screen_reader_friendly_deadlines(self) -> None:
        data = run("format_voice_briefing", {"job_ids": ["kb-218136"], "language": "ko"})["data"]
        self.assertNotIn("D-", data["text"])
        self.assertIn("일 남았습니다", data["text"])

    def test_english_and_budget(self) -> None:
        data = run(
            "format_voice_briefing",
            {"job_ids": ["kb-218156", "kb-218136", "kb-218204"], "language": "en", "max_seconds": 20},
        )["data"]
        self.assertIn("Ilnaru voice briefing", data["text"])
        self.assertLessEqual(data["est_speech_seconds"], 20)

    def test_no_ids_uses_catalog(self) -> None:
        data = run("format_voice_briefing", {"language": "en"})["data"]
        self.assertGreaterEqual(len(data["jobs"]), 1)

    def test_fit_result_input(self) -> None:
        fit = run("evaluate_job_fit", {"job_id": "kb-218136", "user_profile": BLIND})["data"]
        data = run("format_voice_briefing", {"fit_result": fit, "language": "ko"})["data"]
        self.assertIn("96", data["text"])


class TestDetail(unittest.TestCase):
    def test_detail(self) -> None:
        data = run("get_job_detail", {"job_id": "kead-c78dfa04e48af38f"})["data"]
        self.assertEqual(data["employer"], "(주) 맨파워코리아")
        self.assertEqual(data["days_left"], 1)
        self.assertIsNone(data["original_url"])


if __name__ == "__main__":
    unittest.main()
