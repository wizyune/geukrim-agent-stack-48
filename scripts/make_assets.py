#!/usr/bin/env python3
"""Build the submission cover image and the 4-page deck PDF from the live demo.

    python3 scripts/make_assets.py

Outputs:
    submission/assets/app-fit.png        screenshot used on the cover
    docs/assets/cover.png                1200×630 cover image
    docs/assets/ilnaru-jobfit-deck.pdf   4-page landscape deck
"""

from __future__ import annotations

import functools
import http.server
import socketserver
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
SUB = ROOT / "submission"


def serve() -> tuple[socketserver.TCPServer, int]:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
    handler.log_message = lambda *a, **k: None
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]


def main() -> int:
    (SUB / "assets").mkdir(parents=True, exist_ok=True)
    httpd, port = serve()
    base = f"http://127.0.0.1:{port}"
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        # 1. a clean app state: search results + a JobFit with a blocker
        app = browser.new_page(viewport={"width": 1440, "height": 810})
        app.goto(f"{base}/docs/index.html?demo=1", wait_until="networkidle")
        app.wait_for_function("() => window.__mcpReady === true", timeout=15000)
        app.evaluate("document.querySelector('#caption').style.display = 'none'")
        app.evaluate("window.__demo.search({disability_type:'visual', work_mode:'remote', limit:6})")
        app.evaluate("window.__demo.evaluate('kb-218156')")
        app.wait_for_timeout(700)
        app.screenshot(path=str(SUB / "assets" / "app-fit.png"))
        app.close()

        # a second shot for the deck: the trace panel + briefing
        app2 = browser.new_page(viewport={"width": 1440, "height": 810})
        app2.goto(f"{base}/docs/index.html?demo=1", wait_until="networkidle")
        app2.wait_for_function("() => window.__mcpReady === true", timeout=15000)
        app2.evaluate("document.querySelector('#caption').style.display = 'none'")
        app2.evaluate("window.__demo.search({disability_type:'visual', work_mode:'remote', limit:6})")
        app2.evaluate("window.__demo.evaluate('kb-218136')")
        app2.evaluate("window.__demo.briefing()")
        app2.wait_for_timeout(900)
        app2.evaluate("window.scrollTo({top: document.querySelector('#briefing-panel').getBoundingClientRect().top + window.scrollY - 90})")
        app2.wait_for_timeout(500)
        app2.screenshot(path=str(SUB / "assets" / "app-briefing.png"))
        app2.close()

        # 2. cover image 1200×630
        cover = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=2)
        cover.goto(f"{base}/submission/cover.html", wait_until="networkidle")
        cover.wait_for_timeout(500)
        cover.screenshot(path=str(DOCS / "assets" / "cover.png"))
        cover.close()

        # 3. deck PDF, 1120×630 pages
        deck = browser.new_page(viewport={"width": 1120, "height": 630})
        deck.goto(f"{base}/submission/deck.html", wait_until="networkidle")
        deck.wait_for_timeout(500)
        deck.pdf(
            path=str(DOCS / "assets" / "ilnaru-jobfit-deck.pdf"),
            width="1120px",
            height="630px",
            print_background=True,
            page_ranges="1-4",
        )
        deck.close()
        browser.close()
    httpd.shutdown()
    httpd.server_close()
    for path in (DOCS / "assets" / "cover.png", DOCS / "assets" / "ilnaru-jobfit-deck.pdf"):
        print(path.relative_to(ROOT), path.stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
