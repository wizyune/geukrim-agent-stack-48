#!/usr/bin/env python3
"""Record the 60–90 second demo video.

Playwright records the real page (start slide → live demo → closing slide), the
WebM is converted with ffmpeg to H.264 MP4, and key frames are extracted for a
visual check (no cut-off text, no layout glitches).

Usage:
    python3 scripts/record_demo.py --out ../../downloads/agent_stack_48_demo.mp4
"""

from __future__ import annotations

import argparse
import functools
import http.server
import shutil
import socketserver
import subprocess
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
W, H = 1440, 810


def serve() -> tuple[socketserver.TCPServer, int]:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DOCS))
    handler.log_message = lambda *a, **k: None
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]


def caption(page, html: str) -> None:
    page.evaluate("(html) => window.__demo.caption(html)", html)


def focus_panel(page, selector: str, offset: int = 88) -> None:
    """Scroll a panel to just under the sticky top bar."""
    page.evaluate(
        """([sel, off]) => {
            const el = document.querySelector(sel);
            if (!el) return;
            window.scrollTo({ top: Math.max(0, el.getBoundingClientRect().top + window.scrollY - off), behavior: 'smooth' });
        }""",
        [selector, offset],
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--publish", default=str(DOCS / "assets" / "demo.mp4"))
    parser.add_argument("--frames", default=str(ROOT / "preview" / "video"))
    args = parser.parse_args()

    out = Path(args.out).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    frames_dir = Path(args.frames)
    frames_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = ROOT / "preview" / "raw"
    if raw_dir.exists():
        shutil.rmtree(raw_dir)
    raw_dir.mkdir(parents=True)

    httpd, port = serve()
    base = f"http://127.0.0.1:{port}"
    from playwright.sync_api import sync_playwright

    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--force-color-profile=srgb", "--hide-scrollbars"])
        context = browser.new_context(
            viewport={"width": W, "height": H},
            record_video_dir=str(raw_dir),
            record_video_size={"width": W, "height": H},
            device_scale_factor=1,
            reduced_motion="no-preference",
        )
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        # ---------------------------------------------------------- title card
        page.goto(f"{base}/slides/start.html", wait_until="load")
        page.wait_for_timeout(7500)

        # ------------------------------------------------------------ live demo
        page.goto(f"{base}/index.html?demo=1", wait_until="networkidle")
        page.wait_for_function("() => window.__mcpReady === true", timeout=15000)
        page.wait_for_timeout(1600)

        caption(page, "Five <b>MCP tools</b> running inside the page — no API key, no server, disability data never leaves the device.")
        page.wait_for_timeout(4500)

        caption(page, "Ask in Korean. The agent chooses the tool and fills the arguments itself.")
        page.click("#query")
        page.keyboard.type("시각장애인인데 재택 사무 일자리 찾아줘", delay=55)
        page.keyboard.press("Enter")
        page.wait_for_timeout(5400)

        caption(page, "<b>search_accessible_jobs</b> → ranked by an accessibility index, not by posting date.")
        page.wait_for_timeout(5000)

        caption(page, "<b>evaluate_job_fit</b> → 96/100 across six weighted dimensions, with the assumptions stated.")
        page.evaluate("window.__demo.evaluate('kb-218136')")
        page.wait_for_timeout(6000)

        caption(page, "Image-labelling work? A screen reader earns <b>no credit</b> — the blocker is explicit, not hidden in a score.")
        page.evaluate("window.__demo.evaluate('kb-218156')")
        page.wait_for_timeout(5600)

        caption(page, "Every step is a real JSON-RPC exchange — open any entry to read the payload.")
        page.locator("#trace-log details summary").last.click()
        page.wait_for_timeout(4600)
        page.locator("#trace-log details summary").last.click()
        page.wait_for_timeout(400)

        caption(page, "<b>get_accommodation_guide</b> → devices, workplace practices and the Korean funding that pays for them.")
        page.evaluate("window.__demo.guide('kb-218156')")
        page.wait_for_timeout(600)
        focus_panel(page, "#guide-panel")
        page.wait_for_timeout(6400)

        caption(page, "<b>format_voice_briefing</b> → Korean, under a minute, written for a screen reader, replayable by segment.")
        page.evaluate("window.__demo.briefing()")
        page.wait_for_timeout(600)
        focus_panel(page, "#briefing-panel")
        page.wait_for_timeout(6600)

        caption(page, "High-contrast (AAA), keyboard-only, ARIA live regions — the demo passes the test it applies to jobs.")
        page.evaluate("window.scrollTo({ top: 0, behavior: 'smooth' })")
        page.wait_for_timeout(600)
        page.click("#btn-contrast")
        page.wait_for_timeout(3000)
        page.click("#btn-contrast")
        page.wait_for_timeout(800)

        # --------------------------------------------------------- closing card
        page.goto(f"{base}/slides/end.html", wait_until="load")
        page.wait_for_timeout(9500)

        video = page.video
        page.close()
        raw_path = video.path()
        context.close()
        browser.close()
    httpd.shutdown()
    httpd.server_close()

    print("webm:", raw_path)
    print("errors:", errors)

    # ---------------------------------------------------------------- encode
    mp4 = out
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(raw_path),
        "-vf", f"scale=1280:720:flags=lanczos,fps=30",
        "-c:v", "libx264", "-preset", "medium", "-crf", "21",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an",
        str(mp4),
    ]
    subprocess.run(cmd, check=True)
    publish = Path(args.publish)
    publish.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(mp4, publish)

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration,size:stream=width,height,codec_name",
         "-of", "default=noprint_wrappers=1", str(mp4)],
        capture_output=True, text=True, check=True,
    )
    print(probe.stdout.strip())

    # ---------------------------------------------------------------- frames
    duration = float(
        subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
                       capture_output=True, text=True, check=True).stdout.strip()
    )
    stamps = [2, 9, 15, 21, 27, 33, 39, 45, 50, 55, duration - 2]
    for index, stamp in enumerate(stamps, start=1):
        target = frames_dir / f"frame_{index:02d}_{stamp:05.1f}s.png"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{max(0, stamp):.1f}", "-i", str(mp4),
             "-frames:v", "1", str(target)],
            check=True,
        )
    print("duration:", duration)
    print("frames:", frames_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
