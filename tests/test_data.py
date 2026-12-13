"""Dataset integrity: the catalog must stay truthful, anonymised and consistent."""

from __future__ import annotations

import json
import re
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mcp_server import catalog  # noqa: E402

REQUIRED = {
    "id",
    "title",
    "employer",
    "employer_type",
    "region",
    "work_mode",
    "employment_type",
    "wage",
    "deadline",
    "posted",
    "role_family",
    "role_label",
    "vision_task",
    "tasks",
    "demands",
    "tools",
    "supports",
    "accommodation_readiness",
    "accommodation_notes",
    "branch",
    "listing_url",
    "source_note",
}


class TestDataset(unittest.TestCase):
    def test_size_and_unique_ids(self) -> None:
        ids = [job["id"] for job in catalog.JOBS]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(ids), 20)

    def test_required_fields(self) -> None:
        for job in catalog.JOBS:
            missing = REQUIRED - set(job)
            self.assertFalse(missing, f"{job['id']} missing {missing}")

    def test_demands_are_rated_1_to_5(self) -> None:
        for job in catalog.JOBS:
            self.assertEqual(set(job["demands"]), set(catalog.AXES))
            for axis, value in job["demands"].items():
                self.assertIsInstance(value, int)
                self.assertTrue(1 <= value <= 5, f"{job['id']} {axis}={value}")

    def test_supports_and_roles_are_known(self) -> None:
        for job in catalog.JOBS:
            self.assertTrue(set(job["supports"]) <= set(catalog.DISABILITY_TYPES), job["id"])
            self.assertIn(job["role_family"], catalog.ROLE_GROUPS, job["id"])
            self.assertIn(job["vision_task"], {"text", "image", "mixed"}, job["id"])
            self.assertIn(job["work_mode"], {"remote", "hybrid", "onsite"}, job["id"])

    def test_dates_are_iso_and_ordered(self) -> None:
        for job in catalog.JOBS:
            deadline = date.fromisoformat(job["deadline"])
            posted = date.fromisoformat(job["posted"])
            self.assertLessEqual(posted, deadline, job["id"])

    def test_source_links_are_ilnaru_listings(self) -> None:
        for job in catalog.JOBS:
            self.assertTrue(job["listing_url"].startswith("https://ilnaru.com/jobs/p/"), job["id"])
            if job["original_url"]:
                self.assertTrue(job["original_url"].startswith("https://www.kead.or.kr/"), job["id"])
            self.assertTrue(job["source_note"], job["id"])

    def test_no_personal_data(self) -> None:
        blob = json.dumps([{k: v for k, v in job.items()} for job in catalog.JOBS], ensure_ascii=False)
        self.assertIsNone(re.search(r"01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}", blob), "phone number found")
        self.assertIsNone(re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", blob), "email address found")
        self.assertIsNone(re.search(r"\d{6}[-]\d{7}", blob), "resident number found")

    def test_dataset_metadata_is_honest(self) -> None:
        meta = catalog.DATASET
        self.assertIn("ilnaru.com", meta["source"])
        self.assertIn("enrichment", meta["fields_note"])
        self.assertEqual(meta["count"], len(catalog.JOBS))


class TestAccommodationKnowledge(unittest.TestCase):
    def test_every_disability_has_a_guide(self) -> None:
        for key, entry in catalog.ACCOMMODATIONS["disabilities"].items():
            self.assertTrue(entry["assistive_technology"], key)
            self.assertTrue(entry["workplace_practices"], key)
            self.assertTrue(entry["sources"], key)

    def test_every_role_family_has_a_note(self) -> None:
        notes = catalog.ACCOMMODATIONS["role_notes"]
        for role in catalog.ROLE_GROUPS:
            self.assertIn(role, notes)

    def test_capacity_tables_cover_all_axes(self) -> None:
        for disability, table in catalog.ACCOMMODATIONS["baseline_capacity"].items():
            self.assertEqual(set(table), set(catalog.AXES), disability)
            self.assertEqual(set(catalog.ACCOMMODATIONS["limit_axes"][disability]) - set(catalog.AXES), set())

    def test_weights_sum_to_100(self) -> None:
        self.assertEqual(sum(catalog.ACCOMMODATIONS["dimension_weights"].values()), 100)


if __name__ == "__main__":
    unittest.main()
