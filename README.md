# Ilnaru Voice & JobFit — an accessibility-first MCP agent

**A voice-first MCP tool stack that helps blind, low-vision, physically and hearing-impaired job seekers in Korea find work they can actually do — and tells them honestly when a posting will not fit.**

Built for **AGENT STACK 48 — AI Agents & Tools** by **Geukrim AI** (team of one, solving a problem its founder lives with).

- **Live demo:** https://wizyune.github.io/geukrim-agent-stack-48/
- **Demo video (72 s, captioned):** https://wizyune.github.io/geukrim-agent-stack-48/assets/demo.mp4
- **Reference server:** `python3 -m mcp_server` — MCP `2025-06-18`, JSON-RPC 2.0 over stdio, **zero third-party dependencies**
- **Status:** 5 MCP tools · 22 real postings · 66 automated tests, including a byte-for-byte parity test between the Python server and the in-browser runtime

---

## Why this exists

Korea's disability-inclusive job board (한국장애인고용공단, KEAD) lists hundreds of postings, but the information that decides whether a disabled person can take a job is scattered or missing: how much of the work is screen-based, whether the commute is possible, whether the employer will adjust anything, what assistive device the role would need, and which public programme pays for it.

Existing job search is text-heavy and sight-first. For a blind applicant using a screen reader, a listing page is an obstacle course of images, auto-playing carousels and “D-3” deadline badges. For a wheelchair user, the decisive question — can I get there — is usually not answered at all.

**Ilnaru Voice & JobFit turns that into a conversation.** One sentence in Korean or English produces a ranked shortlist, an explainable fit score, the accommodations the role would require, and a spoken briefing.

The data source is [ilnaru.com](https://ilnaru.com), a Korean disability job hub that aggregates KEAD postings and prioritises remote work. This repository is the agent layer that was missing from it.

## What the agent does

| MCP tool | What it answers |
| --- | --- |
| `search_accessible_jobs` | “Which postings fit my disability, work mode, region and deadline window?” — ranked by an accessibility index, not by posting date |
| `evaluate_job_fit` | “Can I actually do this job?” — 0–100 JobFit score across six weighted dimensions, hard blockers, required accommodations, next action |
| `get_accommodation_guide` | “What would I need, and who pays for it?” — assistive technology, workplace practices, onboarding checklist and Korean funding routes (KEAD, NIA, employment subsidy) |
| `format_voice_briefing` | “Tell me.” — a screen-reader/TTS-ready briefing in Korean or English with speech settings and an estimated reading time |
| `get_job_detail` | Full structured record for one posting, including the source links |

Plus MCP **resources**: `ilnaru://catalog` and `ilnaru://jobs/{id}`.

## Architecture

```
                 ┌──────────────────────────────────────────────┐
  voice / text → │  Agent (intent router)                       │
  STT · keyboard │  Korean + English · no LLM API key required  │
                 └───────────────┬──────────────────────────────┘
                                 │  JSON-RPC 2.0  (MCP 2025-06-18)
                 ┌───────────────▼──────────────────────────────┐
                 │  MCP server: 5 tools + 2 resources           │
                 │  ├── catalog   (22 postings, ilnaru snapshot)│
                 │  ├── JobFit    (deterministic integer model) │
                 │  └── knowledge (accommodations, funding)     │
                 └───────────────┬──────────────────────────────┘
                                 │
        ┌────────────────────────┴─────────────────────────┐
        │                                                  │
  Python stdio server                          In-page runtime (docs/)
  python3 -m mcp_server                        GitHub Pages · same manifest
  for Claude Desktop & any MCP host            so judges can use it with one click
```

The two implementations are not copies that drift: `docs/assets/mcp-spec.json` is **generated from the Python package** (`scripts/export_web_spec.py`), and `tests/test_web_parity.py` asserts that fifteen representative tool calls return **identical structured content** in Python and in the browser. If someone edits the model in one place only, the test suite fails.

### Why the agent runs in the page

Disability status is sensitive personal data. Sending it to a cloud LLM to get a job shortlist is a bad trade. The web demo executes every MCP tool locally in the browser, and the reference server executes locally on stdio. No request leaves the device; there is no API key to leak and no vendor to trust. An LLM host (Claude Desktop, any MCP client) can drive the same server when a user chooses to.

## The JobFit model

A black-box “AI score” is worse than no score for a decision this consequential, so the model is deterministic and fully explained in every response.

| Dimension | Weight | What it measures |
| --- | --- | --- |
| Sensory fit | 24 % | Vision / hearing / speech demand against capacity, after the assistive technology the person already uses |
| Physical fit | 22 % | Physical and mobility load against capacity |
| Work mode fit | 18 % | Remote, hybrid or on-site against how far the person can commute |
| Role fit | 16 % | The role family the person asked for, plus experience |
| Accommodation readiness | 12 % | How ready the employer and the role are to adjust |
| Cognitive load fit | 8 % | Cognitive demand against capacity |

```
score = Σ (dimension_score × weight) / 100        # integer arithmetic, 0–100
band  = strong ≥ 85 · good ≥ 70 · conditional ≥ 55 · low below
```

Three design choices that make the score honest:

1. **Assistive technology is scaled by task modality.** A screen reader turns text into speech, so it removes vision demand from a research role — but it cannot describe a photo, so it removes **nothing** from image-labelling or CCTV work. Each posting carries `vision_task: text | image | mixed`, and the mitigation table scales accordingly. This is the difference between a job board that says “remote, so it is accessible” and one that knows better.
2. **Hard blockers are separate from the score.** A gap of two points or more on any axis, or an on-site role for someone who cannot commute, is listed as a blocker and flips the verdict to `review_before_applying`, whatever the total says.
3. **Assumptions are surfaced.** When a profile omits severity, commute range or experience, the response returns the default it used and why, in `assumptions[]` — so nobody is scored against a hidden guess.

Every response also carries `accommodations_needed[]` derived from the actual gaps, and `next_steps[]` that name the KEAD branch to call.

## Data: real postings, labelled enrichment

- **22 postings** captured on **13 December 2026** from [ilnaru.com/jobs](https://ilnaru.com/jobs/) and [ilnaru.com/jobs/remote](https://ilnaru.com/jobs/remote/), which aggregate the KEAD job board and real-time job data.
- Title, employer, employer type, region, work mode, employment type, wage, deadline, posting date and responsible KEAD branch were read from the public listing pages (and the detail page where it carries more). Each record links to its `listing_url` and, where available, its `kead.or.kr` original.
- `tasks`, `tools`, `demands` (1–5 per axis), `supports`, `vision_task` and `accommodation_readiness` are **Geukrim AI's structured enrichment for the JobFit model** — they are not published in the original posting. The dataset metadata says so, and every tool result repeats it.
- **No personal data**: no applicant data, no recruiter contact details, no resident numbers, no emails. A unit test fails the build if a phone number, email or resident number appears in the catalog.
- Postings expire and wages change. The agent is a decision-support tool: every result links to the original posting, and the footer says the score is not a hiring decision.

## Quickstart

```bash
git clone https://github.com/wizyune/geukrim-agent-stack-48.git
cd geukrim-agent-stack-48

# 1. run the MCP server over stdio (no dependencies, Python 3.10+)
python3 -m mcp_server

# 2. run the whole test suite (66 tests; the browser part needs playwright)
python3 -m unittest discover -s tests -t .

# 3. serve the web demo locally
python3 -m http.server 8080 --directory docs   # → http://localhost:8080
```

### Wire it into an MCP host

Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "ilnaru-jobfit": {
      "command": "python3",
      "args": ["-m", "mcp_server"],
      "cwd": "/absolute/path/to/geukrim-agent-stack-48"
    }
  }
}
```

Then ask: *“시각장애인인데 재택으로 할 수 있는 사무 일자리를 찾아서, 가장 맞는 두 곳의 잡핏을 평가하고 브리핑해줘.”*

### A raw session

```
→ {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"cli","version":"0"}}}
← {"result":{"protocolVersion":"2025-06-18","capabilities":{"tools":{"listChanged":false},"resources":{...}},"serverInfo":{"name":"ilnaru-jobfit-mcp",...}}}
→ {"jsonrpc":"2.0","method":"notifications/initialized"}
→ {"jsonrpc":"2.0","id":2,"method":"tools/list"}
→ {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"evaluate_job_fit","arguments":{"job_id":"kb-218136","user_profile":{"disability_type":"visual","severity":"severe","assistive_tech":["screen_reader"],"commute_range":"none"}}}}
← {"result":{"structuredContent":{"score":96,"band":"strong_match","dimensions":[...],"blockers":[],"next_steps":[...]}}}
```

## Accessibility of the demo itself

The agent is for disabled users, so the demo had to pass the same test.

- **High-contrast theme** (pure black, `#FFD400`, WCAG AAA contrast) with `aria-pressed` state, plus a large-text toggle.
- **Keyboard only path**: skip link, visible 3 px focus rings, `Alt+1` input, `Alt+H` contrast, `Alt+F` text size, `Alt+V` voice output, `Alt+M` microphone, `Alt+R` replay last reply, `Alt+2` trace log.
- **ARIA**: banner/main/aside/footer landmarks, `role="log"` with `aria-live="polite"` for the conversation, labelled groups for controls, `aria-hidden` on decorative SVG, `aria-label` on every icon-only button.
- **Speech**: Web Speech API for both directions, a visible “speaking” state driven by real utterance events, the spoken text always shown on screen, and a typed fallback when STT is unavailable — the demo never depends on a feature the browser lacks.
- Honours `prefers-reduced-motion`, `prefers-contrast` and `forced-colors`.

## Repository layout

```
mcp_server/            Python MCP server (stdlib only)
  server.py            JSON-RPC 2.0 dispatcher + stdio loop
  tools.py             5 tool implementations, JSON Schemas, resources
  scoring.py           JobFit model
  catalog.py           dataset loading, search, capacity tables
  data/jobs.json       22 postings (source-linked, enriched, no PII)
  data/accommodations.json   model parameters + accommodation knowledge
docs/                  GitHub Pages demo (static, in-page MCP runtime)
  index.html styles.css app.js mcp-runtime.js
  assets/mcp-spec.json (exported from Python) · ilnaru-sans.woff (subset) · demo.mp4
tests/                 66 tests: protocol, tools, data, model, browser parity
scripts/               export_web_spec.py · preview.py · record_demo.py · verify_live.py
```

## Tests

```
Ran 66 tests — OK
```

- `tests/test_protocol.py` — handshake, `tools/list`, `tools/call`, resources, error codes, malformed input, plus a real stdio subprocess session.
- `tests/test_tools.py` — filters, ranking, modality-aware scoring, blockers per disability, briefing shape and budget, deterministic output.
- `tests/test_data.py` — required fields, 1–5 demand ratings, ISO dates, source links, **no PII**, honest metadata.
- `tests/test_scoring.py` — clamping, severity, mitigation scaling, monotonic accessibility, every posting × every disability.
- `tests/test_web_parity.py` — spec freshness, **Python ↔ browser byte parity on 15 calls**, zero console errors, contrast toggle, keyboard flow.

## Limitations and next steps

- The catalog is a **snapshot**, not a live feed. The next step is a KEAD/ilnaru adapter behind the same tool signatures (`catalog.search_jobs` is the only place that reads data).
- The intent router is deliberately rule-based so the demo runs offline with no key. It is the weakest part of the agent and the first thing to replace with an LLM planner — the tool layer already gives it a clean interface.
- Demand ratings are expert judgement, not measured. They should be reviewed with disability employment specialists and, ideally, with the applicants themselves.
- Korean is the primary market; the English path exists so an international judge (or an English-speaking applicant) can follow the same reasoning.

## Credits

Built by **Geukrim AI** for [AGENT STACK 48 — AI Agents & Tools](https://lablab.build/) (December 2026).
Data: [ilnaru.com](https://ilnaru.com) — a Korean disability job hub built by the same founder.
Made by Pickle (피클).

Licensed under the MIT License — see [LICENSE](LICENSE).
