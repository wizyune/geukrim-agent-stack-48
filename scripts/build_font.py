#!/usr/bin/env python3
"""Build the self-hosted UI font subset (docs/assets/ilnaru-sans.woff).

The demo must look the same on every machine, including a headless Chromium with
no working fontconfig. Instead of shipping a 21 MB CJK font we subset Noto Sans
CJK KR (SIL Open Font License) to the glyphs the demo actually shows: the
catalog text, the guides, the UI strings and the slides.

Requires fontTools (``pip install fonttools``) and a local Noto Sans CJK KR file.

Usage:
    python3 scripts/build_font.py [--source /path/NotoSansCJKkr-Regular.ttf]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = Path("/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf")
OUT = ROOT / "docs" / "assets" / "ilnaru-sans.woff"

TEXT_SOURCES = [
    ROOT / "mcp_server" / "data" / "jobs.json",
    ROOT / "mcp_server" / "data" / "accommodations.json",
    ROOT / "docs" / "index.html",
    ROOT / "docs" / "app.js",
    ROOT / "docs" / "mcp-runtime.js",
    ROOT / "mcp_server" / "tools.py",
    ROOT / "mcp_server" / "scoring.py",
    ROOT / "docs" / "slides" / "start.html",
    ROOT / "docs" / "slides" / "end.html",
    ROOT / "README.md",
]

EXTRA = (
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    " .,:;!?'\"()[]{}<>/\\|-–—·…→←↑↓▲◐◉✦★✓×+−=%$#@&*_~^`“”‘’「」『』"
    "·㈜①"
)


def collect_chars() -> set[str]:
    chars: set[str] = set(EXTRA)
    for path in TEXT_SOURCES:
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        chars.update(text)
    # Hangul syllables and jamo used anywhere in the UI
    chars.update(chr(code) for code in range(0xAC00, 0xD7A4) if chr(code) in "".join(chars) or False)
    chars = {c for c in chars if c.isprintable() and c not in "\n\r\t"}
    return chars


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    args = parser.parse_args()
    source = Path(args.source)
    if not source.exists():
        print(f"source font not found: {source}", file=sys.stderr)
        return 1

    chars = collect_chars()
    hangul = {c for c in chars if "\uac00" <= c <= "\ud7a3"}
    print(f"chars: {len(chars)} (hangul syllables: {len(hangul)})")

    unicodes = ",".join(f"U+{ord(c):04X}" for c in sorted(chars))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".ttf", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    cmd = [
        sys.executable, "-m", "fontTools.subset", str(source),
        f"--unicodes={unicodes}",
        "--layout-features=*",
        "--drop-tables+=DSIG",
        f"--output-file={tmp_path}",
    ]
    subprocess.run(cmd, check=True)
    # WOFF (zlib) keeps the file small without needing brotli
    from fontTools.ttLib import TTFont

    font = TTFont(tmp_path)
    font.flavor = "woff"
    font.save(OUT)
    tmp_path.unlink(missing_ok=True)
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
