#!/usr/bin/env python3
"""Verify the deployed demo: load it, run a tool call, report console errors.

    python3 scripts/verify_live.py
    python3 scripts/verify_live.py --url https://wizyune.github.io/geukrim-agent-stack-48/

Exit code 0 means the page booted the in-page MCP runtime, answered a
tools/call, and produced no console error or page exception.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

DEFAULT_URL = "https://wizyune.github.io/geukrim-agent-stack-48/"
ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--shot", default=str(ROOT / "preview" / "live.png"))
    args = parser.parse_args()

    from playwright.sync_api import sync_playwright

    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("requestfailed", lambda r: errors.append(f"requestfailed: {r.url} {r.failure}"))
        response = page.goto(args.url, wait_until="networkidle", timeout=60000)
        status = response.status if response else None
        ready = False
        try:
            page.wait_for_function("() => window.__mcpReady === true", timeout=20000)
            ready = True
        except Exception:  # noqa: BLE001
            ready = False

        result = None
        if ready:
            result = page.evaluate(
                """async () => {
                    const res = window.__runtime.handle(JSON.stringify({
                        jsonrpc: '2.0', id: 1, method: 'tools/call',
                        params: {name: 'search_accessible_jobs', arguments: {disability_type: 'visual', work_mode: 'remote', limit: 3}}
                    }));
                    return {isError: res.result.isError, returned: res.result.structuredContent.returned};
                }"""
            )
        Path(args.shot).parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=args.shot)
        browser.close()

    print(f"url: {args.url}")
    print(f"http: {status}")
    print(f"mcp ready: {ready}")
    print(f"tool call: {result}")
    print(f"console errors: {errors}")
    print(f"screenshot: {args.shot}")
    ok = status == 200 and ready and result and not result["isError"] and not errors
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
