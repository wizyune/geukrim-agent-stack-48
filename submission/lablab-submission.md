# lablab.build — AGENT STACK 48 submission copy

Status: **draft prepared, NOT submitted.** The submit button is the user's to press.
Form checked on lablab.build on 2026-12-13 (step 1 of 3).

## Form facts confirmed on the page

| Field | Rule |
| --- | --- |
| Submission Title | required · 5–50 characters |
| Short Description | required · 50–255 characters |
| Long Description | required · min 600 characters, max 2,000 characters ("100 words min") |
| Categories | required · multi-select from a fixed list (no "Accessibility" entry; closest: Job Search, Social Impact, Developer Tools, Career Development, Recruitment) |
| Event Tracks | optional · exactly three options: `Human+Tech Week`, `Specialized AI Agents`, `Tools & Toolkits for AI Agents` |
| Technologies Used | required · fixed list, no free text (no Python / MCP / JavaScript entry; closest honest entry: `rest api`) |
| Step 2 — Media | **Video Presentation**: required, uploaded as a file. **Slide Presentation**: required, PDF upload. **Cover Image**: optional upload, 16:9 recommended |
| Step 3 | not inspected: the wizard blocks Next until the video and slide PDF are uploaded |

## Recommended selections

- **Categories:** Job Search · Social Impact · Developer Tools · Career Development
- **Event Tracks:** Tools & Toolkits for AI Agents · Human+Tech Week
- **Technologies Used:** rest api
- **Team:** Geukrim AI (already created, status Approved)

## Submission Title  (target 5–50 characters)

```
Ilnaru Voice & JobFit — an accessible MCP agent
```

(47 characters)

## Short Description  (target 50–255 characters)

```
A voice-first MCP agent for Korea's disability-inclusive job market: five typed tools that search accessible postings, score JobFit across six explained dimensions, flag hard blockers and read the result aloud in Korean or English.
```

## Long Description  (target 600–2,000 characters)

```
Korean disability job boards list hundreds of postings but leave out the facts that decide whether a disabled person can take the job: how much of the work is on a screen, whether the commute is possible, what adjustment the role needs, and which public programme pays for it.

Ilnaru Voice & JobFit answers those questions in one conversation. Ask in Korean or English, by voice or keyboard, and the agent calls five typed tools over JSON-RPC 2.0 (MCP 2025-06-18). search_accessible_jobs ranks 22 real postings captured from ilnaru.com, which aggregates Korea's KEAD job board, by accessibility for a given disability type. evaluate_job_fit scores a posting 0-100 across six weighted dimensions and explains each one: sensory, physical, work mode, role, accommodation readiness and cognitive load. get_accommodation_guide returns assistive technology, workplace practices and Korean funding routes; format_voice_briefing turns the result into a screen-reader-safe briefing.

Three choices make the score trustworthy. Assistive technology is scaled by task modality: a screen reader removes vision demand from a research role but nothing from image-labelling or CCTV work, so the agent tells a blind applicant that a "remote" job is still a bad fit. Hard blockers are reported separately and flip the verdict. Every assumption is returned with the result, so nobody is judged against a hidden guess.

Disability status is sensitive, so nothing is sent to a server: the tools execute inside the page, and the same server runs locally on stdio for any MCP host, with no API key and no vendor. The demo is accessible itself: AAA high-contrast theme, keyboard-only path, ARIA live regions, Web Speech with a typed fallback. 66 automated tests pass, including byte-for-byte parity between the Python server and the browser runtime.

Built for Tools & Toolkits for AI Agents and the Human+Tech Week track.
```

## Draft state on lablab.build (2026-12-13 12:40 KST)

Step 1 is filled and autosaved (46 %): title, both descriptions, four categories, two event tracks and the technology entry are in place. **Nothing has been uploaded and nothing has been submitted.**

Step 2 is empty on purpose: uploading files to lablab.build is an action the user asked to confirm first. The three files are ready:

| Field | File | Size | Rule |
| --- | --- | --- | --- |
| Video Presentation (required) | `docs/assets/demo.mp4` | 2.5 MB | 72 s, 1280×720, H.264, captioned |
| Slide Presentation (required) | `docs/assets/ilnaru-jobfit-deck.pdf` | 97 KB | 4 pages, 16:9 |
| Cover Image (optional) | `docs/assets/cover.png` | 0.6 MB | 1200×630 (16:9) |

Workspace copies of the video: `/workspace/downloads/agent_stack_48_demo.mp4`.

After the three uploads, step 2's Next unlocks step 3 (not yet inspected; likely links and team confirmation). Expect a repository URL and a live demo URL there — have both ready:

- GitHub repository: https://github.com/wizyune/geukrim-agent-stack-48
- Live demo: https://wizyune.github.io/geukrim-agent-stack-48/ — **verified live 2026-12-13 13:00 KST** (HTTP 200, MCP session ready, 5 tools, 22 postings, search and JobFit executed in the browser)

## Deployment (resolved)

GitHub Pages is enabled by the account owner (branch `main`, folder `/docs`). Previously the connected GitHub app could not enable it (API 403 "Resource not accessible by integration", workflow pushes refused).

Verified on 2026-12-13 13:00 KST:

| URL | Status |
| --- | --- |
| https://wizyune.github.io/geukrim-agent-stack-48/ | 200 · boots the in-page MCP runtime, "MCP 2025-06-18 ready · 5 tools · 22 postings" |
| /assets/demo.mp4 | 200 · video/mp4 · 2.5 MB |
| /assets/cover.png | 200 · image/png |
| /assets/ilnaru-jobfit-deck.pdf | 200 · application/pdf |
| /assets/mcp-spec.json | 200 · application/json |
| /assets/ilnaru-sans.woff | 200 · font/woff |

Functional check in the live page: the "재택 · 사무" chip ran `search_accessible_jobs` (3 results, Korean postings with D-day). and a "JobFit" click ran `evaluate_job_fit` (96/100, six dimensions, next step), with the JSON-RPC trace updating in both cases.

## Character counts — as counted by lablab after filling (verified on the page)

- Title **47 / 50** (min 5) ✅
- Short Description **231 / 255** (min 50) ✅
- Long Description **1,899 / 2,000** (min 600) ✅

Screenshots of the filled step 1: `browser/lablab-form-*.png` (temporary, cleaned after 48 h).
