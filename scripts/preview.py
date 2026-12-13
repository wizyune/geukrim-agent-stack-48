#!/usr/bin/env python3
"""Serve docs/ locally and capture screenshots for visual review.

Usage:
    python3 scripts/preview.py            # default: empty state + search + fit
    python3 scripts/preview.py --out ../browser/agentstack
"""

from __future__ import annotations

import argparse
import functools
import http.server
import socketserver
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
PORT = 0  # pick a free port


def serve() -> tuple[socketserver.TCPServer, int]:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DOCS))
    handler.log_message = lambda *a, **k: None  # noqa: ARG005
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "preview"))
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=900)
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    httpd, port = serve()
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": args.width, "height": args.height})
        errors: list[str] = []
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.goto(f"http://127.0.0.1:{port}/index.html?demo=1", wait_until="networkidle")
        page.wait_for_timeout(600)
        page.screenshot(path=str(out / "01-empty.png"), full_page=False)

        page.evaluate("window.__demo.search({disability_type:'visual', work_mode:'remote', limit:5})")
        page.wait_for_timeout(600)
        page.screenshot(path=str(out / "02-search.png"))

        page.evaluate("window.__demo.evaluate('kb-218136')")
        page.wait_for_timeout(600)
        page.screenshot(path=str(out / "03-fit.png"))

        page.evaluate("window.__demo.guide('kb-218136')")
        page.wait_for_timeout(400)
        page.evaluate("window.__demo.briefing && window.__demo.briefing()")
        page.wait_for_timeout(800)
        page.screenshot(path=str(out / "04-guide-briefing.png"))

        page.evaluate("window.__demo.theme(true)")
        page.wait_for_timeout(300)
        page.screenshot(path=str(out / "05-contrast.png"))

        print("errors:", errors)
        print("states:", page.evaluate("window.__demo.states()"))
        browser.close()
    httpd.shutdown()
    print("saved to", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
