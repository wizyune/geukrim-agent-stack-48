/*!
 * Ilnaru Voice & JobFit — demo application layer.
 *
 * The "agent" is a deterministic intent router (no external LLM, no API key):
 * it reads a Korean or English request, chooses an MCP tool, calls the in-page
 * MCP runtime over JSON-RPC and renders the result. The tool layer is exactly
 * what the Python stdio server exposes, so the same transcript can be produced
 * from Claude Desktop or any MCP host.
 */
(function () {
  "use strict";

  const $ = (sel, root) => (root || document).querySelector(sel);
  const el = (tag, props, ...children) => {
    const node = document.createElement(tag);
    if (props) {
      for (const key of Object.keys(props)) {
        const value = props[key];
        if (value === null || value === undefined || value === false) continue;
        if (key === "class") node.className = value;
        else if (key === "text") node.textContent = value;
        else if (key === "html") node.innerHTML = value;
        else if (key === "dataset") Object.assign(node.dataset, value);
        else if (key.slice(0, 2) === "on") node.addEventListener(key.slice(2), value);
        else node.setAttribute(key, value === true ? "" : value);
      }
    }
    for (const child of children.flat()) {
      if (child === null || child === undefined || child === false) continue;
      node.appendChild(typeof child === "string" || typeof child === "number" ? document.createTextNode(String(child)) : child);
    }
    return node;
  };

  const PERSONAS = {
    blind: {
      label: "Blind, screen-reader user · no commute",
      note: "visual · severe · screen_reader · remote only",
      profile: {
        disability_type: "visual",
        severity: "severe",
        assistive_tech: ["screen_reader"],
        preferred_roles: ["research_survey", "admin_office"],
        experience_years: 3,
        commute_range: "none",
      },
    },
    wheelchair: {
      label: "Wheelchair user, upper-limb use · no commute",
      note: "physical · moderate · voice input · remote only",
      profile: {
        disability_type: "physical",
        severity: "moderate",
        assistive_tech: ["voice_input", "ergonomic_input"],
        preferred_roles: ["admin_office", "content_management"],
        experience_years: 5,
        commute_range: "none",
      },
    },
    deaf: {
      label: "Deaf, captioning and text relay · local commute",
      note: "hearing · severe · captioning · seats within 60 min",
      profile: {
        disability_type: "hearing",
        severity: "severe",
        assistive_tech: ["captioning", "text_relay"],
        preferred_roles: ["data_labeling", "content_management"],
        experience_years: 2,
        commute_range: "under_60min",
      },
    },
    mild: {
      label: "Low vision, magnifier · short commute",
      note: "visual · mild · screen_magnifier · seats within 30 min",
      profile: {
        disability_type: "visual",
        severity: "mild",
        assistive_tech: ["screen_magnifier"],
        preferred_roles: ["research_survey"],
        experience_years: 1,
        commute_range: "under_30min",
      },
    },
  };

  const state = {
    spec: null,
    runtime: null,
    reqId: 0,
    calls: 0,
    lastSearch: null,
    lastFit: null,
    selectedJob: null,
    voice: true,
    speaking: false,
    personaKey: "blind",
    profile: PERSONAS.blind.profile,
    lastAgentText: "",
    demo: new URLSearchParams(location.search).has("demo"),
    busy: false,
  };

  const statusEl = () => $("#status-text");

  function setStatus(text) {
    statusEl().textContent = text;
  }

  /* ---------------------------------------------------------------- tracing */

  function pretty(value, maxLength) {
    let text;
    try {
      text = JSON.stringify(value, null, 2);
    } catch (err) {
      text = String(value);
    }
    if (maxLength && text.length > maxLength) text = text.slice(0, maxLength) + " …";
    return text;
  }

  function traceEntry(kind, method, summary, payload, ms) {
    const log = $("#trace-log");
    const item = el("li", { class: "trace-item " + kind },
      el("div", { class: "trace-row" },
        el("span", { class: "dir", text: kind === "call" ? "→" : "←" , "aria-hidden": "true" }),
        el("span", { class: "method", text: method }),
        ms !== undefined ? el("span", { class: "ms", text: ms.toFixed(1) + " ms" }) : null
      ),
      el("p", { class: "trace-summary", text: summary }),
      el("details", null,
        el("summary", { text: kind === "call" ? "Request payload" : "Response payload" }),
        el("pre", { text: pretty(payload, 4000) })
      )
    );
    log.appendChild(item);
    while (log.children.length > 42) log.removeChild(log.firstElementChild);
    log.scrollTop = log.scrollHeight;
    return item;
  }

  /** Send one JSON-RPC message through the in-page MCP runtime. */
  function rpc(method, params, options) {
    const opts = options || {};
    const id = state.reqId + 1;
    state.reqId = id;
    const message = { jsonrpc: "2.0", id, method };
    if (params !== undefined) message.params = params;

    traceEntry("call", method, summarizeCall(method, params), message);
    if (method === "tools/call") {
      state.calls += 1;
      $("#trace-count").textContent = state.calls + (state.calls === 1 ? " call" : " calls");
      setStatus("MCP · tools/call → " + params.name + " …");
    }

    const started = performance.now();
    const response = state.runtime.handle(message);
    const ms = performance.now() - started;
    const result = response && response.result ? response.result : null;
    traceEntry(
      response && response.error ? "error" : "result",
      response && response.error ? "error" : "result",
      summarizeResult(method, params, response),
      response,
      ms
    );
    if (response && response.error) throw new Error(response.error.code + ": " + response.error.message);
    if (opts.silent) return result;
    return result;
  }

  function summarizeCall(method, params) {
    if (method === "tools/call") {
      const args = params.arguments || {};
      const bits = [];
      if (args.job_id) bits.push(args.job_id);
      if (args.disability_type) bits.push(args.disability_type);
      if (args.work_mode && args.work_mode !== "any") bits.push(args.work_mode);
      if (args.keyword) bits.push('"' + args.keyword + '"');
      if (args.job_ids) bits.push(args.job_ids.length + " job ids");
      if (args.language) bits.push(args.language);
      return params.name + (bits.length ? " · " + bits.join(" · ") : "");
    }
    if (method === "tools/list") return "advertise the tool manifest";
    if (method === "initialize") return "open session";
    if (method === "notifications/initialized") return "client ready";
    if (method === "resources/list") return "list resources";
    return method;
  }

  function summarizeResult(method, params, response) {
    if (!response) return "notification sent (no reply expected)";
    if (response.error) return "error " + response.error.code + " · " + response.error.message;
    const result = response.result || {};
    if (method === "initialize") {
      return "session open · " + result.protocolVersion + " · " + result.serverInfo.name + " " + result.serverInfo.version;
    }
    if (method === "tools/list") return result.tools.length + " tools · " + result.tools.map((t) => t.name).join(", ");
    if (method === "tools/call") {
      const data = result.structuredContent || {};
      if (params.name === "search_accessible_jobs") {
        return data.returned + " of " + data.total_matched + " postings · top: " + (data.jobs[0] ? data.jobs[0].employer : "none");
      }
      if (params.name === "evaluate_job_fit") {
        return "JobFit " + data.score + "/100 · " + data.band_label + " · " + data.dimensions.length + " dimensions · " + data.blockers.length + " blocker(s)";
      }
      if (params.name === "get_accommodation_guide") {
        return data.label + " · " + data.assistive_technology.length + " devices · " + data.workplace_practices.length + " practices";
      }
      if (params.name === "format_voice_briefing") {
        return data.language + " · " + data.est_speech_seconds + " s · " + data.segments.length + " segments";
      }
      if (params.name === "get_job_detail") return data.employer + " · " + data.days_left + " day(s) left";
      return "ok";
    }
    return "ok";
  }

  /* ------------------------------------------------------------- transcript */

  function addMessage(role, text, meta) {
    const body = el("div", { class: "msg-body" }, el("p", { text }));
    if (meta) body.appendChild(el("span", { class: "meta", text: meta }));
    const node = el("div", { class: "msg msg-" + role },
      el("span", { class: "avatar", "aria-hidden": "true", text: role === "user" ? "You" : "AI" }),
      body
    );
    const transcript = $("#transcript");
    transcript.appendChild(node);
    transcript.scrollTop = transcript.scrollHeight;
    if (role === "agent") state.lastAgentText = text;
    return node;
  }

  /* --------------------------------------------------------------- rendering */

  function ring(score, size) {
    const radius = size / 2 - 4;
    const circumference = 2 * Math.PI * radius;
    const offset = circumference * (1 - Math.max(0, Math.min(100, score)) / 100);
    const color = score >= 85 ? "var(--accent)" : score >= 70 ? "var(--accent)" : score >= 55 ? "var(--warn)" : "var(--danger)";
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("width", size);
    svg.setAttribute("height", size);
    svg.setAttribute("viewBox", "0 0 " + size + " " + size);
    svg.setAttribute("aria-hidden", "true");
    const track = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    track.setAttribute("cx", size / 2);
    track.setAttribute("cy", size / 2);
    track.setAttribute("r", radius);
    track.setAttribute("fill", "none");
    track.setAttribute("stroke", "rgba(148,163,184,0.22)");
    track.setAttribute("stroke-width", size > 60 ? 6 : 4);
    const arc = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    arc.setAttribute("cx", size / 2);
    arc.setAttribute("cy", size / 2);
    arc.setAttribute("r", radius);
    arc.setAttribute("fill", "none");
    arc.setAttribute("stroke", color);
    arc.setAttribute("stroke-width", size > 60 ? 6 : 4);
    arc.setAttribute("stroke-linecap", "round");
    arc.setAttribute("stroke-dasharray", circumference.toFixed(2));
    arc.setAttribute("stroke-dashoffset", offset.toFixed(2));
    svg.appendChild(track);
    svg.appendChild(arc);
    return svg;
  }

  function deadlineTag(card) {
    const left = card.days_left;
    if (left <= 0) return el("span", { class: "tag soon", text: "closes today" });
    return el("span", { class: "tag" + (left <= 5 ? " soon" : ""), text: "D-" + left });
  }

  function renderJobs(data, filters) {
    const empty = $("#empty-state");
    if (empty) empty.hidden = true;
    const list = $("#job-list");
    list.textContent = "";
    data.jobs.forEach((card) => {
      const actions = el("div", { class: "job-actions" },
        el("button", {
          class: "mini", type: "button",
          onclick: () => evaluateJob(card.job_id),
          "aria-label": "Evaluate JobFit for " + card.title,
          text: "JobFit",
        }),
        el("button", {
          class: "mini ghost", type: "button",
          onclick: () => showGuide(card.job_id),
          "aria-label": "Accommodation guide for " + card.title,
          text: "Guide",
        })
      );
      const ringNode = el("div", { class: "ring", title: "Accessibility index " + card.accessibility_index + " of 100" },
        ring(card.accessibility_index, 44),
        el("span", { class: "val", text: String(card.accessibility_index) })
      );
      const card$ = el("li", { class: "job-card" + (state.selectedJob === card.job_id ? " selected" : ""), dataset: { jobId: card.job_id } },
        el("div", null,
          el("p", { class: "job-title", text: card.title }),
          el("p", { class: "job-sub", text: card.employer + " · " + card.employer_type + " · " + card.region }),
          el("div", { class: "job-tags" },
            el("span", { class: "tag" + (card.work_mode === "remote" ? " remote" : ""), text: card.work_mode }),
            el("span", { class: "tag", text: card.role_label }),
            deadlineTag(card),
            el("span", { class: "tag", text: card.wage })
          )
        ),
        el("div", { class: "job-actions" }, ringNode, actions)
      );
      list.appendChild(card$);
    });

    $("#results-panel").hidden = false;
    const parts = [];
    parts.push(data.returned + " of " + data.total_matched);
    if (filters.disability_type) parts.push(filters.disability_type);
    if (filters.work_mode && filters.work_mode !== "any") parts.push(filters.work_mode);
    if (filters.keyword) parts.push('"' + filters.keyword + '"');
    $("#results-meta").textContent = parts.join(" · ");
    layoutPanels();
  }

  function layoutPanels() {
    const panels = $("#panels");
    panels.classList.toggle("has-fit", !$("#fit-panel").hidden);
  }

  function renderFit(fit) {
    const body = $("#fit-body");
    body.textContent = "";
    const selected = state.selectedJob;

    const top = el("div", { class: "fit-top" },
      el("div", { class: "fit-score", "aria-hidden": "true" }, ring(fit.score, 84), el("div", { class: "num" }, el("b", { text: String(fit.score) }), el("span", { text: "of 100" }))),
      el("div", null,
        el("p", { class: "fit-band", text: fit.band_label + " · " + fit.band_label_ko }),
        el("p", { class: "fit-job", text: fit.job.title }),
        el("p", { class: "fit-job", text: fit.job.employer + " · " + fit.job.work_mode + " · " + fit.job.deadline + " · D-" + fit.job.days_left }),
        el("p", { class: "fit-verdict", text: fit.verdict === "review_before_applying" ? "Review before applying — " + fit.blockers.length + " blocker(s)" : "No hard blockers in this posting" })
      )
    );

    const dims = el("ul", { class: "dims", role: "list" });
    fit.dimensions.forEach((dim) => {
      dims.appendChild(el("li", { class: "dim" },
        el("span", { class: "dim-label", text: dim.label, title: "Weight " + dim.weight + "% of the JobFit score" }),
        el("span", { class: "dim-track", role: "img", "aria-label": dim.label + " " + dim.score + " of 100" },
          el("span", { class: "dim-fill", style: "width:" + dim.score + "%", dataset: { low: String(dim.score < 55) } })
        ),
        el("span", { class: "dim-value", text: String(dim.score) })
      ));
    });

    const wrap = el("div", { class: "fit-scroll" }, top);

    if (fit.blockers.length) {
      const items = fit.blockers.map((b) => el("li", { text: b.message }));
      wrap.appendChild(el("div", { class: "fit-section" }, el("h3", { text: "Blockers" }), el("ul", { class: "flag-list", role: "list" }, ...items)));
    }

    wrap.appendChild(dims);
    if (fit.accommodations_needed.length) {
      wrap.appendChild(el("div", { class: "fit-section" },
        el("h3", { text: "Accommodations this posting needs" }),
        el("ul", { class: "accom-list", role: "list" }, ...fit.accommodations_needed.map((a) => el("li", { text: a.label })))
      ));
    }
    wrap.appendChild(el("div", { class: "fit-section" },
      el("h3", { text: "Next steps" }),
      el("ul", { class: "next-list", role: "list" }, ...fit.next_steps.map((s) => el("li", { text: s })))
    ));
    const assumptions = fit.assumptions.map((a) => a.field + "=" + a.value).join(", ");
    if (assumptions) {
      wrap.appendChild(el("p", { class: "panel-meta", style: "text-align:left;margin-top:8px", text: "Assumptions · " + assumptions }));
    }

    body.appendChild(wrap);
    $("#fit-panel").hidden = false;
    layoutPanels();
    state.lastFit = fit;
    state.selectedJob = fit.job.job_id;
    document.querySelectorAll(".job-card").forEach((card) => {
      card.classList.toggle("selected", card.dataset.jobId === state.selectedJob);
    });
  }

  function renderGuide(guide) {
    const empty = $("#empty-state");
    if (empty) empty.hidden = true;
    let panel = $("#guide-panel");
    if (!panel) {
      panel = el("section", { class: "panel wide", id: "guide-panel", "aria-labelledby": "guide-h" },
        el("header", { class: "panel-head" },
          el("h2", { id: "guide-h", text: "Accommodation guide" }),
          el("span", { class: "panel-meta", id: "guide-meta" })
        ),
        el("div", { id: "guide-body" })
      );
      $("#briefing-panel").before(panel);
    }
    const body = $("#guide-body");
    body.textContent = "";
    $("#guide-meta").textContent = guide.label + " · " + (guide.job_role || "general");

    const tech = el("ul", { class: "guide-list", role: "list" });
    guide.assistive_technology.slice(0, 4).forEach((item) => {
      tech.appendChild(el("li", null,
        el("strong", { text: item.name_en }),
        el("span", { class: "job-sub", text: " · " + item.name_ko }),
        el("p", { class: "guide-why", text: item.why })
      ));
    });
    body.appendChild(el("div", { class: "fit-section" }, el("h3", { text: "Assistive technology" }), tech));

    const practices = el("ul", { class: "next-list", role: "list" }, ...guide.workplace_practices.map((p) => el("li", { text: p })));
    body.appendChild(el("div", { class: "fit-section" }, el("h3", { text: "Workplace practices" }), practices));

    const funding = el("ul", { class: "accom-list", role: "list" }, ...guide.funding.map((f) => el("li", { text: f.name_en + " · " + f.name_ko })));
    body.appendChild(el("div", { class: "fit-section" }, el("h3", { text: "Funding routes in Korea" }), funding));

    if (guide.role_note) body.appendChild(el("p", { class: "fit-job", style: "margin-top:9px", text: "Role note · " + guide.role_note }));
    panel.hidden = false;
  }

  function renderBriefing(data) {
    const empty = $("#empty-state");
    if (empty) empty.hidden = true;
    const body = $("#briefing-body");
    body.textContent = "";
    $("#briefing-meta").textContent = data.language + " · ~" + data.est_speech_seconds + " s · " + data.speech.lang + " @ " + data.speech.rate + "x";

    const text = el("p", { class: "briefing-text", lang: data.language === "ko" ? "ko" : "en", text: data.text });
    body.appendChild(text);

    const segs = el("div", { class: "seg-list", role: "group", "aria-label": "Replay one segment" });
    data.segments.forEach((seg, index) => {
      segs.appendChild(el("button", {
        type: "button",
        text: seg.label.replace("_", " "),
        onclick: () => speak(seg.text, data.speech.lang),
        "aria-label": "Replay " + seg.label.replace("_", " ") + ": " + seg.text,
      }));
    });
    body.appendChild(segs);
    body.appendChild(el("p", { class: "panel-meta", style: "text-align:left;margin-top:8px", text: "a11y · " + data.a11y_notes[1] }));
    $("#briefing-panel").hidden = false;
  }

  /* ------------------------------------------------------------------ voice */

  function looksKorean(text) {
    return (text.match(/[\u3131-\uD79D]/g) || []).length > text.length * 0.15;
  }

  function speak(text, lang) {
    const target = lang || (looksKorean(text) ? "ko-KR" : "en-US");
    if (!state.voice) return;
    if (typeof window.speechSynthesis === "undefined") {
      setStatus("Speech synthesis is not available in this browser — the transcript is ready for a screen reader.");
      return;
    }
    try {
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(text.slice(0, 600));
      utterance.lang = target;
      utterance.rate = 0.95;
      utterance.pitch = 1;
      const voices = window.speechSynthesis.getVoices();
      const match = voices.find((v) => v.lang === target) || voices.find((v) => v.lang.slice(0, 2) === target.slice(0, 2));
      if (match) utterance.voice = match;
      utterance.onstart = () => {
        state.speaking = true;
        setStatus("Speaking · " + target);
      };
      utterance.onend = utterance.onerror = () => {
        state.speaking = false;
        setStatus("Ready · MCP session open · " + state.calls + (state.calls === 1 ? " tool call" : " tool calls"));
      };
      window.speechSynthesis.speak(utterance);
    } catch (err) {
      setStatus("Speech synthesis failed: " + err.message);
    }
  }

  /* ------------------------------------------------------------------ agent */

  function parseIntent(text) {
    const t = text.toLowerCase();
    const jobMatch = text.match(/(kb-\d+|kead-[a-z0-9]+)/);
    const wantsFit = /(잡핏|jobfit|job fit|evaluate|score|평가)/.test(t);
    const wantsGuide = /(보조|편의|지원 ?제도|accommodation|assistive|adjustment)/.test(t);
    const wantsBrief = /(브리핑|briefing|read aloud|읽어|말해|들려)/.test(t);
    const filters = {};

    const disabilityMap = [
      ["visual", /(시각|맹인|저시력|visual|blind|low vision)/],
      ["physical", /(지체|휠체어|physical|wheelchair|mobility)/],
      ["hearing", /(청각|농인|hearing|deaf)/],
      ["speech", /(언어장애|speech|nonverbal)/],
      ["cognitive", /(인지|정신|cognitive|mental)/],
      ["chronic", /(지병|만성|chronic|illness)/],
    ];
    for (const [key, pattern] of disabilityMap) {
      if (pattern.test(t)) { filters.disability_type = key; break; }
    }
    if (/(재택|remote|work from home|在家)/.test(t)) filters.work_mode = "remote";
    else if (/(혼합|hybrid)/.test(t)) filters.work_mode = "hybrid";
    else if (/(출근|on ?site|office job)/.test(t)) filters.work_mode = "onsite";

    const keywordMap = ["사무", "데이터", "라벨", "상담", "리서치", "조사", "모니터", "콘텐츠", "교육", "청소", "바리스타", "개발", "관제", "행정", "인턴", "admin", "data", "support", "research"];
    for (const word of keywordMap) {
      if (t.indexOf(word) >= 0) { filters.keyword = word; break; }
    }

    if (jobMatch) {
      if (wantsGuide) return { kind: "guide", jobId: jobMatch[0] };
      return { kind: "fit", jobId: jobMatch[0] };
    }
    if (wantsGuide) return { kind: "guide", filter: filters };
    if (wantsBrief) return { kind: "briefing", filter: filters };
    if (wantsFit && state.lastSearch && state.lastSearch.jobs.length) {
      return { kind: "fit", jobId: state.lastSearch.jobs[0].job_id };
    }
    return { kind: "search", filter: filters };
  }

  function describeProfile() {
    const p = state.profile;
    const tech = p.assistive_tech.length ? p.assistive_tech.join(", ") : "no assistive tech";
    return p.disability_type + " · " + p.severity + " · " + tech + " · commute: " + p.commute_range;
  }

  async function handleQuery(text) {
    if (state.busy) return;
    state.busy = true;
    try {
      const clean = text.trim();
      addMessage("user", clean);
      const intent = parseIntent(clean);
      if (intent.kind === "search") return await runSearch(intent.filter);
      if (intent.kind === "fit") return await evaluateJob(intent.jobId);
      if (intent.kind === "guide") return await showGuide(intent.jobId, (intent.filter || {}).disability_type);
      if (intent.kind === "briefing") return await runBriefing(intent.filter);
    } finally {
      state.busy = false;
      setStatus("Ready · MCP session open · " + state.calls + (state.calls === 1 ? " tool call" : " tool calls"));
    }
  }

  async function runSearch(filter) {
    const f = Object.assign({}, filter);
    if (!f.disability_type) {
      f.disability_type = state.profile.disability_type;
    }
    f.work_mode = f.work_mode || "any";
    f.limit = 6;

    let result = rpc("tools/call", { name: "search_accessible_jobs", arguments: f });
    let data = result.structuredContent;
    let relaxed = false;
    if (!data.jobs.length && f.keyword) {
      delete f.keyword;
      result = rpc("tools/call", { name: "search_accessible_jobs", arguments: f });
      data = result.structuredContent;
      relaxed = true;
    }
    renderJobs(data, data.query);
    state.lastSearch = data;

    const top = data.jobs[0];
    let reply;
    if (!top) {
      reply = "No posting matched that combination. Try removing the role keyword, or switch the profile to see other arrangements.";
    } else {
      const when = top.days_left === 0 ? "closing today" : "closing in " + top.days_left + " days";
      reply =
        "I found " + data.total_matched + " " + (data.query.work_mode === "remote" ? "remote " : "") +
        "posting" + (data.total_matched === 1 ? "" : "s") + " for a " + data.query.disability_type + " profile" +
        (relaxed ? " (I dropped the role keyword to widen the search)" : "") + ". " +
        "The strongest option is " + top.employer + " — " + top.role_label + ", " + when + ". " +
        "Say “JobFit” on a posting to see the six-dimension breakdown, or ask for the accommodation guide.";
    }
    addMessage("agent", reply, "search_accessible_jobs · " + data.returned + "/" + data.total_matched + " · accessibility-ranked");
    speak(reply);
    return data;
  }

  async function evaluateJob(jobId) {
    if (!jobId) {
      const reply = "Run a search first, then I can evaluate one of the postings.";
      addMessage("agent", reply);
      speak(reply);
      return null;
    }
    const result = rpc("tools/call", {
      name: "evaluate_job_fit",
      arguments: { job_id: jobId, user_profile: state.profile },
    });
    const fit = result.structuredContent;
    renderFit(fit);
    const blocker = fit.blockers[0];
    const reply =
      "JobFit " + fit.score + " out of 100 for " + fit.job.employer + ", " + fit.job.role_label + ". " +
      (blocker
        ? "Good on paper, but there is " + fit.blockers.length + " blocker: " + blocker.message.toLowerCase() + ". "
        : "No hard blockers. ") +
      "Sensory " + fit.dimensions[0].score + ", physical " + fit.dimensions[1].score + ", work mode " + fit.dimensions[2].score + ". " +
      (fit.accommodations_needed.length ? "It would need " + fit.accommodations_needed.length + " accommodation(s), and the next button has the detail." : "");
    addMessage("agent", reply, "evaluate_job_fit · " + jobId + " · " + describeProfile());
    speak(reply);
    return fit;
  }

  async function showGuide(jobId, disability) {
    const args = { disability_type: disability || state.profile.disability_type };
    if (jobId) args.job_id = jobId;
    const result = rpc("tools/call", { name: "get_accommodation_guide", arguments: args });
    const guide = result.structuredContent;
    renderGuide(guide);
    const reply =
      "For " + guide.label.toLowerCase() + ", the guide lists " + guide.assistive_technology.length + " devices, " +
      guide.workplace_practices.length + " workplace practices and " + guide.funding.length + " funding routes. " +
      "Start with " + guide.assistive_technology[0].name_en + " — " + guide.assistive_technology[0].why;
    addMessage("agent", reply, "get_accommodation_guide · " + guide.label + (guide.job_role ? " · " + guide.job_role : ""));
    speak(reply);
    return guide;
  }

  async function runBriefing(filter) {
    const ids = state.lastSearch ? state.lastSearch.jobs.slice(0, 3).map((j) => j.job_id) : [];
    const args = {
      user_profile: Object.assign({}, state.profile, { language: "ko" }),
      language: "ko",
      max_seconds: 60,
    };
    if (ids.length) args.job_ids = ids;
    const result = rpc("tools/call", { name: "format_voice_briefing", arguments: args });
    const data = result.structuredContent;
    renderBriefing(data);
    addMessage(
      "agent",
      "The briefing is ready in Korean: " + data.jobs.length + " postings, about " + data.est_speech_seconds + " seconds at 0.95× speed. Press play to hear it.",
      "format_voice_briefing · ko · " + data.est_speech_seconds + "s"
    );
    speak(data.plain_text, data.speech.lang);
    return data;
  }

  /* ------------------------------------------------------------- ui bindings */

  function setTheme(contrast) {
    document.documentElement.dataset.theme = contrast ? "contrast" : "midnight";
    $("#btn-contrast").setAttribute("aria-pressed", String(contrast));
  }

  function setFont(large) {
    document.documentElement.dataset.font = large ? "large" : "";
    $("#btn-font").setAttribute("aria-pressed", String(large));
  }

  function setVoice(on) {
    state.voice = on;
    $("#btn-voice").setAttribute("aria-pressed", String(on));
    if (!on && window.speechSynthesis) window.speechSynthesis.cancel();
  }

  function bind() {
    $("#ask-form").addEventListener("submit", (event) => {
      event.preventDefault();
      const input = $("#query");
      const text = input.value.trim();
      if (!text) return;
      input.value = "";
      handleQuery(text);
    });

    document.querySelectorAll(".chip").forEach((chip) => {
      chip.addEventListener("click", () => handleQuery(chip.dataset.command));
    });

    $("#btn-contrast").addEventListener("click", () => setTheme($("#btn-contrast").getAttribute("aria-pressed") !== "true"));
    $("#btn-font").addEventListener("click", () => setFont($("#btn-font").getAttribute("aria-pressed") !== "true"));
    $("#btn-voice").addEventListener("click", () => setVoice($("#btn-voice").getAttribute("aria-pressed") !== "true"));

    $("#persona").addEventListener("change", (event) => {
      const key = event.target.value;
      state.personaKey = key;
      state.profile = PERSONAS[key].profile;
      $("#persona-note").textContent = PERSONAS[key].note;
      state.lastFit = null;
      state.selectedJob = null;
      const reply = "Profile switched to " + PERSONAS[key].label + ". Ask again and I will re-rank with this profile.";
      addMessage("agent", reply, "profile · " + describeProfile());
      speak(reply);
    });

    $("#fit-speak").addEventListener("click", () => {
      const fit = state.lastFit;
      if (!fit) return;
      speak(
        "JobFit " + fit.score + " out of 100 for " + fit.job.employer + ". " +
        fit.dimensions.map((d) => d.label + " " + d.score).join(". ") + ". " +
        fit.next_steps.join(" ")
      );
    });

    $("#btn-mic").addEventListener("click", startListening);

    document.addEventListener("keydown", (event) => {
      if (!event.altKey) return;
      const key = event.key.toLowerCase();
      if (key === "h") { event.preventDefault(); setTheme($("#btn-contrast").getAttribute("aria-pressed") !== "true"); }
      if (key === "f") { event.preventDefault(); setFont($("#btn-font").getAttribute("aria-pressed") !== "true"); }
      if (key === "v") { event.preventDefault(); setVoice(!state.voice); }
      if (key === "m") { event.preventDefault(); startListening(); }
      if (key === "1") { event.preventDefault(); $("#query").focus(); }
      if (key === "2") { event.preventDefault(); $("#trace-log").setAttribute("tabindex", "-1"); $("#trace-log").focus(); }
      if (key === "r") { event.preventDefault(); if (state.lastAgentText) speak(state.lastAgentText); }
    });
  }

  function startListening() {
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    const button = $("#btn-mic");
    if (!Recognition) {
      setStatus("Voice input is not available in this browser. Type your request — the rest of the agent is unchanged.");
      $("#query").focus();
      return;
    }
    const recognition = new Recognition();
    recognition.lang = looksKorean($("#query").placeholder) ? "ko-KR" : "ko-KR";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    button.classList.add("listening");
    button.setAttribute("aria-pressed", "true");
    setStatus("Listening… speak now");
    recognition.onresult = (event) => {
      const said = event.results[0][0].transcript;
      button.classList.remove("listening");
      button.setAttribute("aria-pressed", "false");
      handleQuery(said);
    };
    recognition.onerror = () => {
      button.classList.remove("listening");
      button.setAttribute("aria-pressed", "false");
      setStatus("Voice input stopped. Type your request or try again.");
    };
    recognition.onend = () => {
      button.classList.remove("listening");
      button.setAttribute("aria-pressed", "false");
    };
    try {
      recognition.start();
    } catch (err) {
      setStatus("Voice input could not start: " + err.message);
    }
  }

  /* -------------------------------------------------------------- demo hooks */

  function setupDemo() {
    if (!state.demo) return;
    document.body.classList.add("demo");
    const caption = $("#caption");
    caption.hidden = false;
    window.__demoCaption = (html) => {
      caption.innerHTML = html;
    };
    window.__demoCaption("Ilnaru Voice &amp; JobFit — <b>MCP agent</b> for disability-inclusive hiring");
    window.__demo = {
      ask: (text) => handleQuery(text),
      search: (filter) => runSearch(filter || {}),
      evaluate: (jobId) => evaluateJob(jobId),
      guide: (jobId, disability) => showGuide(jobId, disability),
      briefing: () => runBriefing(),
      profile: (key) => {
        state.personaKey = key;
        state.profile = PERSONAS[key].profile;
        $("#persona").value = key;
        $("#persona-note").textContent = PERSONAS[key].note;
      },
      theme: (contrast) => setTheme(!!contrast),
      font: (large) => setFont(!!large),
      voice: (on) => setVoice(!!on),
      caption: (html) => window.__demoCaption(html),
      states: () => ({ calls: state.calls, selected: state.selectedJob, fit: state.lastFit && state.lastFit.score }),
    };
  }

  /* ------------------------------------------------------------------- boot */

  async function boot() {
    setupDemo();
    bind();
    $("#persona-note").textContent = PERSONAS[state.personaKey].note;

    try {
      const response = await fetch("assets/mcp-spec.json");
      state.spec = await response.json();
    } catch (err) {
      setStatus("Could not load assets/mcp-spec.json — serve this page over HTTP (GitHub Pages does).");
      return;
    }
    if (!window.IlnaruMcp) {
      setStatus("MCP runtime failed to load (mcp-runtime.js).");
      return;
    }
    state.runtime = window.IlnaruMcp.createRuntime(state.spec);
    window.__runtime = state.runtime;  // exposed for the parity test and for judges to poke at

    rpc("initialize", {
      protocolVersion: "2025-06-18",
      capabilities: { roots: { listChanged: false } },
      clientInfo: { name: "ilnaru-web-demo", version: "1.0.0" },
    });
    state.runtime.handle({ jsonrpc: "2.0", method: "notifications/initialized" });
    traceEntry("call", "notifications/initialized", "client ready", { jsonrpc: "2.0", method: "notifications/initialized" });
    const list = rpc("tools/list");
    setStatus(
      "MCP 2025-06-18 ready · " + list.tools.length + " tools · " +
      state.spec.jobs_doc.jobs.length + " postings · data captured 2026-12-13 · runs entirely in this page"
    );
    addMessage(
      "agent",
      "Hi — I am the Ilnaru JobFit agent. Tell me your disability type and the work you want, in Korean or English, " +
      "and I will search the disability-inclusive job catalog, score each posting for fit, and read the result aloud. " +
      "Nothing is sent to a server: the MCP tools run inside this page.",
      "session · " + Object.keys(state.spec.manifest.tools).length + " tools · " + state.spec.jobs_doc.jobs.length + " postings"
    );
    window.__mcpReady = true;
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
