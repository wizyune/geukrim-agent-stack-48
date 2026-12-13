"""Browser parity and accessibility smoke tests.

Two things are asserted:

1. The exported spec (``docs/assets/mcp-spec.json``) is exactly what the Python
   server produces, so the browser runtime can never drift from the server.
2. For a fixed battery of calls, the in-page runtime returns the same
   ``structuredContent`` as the Python server, and the page loads with no
   console errors, exposes landmarks and reacts to the accessibility controls.

The browser part is skipped when Playwright or a Chromium build is unavailable.
"""

from __future__ import annotations

import functools
import http.server
import json
import socketserver
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mcp_server.server import McpServer  # noqa: E402
from scripts.export_web_spec import build_spec  # noqa: E402

DOCS = ROOT / "docs"
SPEC_PATH = DOCS / "assets" / "mcp-spec.json"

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

CASES = [
    {"name": "search_accessible_jobs", "arguments": {"disability_type": "visual", "work_mode": "remote", "limit": 4}},
    {"name": "search_accessible_jobs", "arguments": {"work_mode": "remote", "limit": 20}},
    {"name": "search_accessible_jobs", "arguments": {"keyword": "리서치", "closing_within_days": 30}},
    {"name": "search_accessible_jobs", "arguments": {"disability_type": "hearing", "region": "서울", "limit": 5}},
    {"name": "evaluate_job_fit", "arguments": {"job_id": "kb-218156", "user_profile": BLIND}},
    {"name": "evaluate_job_fit", "arguments": {"job_id": "kb-218136", "user_profile": BLIND}},
    {"name": "evaluate_job_fit", "arguments": {"job_id": "kb-217889", "user_profile": WHEELCHAIR}},
    {"name": "evaluate_job_fit", "arguments": {"job_id": "kb-217917", "user_profile": DEAF}},
    {"name": "evaluate_job_fit", "arguments": {"job_id": "kb-218136", "user_profile": {"disability_type": "visual"}}},
    {"name": "evaluate_job_fit", "arguments": {"job_id": "kead-465c09cb94e86363", "user_profile": {"disability_type": "chronic", "severity": "mild"}}},
    {"name": "get_accommodation_guide", "arguments": {"disability_type": "visual", "job_id": "kb-218156"}},
    {"name": "get_accommodation_guide", "arguments": {"disability_type": "hearing", "job_role": "customer_support"}},
    {"name": "format_voice_briefing", "arguments": {"job_ids": ["kb-218156", "kb-218136"], "user_profile": BLIND, "language": "ko"}},
    {"name": "format_voice_briefing", "arguments": {"job_ids": ["kb-218156", "kb-218136", "kb-218204"], "language": "en", "max_seconds": 20}},
    {"name": "get_job_detail", "arguments": {"job_id": "kead-c78dfa04e48af38f"}},
]


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


class TestSpecFreshness(unittest.TestCase):
    def test_exported_spec_matches_server(self) -> None:
        self.assertTrue(SPEC_PATH.exists(), "run python3 scripts/export_web_spec.py")
        current = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        fresh = build_spec()
        for payload in (current, fresh):
            payload.pop("generated_at", None)
            payload.pop("integrity", None)
        self.assertEqual(canonical(current), canonical(fresh), "docs/assets/mcp-spec.json is stale")


class TestBrowserParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:  # pragma: no cover
            raise unittest.SkipTest(f"playwright not installed: {exc}")

        socketserver.TCPServer.allow_reuse_address = True
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DOCS))
        handler.log_message = lambda *a, **k: None
        cls.httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

        cls._pw = sync_playwright().start()
        try:
            cls.browser = cls._pw.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            cls._pw.stop()
            cls.httpd.shutdown()
            raise unittest.SkipTest(f"chromium could not start: {exc}")
        cls.page = cls.browser.new_page(viewport={"width": 1440, "height": 900})
        cls.console_errors: list[str] = []
        cls.page.on("console", lambda m: cls.console_errors.append(m.text) if m.type == "error" else None)
        cls.page.on("pageerror", lambda e: cls.console_errors.append(str(e)))
        cls.page.goto(f"http://127.0.0.1:{cls.port}/index.html", wait_until="networkidle")
        cls.page.wait_for_function("() => window.__mcpReady === true", timeout=15000)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.browser.close()
        cls._pw.stop()
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def server_result(self, case: dict) -> dict:
        server = McpServer()
        response = server.handle(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": case["name"], "arguments": case["arguments"]}}
        )
        return response["result"]

    def browser_result(self, case: dict) -> dict:
        message = json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": case["name"], "arguments": case["arguments"]}},
            ensure_ascii=False,
        )
        return self.page.evaluate("(raw) => window.__runtime.handle(raw)", message)["result"]

    def test_tool_results_match(self) -> None:
        self.page.wait_for_function("() => window.__mcpReady === true", timeout=15000)
        for case in CASES:
            with self.subTest(case=case["name"], args=case["arguments"]):
                expected = self.server_result(case)
                actual = self.browser_result(case)
                self.assertFalse(expected.get("isError"), expected)
                self.assertFalse(actual.get("isError"), actual)
                self.assertEqual(
                    canonical(expected["structuredContent"]),
                    canonical(actual["structuredContent"]),
                )

    def test_page_has_no_console_errors(self) -> None:
        self.assertEqual(self.console_errors, [])

    def test_landmarks_and_accessible_controls(self) -> None:
        counts = self.page.evaluate(
            """() => ({
                landmarks: document.querySelectorAll('header, main, aside, footer').length,
                live: document.querySelectorAll('[aria-live]').length,
                skip: !!document.querySelector('.skip-link'),
                labelled: document.querySelectorAll('button').length === document.querySelectorAll('button[aria-label], button:not([aria-label])').length,
                dialog: document.querySelectorAll('dialog').length,
            })"""
        )
        self.assertGreaterEqual(counts["landmarks"], 4)
        self.assertGreaterEqual(counts["live"], 2)
        self.assertTrue(counts["skip"])

    def test_contrast_toggle_changes_theme(self) -> None:
        self.page.click("#btn-contrast")
        theme = self.page.evaluate("() => document.documentElement.dataset.theme")
        pressed = self.page.get_attribute("#btn-contrast", "aria-pressed")
        self.assertEqual(theme, "contrast")
        self.assertEqual(pressed, "true")
        bg = self.page.evaluate("() => getComputedStyle(document.body).backgroundColor")
        self.assertIn(bg, ("rgb(0, 0, 0)", "rgba(0, 0, 0, 1)"))
        self.page.click("#btn-contrast")
        self.assertEqual(self.page.evaluate("() => document.documentElement.dataset.theme"), "midnight")

    def test_keyboard_flow_produces_results(self) -> None:
        self.page.keyboard.press("Alt+1")
        self.page.keyboard.type("시각장애 재택 사무 공고 찾아줘")
        self.page.keyboard.press("Enter")
        self.page.wait_for_selector("#job-list .job-card", timeout=8000)
        cards = self.page.locator("#job-list .job-card").count()
        self.assertGreater(cards, 0)
        meta = self.page.inner_text("#results-meta")
        self.assertIn("visual", meta)


if __name__ == "__main__":
    unittest.main()
