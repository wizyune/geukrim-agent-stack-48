#!/usr/bin/env python3
"""Export the Python server's manifest, catalog and model parameters for the web demo.

The browser runtime (``docs/mcp-runtime.js``) is a port of ``mcp_server``. It is
data-driven from the JSON this script writes, so tool schemas, the job dataset,
the capacity table and the dimension weights can never drift from the server
without the parity test failing.

Usage::

    python3 scripts/export_web_spec.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mcp_server import catalog, tools  # noqa: E402


def build_spec() -> dict:
    return {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "generator": "scripts/export_web_spec.py",
        "manifest": tools.manifest(),
        "accommodations": catalog.ACCOMMODATIONS,
        "jobs_doc": {"dataset": catalog.DATASET, "jobs": catalog.JOBS},
    }


def main() -> int:
    spec = build_spec()
    blob = json.dumps(spec, ensure_ascii=False, indent=1, sort_keys=False)
    digest = hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]
    spec["integrity"] = {"sha256_16": digest, "bytes": len(blob.encode("utf-8"))}
    target = ROOT / "docs" / "assets" / "mcp-spec.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {target.relative_to(ROOT)} ({target.stat().st_size} bytes, sha256_16={digest})")
    print(f"tools: {', '.join(t['name'] for t in spec['manifest']['tools'])}")
    print(f"jobs: {len(spec['jobs_doc']['jobs'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
