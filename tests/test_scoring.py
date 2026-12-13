"""JobFit model invariants."""

from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mcp_server import catalog, scoring  # noqa: E402

TODAY = date(2026, 12, 13)
JOB = catalog.get_job("kb-218136")


class TestModel(unittest.TestCase):
    def test_clamp(self) -> None:
        self.assertEqual(scoring.clamp(-5), 0)
        self.assertEqual(scoring.clamp(105), 100)
        self.assertEqual(scoring.clamp(42), 42)

    def test_capacity_is_clamped_to_1_5(self) -> None:
        for disability in catalog.DISABILITY_TYPES:
            for severity in ("mild", "moderate", "severe"):
                cap = catalog.capacity_for(disability, severity)
                for value in cap.values():
                    self.assertTrue(1 <= value <= 5)

    def test_severity_lowers_the_limiting_axis(self) -> None:
        mild = catalog.capacity_for("visual", "mild")["vision"]
        moderate = catalog.capacity_for("visual", "moderate")["vision"]
        severe = catalog.capacity_for("visual", "severe")["vision"]
        self.assertGreater(mild, moderate)
        self.assertGreater(moderate, severe)

    def test_mitigation_is_scaled_by_task_modality(self) -> None:
        text_mitigation = catalog.mitigations_for(["screen_reader"], "text")["vision"]
        mixed_mitigation = catalog.mitigations_for(["screen_reader"], "mixed")["vision"]
        image_mitigation = catalog.mitigations_for(["screen_reader"], "image")["vision"]
        self.assertGreater(text_mitigation, mixed_mitigation)
        self.assertEqual(image_mitigation, 0)

    def test_accessibility_index_is_monotonic_in_demand(self) -> None:
        base = catalog.capacity_for("visual", "moderate")
        light = dict(JOB, demands={**JOB["demands"], "vision": 2})
        heavy = dict(JOB, demands={**JOB["demands"], "vision": 5})
        self.assertGreater(scoring.accessibility_index(light, base), scoring.accessibility_index(heavy, base))

    def test_accessibility_index_bounds(self) -> None:
        base = catalog.capacity_for("physical", "severe")
        for job in catalog.JOBS:
            value = scoring.accessibility_index(job, base)
            self.assertTrue(0 <= value <= 100)

    def test_profile_overrides_are_honoured(self) -> None:
        result = scoring.evaluate_job(
            JOB,
            {"disability_type": "visual", "capacity_overrides": {"vision": 5}},
            TODAY,
        )
        self.assertEqual(result["profile_used"]["capacity"]["vision"], 5)
        self.assertIn("capacity.vision", {a["field"] for a in result["assumptions"]})

    def test_unknown_assistive_tech_is_reported_not_crashing(self) -> None:
        result = scoring.evaluate_job(JOB, {"disability_type": "visual", "assistive_tech": ["jetpack"]}, TODAY)
        self.assertEqual(result["profile_used"]["assistive_tech"], [])
        self.assertIn("assistive_tech", {a["field"] for a in result["assumptions"]})

    def test_every_job_evaluates_for_every_profile(self) -> None:
        for job in catalog.JOBS:
            for disability in catalog.DISABILITY_TYPES:
                result = scoring.evaluate_job(job, {"disability_type": disability}, TODAY)
                self.assertTrue(0 <= result["score"] <= 100)
                self.assertEqual(len(result["dimensions"]), 6)
                self.assertTrue(result["next_steps"])


if __name__ == "__main__":
    unittest.main()
