/*!
 * Ilnaru Voice & JobFit — in-browser MCP runtime.
 *
 * This file is a line-by-line port of `mcp_server/` (catalog.py, scoring.py,
 * tools.py, server.py) so the static GitHub Pages demo can speak the real MCP
 * JSON-RPC protocol without a backend. Tool schemas, the job catalog and the
 * model parameters are loaded from `assets/mcp-spec.json`, which is exported
 * from the Python server, and `tests/test_web_parity.py` asserts that this
 * runtime returns byte-equivalent structured results to the Python server.
 *
 * Protocol: MCP 2025-06-18 over newline-delimited JSON-RPC 2.0 (in-page transport).
 */
(function (global) {
  "use strict";

  const PARSE_ERROR = -32700;
  const INVALID_REQUEST = -32600;
  const METHOD_NOT_FOUND = -32601;
  const INVALID_PARAMS = -32602;
  const INTERNAL_ERROR = -32603;

  const AXIS_WEIGHT = { vision: 2, hearing: 2, speech: 1, physical: 2, mobility: 2, cognitive: 1 };
  const GAP_ACCOMMODATIONS = {
    vision: ["screen_reader", "screen_magnifier", "ocr_scanner"],
    hearing: ["captioning", "text_relay"],
    speech: ["aac_device", "text_relay"],
    physical: ["voice_input", "ergonomic_input"],
    mobility: ["workplace_access"],
    cognitive: ["task_checklists"],
  };
  const EXTRA_LABELS = {
    workplace_access: ["Step-free access and a desk near the entrance", "무단차 동선과 출입구 가까운 자리"],
  };
  const BAND_LABELS = {
    strong_match: ["Strong match", "지원 권장"],
    good_match: ["Good match", "지원 가능"],
    conditional: ["Conditional", "조건 확인 필요"],
    low_match: ["Low match", "다른 공고 권장"],
  };
  const INSTRUCTIONS =
    "Ilnaru Voice & JobFit agent tools. Start with search_accessible_jobs (pass a disability_type and " +
    "work_mode='remote' for voice-first job seeking), then evaluate_job_fit for a shortlist, " +
    "get_accommodation_guide for the adjustments a role needs, and format_voice_briefing to produce a " +
    "screen-reader- and TTS-ready summary. All data is a 2026-12 capture of public postings; apply through " +
    "the original posting linked in each result.";

  const clamp = (value, low = 0, high = 100) => Math.max(low, Math.min(high, value));

  function kstToday() {
    const now = new Date(Date.now() + 9 * 3600 * 1000);
    return { y: now.getUTCFullYear(), m: now.getUTCMonth() + 1, d: now.getUTCDate() };
  }

  function dayNumber(dateStr) {
    const [y, m, d] = dateStr.split("-").map(Number);
    return Date.UTC(y, m - 1, d) / 86400000;
  }

  function todayNumber(today) {
    const t = today || kstToday();
    return Date.UTC(t.y, t.m - 1, t.d) / 86400000;
  }

  function daysLeft(job, today) {
    return Math.round(dayNumber(job.deadline) - todayNumber(today));
  }

  function capacityFor(spec, disabilityType, severity) {
    const base = spec.accommodations.baseline_capacity[disabilityType];
    const adjust = spec.accommodations.severity_adjust[severity] || 0;
    const limited = spec.accommodations.limit_axes[disabilityType];
    const out = {};
    for (const axis of spec.accommodations.axes) {
      let value = base[axis] + (limited.indexOf(axis) >= 0 ? adjust : 0);
      out[axis] = Math.max(1, Math.min(5, value));
    }
    return out;
  }

  function mitigationsFor(spec, tech, visionTask) {
    const table = spec.accommodations.mitigations;
    const effectiveness = spec.accommodations.vision_task_effectiveness || {};
    const out = {};
    for (const axis of spec.accommodations.axes) out[axis] = 0;
    for (const item of tech || []) {
      const add = table[item] || {};
      for (const axis of Object.keys(add)) {
        let amount = add[axis];
        if (axis === "vision" && Object.prototype.hasOwnProperty.call(effectiveness, item)) {
          const ratio = effectiveness[item][visionTask] === undefined ? 100 : effectiveness[item][visionTask];
          amount = Math.floor((amount * ratio) / 100);
        }
        out[axis] += amount;
      }
    }
    return out;
  }

  function accessibilityIndex(spec, job, baseCap, mitigations) {
    const mitig = {};
    for (const axis of spec.accommodations.axes) mitig[axis] = (mitigations && mitigations[axis]) || 0;
    let penalty = 0;
    for (const axis of Object.keys(AXIS_WEIGHT)) {
      const effective = Math.max(1, job.demands[axis] - mitig[axis]);
      penalty += Math.max(0, effective - baseCap[axis]) * AXIS_WEIGHT[axis];
    }
    return clamp(100 - penalty * 6);
  }

  function neutralCap(spec) {
    const cap = {};
    for (const axis of spec.accommodations.axes) cap[axis] = 4;
    return cap;
  }

  /* ------------------------------------------------------------------ catalog */

  function searchJobs(spec, opts, today) {
    const jobs = spec.jobs_doc.jobs;
    const disabilityType = opts.disability_type || null;
    const workMode = opts.work_mode || "any";
    const keyword = (opts.keyword || "").trim().toLowerCase();
    const region = (opts.region || "").trim().toLowerCase();
    const closingWithin = opts.closing_within_days;
    const includeClosingToday = !!opts.include_closing_today;
    const limit = opts.limit === undefined ? 5 : opts.limit;
    const baseCap = disabilityType ? capacityFor(spec, disabilityType, "moderate") : null;

    const matched = [];
    for (const job of jobs) {
      const left = daysLeft(job, today);
      if (left < 0) continue;
      if (left === 0 && !includeClosingToday) continue;
      if (workMode && workMode !== "any" && job.work_mode !== workMode) continue;
      if (disabilityType && job.supports.indexOf(disabilityType) < 0) continue;
      if (closingWithin !== undefined && closingWithin !== null && left > closingWithin) continue;
      if (region && region !== "any" && job.region.toLowerCase().indexOf(region) < 0) continue;
      if (keyword) {
        const haystack = [job.title, job.employer, job.role_label, job.region, job.employer_type]
          .concat(job.tasks || [])
          .concat(job.tools || [])
          .join(" ")
          .toLowerCase();
        if (haystack.indexOf(keyword) < 0) continue;
      }
      const accessibility = accessibilityIndex(spec, job, baseCap || neutralCap(spec));
      matched.push({ accessibility, left, job });
    }
    matched.sort((a, b) => (b.accessibility - a.accessibility) || (a.left - b.left));
    const total = matched.length;
    const selected = matched.slice(0, Math.max(1, Math.min(limit, 20)));
    return {
      jobs: selected.map((row) => row.job),
      meta: {
        total_matched: total,
        returned: selected.length,
        filters: {
          disability_type: opts.disability_type || null,
          work_mode: workMode,
          keyword: opts.keyword || null,
          region: opts.region || null,
          closing_within_days: closingWithin === undefined ? null : closingWithin,
          include_closing_today: includeClosingToday,
        },
      },
    };
  }

  function jobCard(spec, job, today, disabilityType) {
    const card = {
      job_id: job.id,
      title: job.title,
      employer: job.employer,
      employer_type: job.employer_type,
      role_family: job.role_family,
      role_label: job.role_label,
      vision_task: job.vision_task || "text",
      region: job.region,
      work_mode: job.work_mode,
      employment_type: job.employment_type,
      wage: job.wage,
      deadline: job.deadline,
      days_left: daysLeft(job, today),
      accommodation_readiness: job.accommodation_readiness,
      supports: job.supports.slice(),
      listing_url: job.listing_url,
      original_url: job.original_url || null,
      branch: job.branch,
      tasks: (job.tasks || []).slice(),
    };
    card.accessibility_index = disabilityType
      ? accessibilityIndex(spec, job, capacityFor(spec, disabilityType, "moderate"))
      : accessibilityIndex(spec, job, neutralCap(spec));
    return card;
  }

  /* ------------------------------------------------------------------ scoring */

  function normalizeProfile(raw) {
    raw = raw || {};
    const assumptions = [];
    const disabilityType = raw.disability_type || "physical";
    let severity = raw.severity;
    if (!severity) {
      severity = "moderate";
      assumptions.push({ field: "severity", value: severity, reason: "not provided; moderate assumed" });
    }
    let commute = raw.commute_range;
    if (!commute) {
      commute = severity !== "severe" ? "under_60min" : "none";
      assumptions.push({ field: "commute_range", value: commute, reason: "not provided; derived from severity" });
    }
    let experience = raw.experience_years;
    if (experience === undefined || experience === null) {
      experience = 0;
      assumptions.push({ field: "experience_years", value: "0", reason: "not provided" });
    }
    const tech = (raw.assistive_tech || []).filter((t) => Object.prototype.hasOwnProperty.call(SPEC.accommodations.mitigations, t));
    const unknown = (raw.assistive_tech || []).filter((t) => !Object.prototype.hasOwnProperty.call(SPEC.accommodations.mitigations, t));
    if (unknown.length) {
      assumptions.push({
        field: "assistive_tech",
        value: unknown.join(", "),
        reason: "not in the assistive-technology catalogue; ignored",
      });
    }
    const preferred = (raw.preferred_roles || []).filter((r) => Object.prototype.hasOwnProperty.call(SPEC.manifest.role_groups, r));
    return {
      disability_type: disabilityType,
      severity,
      assistive_tech: tech,
      commute_range: commute,
      experience_years: parseInt(experience, 10) || 0,
      preferred_roles: preferred,
      capacity_overrides: raw.capacity_overrides || {},
      language: raw.language || "ko",
      assumptions,
    };
  }

  function skillFit(spec, job, profile) {
    const role = job.role_family;
    const preferred = profile.preferred_roles;
    let base;
    let reason;
    if (preferred.indexOf(role) >= 0) {
      base = 90;
      reason = job.role_label + " is one of the roles you asked for";
    } else if (preferred.some((r) => spec.manifest.role_groups[r] === spec.manifest.role_groups[role])) {
      base = 76;
      reason = job.role_label + " is close to the roles you asked for";
    } else {
      base = 66;
      reason = job.role_label + " is outside the roles you asked for";
    }
    const bonus = Math.min(profile.experience_years, 8);
    const score = clamp(base + bonus);
    if (profile.experience_years) reason += "; +" + bonus + " for experience";
    return [score, reason];
  }

  function workModeFit(job, profile) {
    const commute = profile.commute_range;
    const mode = job.work_mode;
    if (mode === "remote") return [100, "Fully remote — no commute"];
    if (mode === "hybrid") {
      const table = { none: 45, under_30min: 96, under_60min: 90, any: 94 };
      return [table[commute], "Hybrid — part of the week on site (commute: " + commute + ")"];
    }
    const table = { none: 15, under_30min: 96, under_60min: 82, any: 88 };
    let score = table[commute];
    if (profile.severity === "severe") score = Math.max(10, score - 8);
    return [score, "On site every day (commute: " + commute + ")"];
  }

  function sensoryNote(gaps, effective, cap, tech) {
    const parts = [];
    const pairs = [
      ["vision", "vision"],
      ["hearing", "hearing"],
      ["speech", "speech"],
    ];
    for (const [axis, label] of pairs) {
      if (gaps[axis]) parts.push(label + " demand " + effective[axis] + "/5 vs capacity " + cap[axis] + "/5");
    }
    if (!parts.length) {
      const used = tech && tech.length ? tech.join(", ") : "no assistive technology declared";
      return "Demand within capacity with " + used;
    }
    return parts.join("; ");
  }

  function physicalNote(gaps, effective, cap) {
    const parts = [];
    if (gaps.physical) parts.push("physical demand " + effective.physical + "/5 vs capacity " + cap.physical + "/5");
    if (gaps.mobility) parts.push("mobility demand " + effective.mobility + "/5 vs capacity " + cap.mobility + "/5");
    return parts.length ? parts.join("; ") : "Physical and mobility demand within capacity";
  }

  function blockersFor(job, gaps, profile) {
    const out = [];
    const messages = {
      vision: "Sight-dependent tasks exceed available vision support",
      hearing: "Listening-dependent tasks exceed available hearing support",
      speech: "Speaking-dependent tasks exceed available speech support",
      physical: "Physical workload exceeds current capacity",
      mobility: "Mobility demand exceeds current capacity",
      cognitive: "Cognitive load exceeds current capacity",
    };
    for (const axis of Object.keys(messages)) {
      let gap = gaps[axis];
      if (axis === "physical") gap = gaps.physical + gaps.mobility;
      if (gap >= 2) out.push({ code: axis + "_load", message: messages[axis], gap: String(gap) });
    }
    if (job.work_mode === "onsite" && profile.commute_range === "none") {
      out.push({
        code: "commute",
        message: "On-site role, but no commuting is possible with the current profile",
        gap: "n/a",
      });
    }
    return out;
  }

  function accommodationsNeeded(spec, job, gaps, profile) {
    const labels = spec.accommodations.mitigation_labels;
    const already = profile.assistive_tech;
    const out = [];
    const seen = {};
    for (const axis of spec.accommodations.axes) {
      if (gaps[axis] <= 0) continue;
      for (const key of GAP_ACCOMMODATIONS[axis]) {
        if (seen[key] || already.indexOf(key) >= 0) continue;
        seen[key] = true;
        let labelEn;
        let labelKo = "";
        if (EXTRA_LABELS[key]) {
          labelEn = EXTRA_LABELS[key][0];
          labelKo = EXTRA_LABELS[key][1];
        } else {
          labelEn = labels[key];
        }
        out.push({
          key,
          label: labelEn,
          label_ko: labelKo,
          for_axis: axis,
          reason: "covers a " + gaps[axis] + "-point " + axis + " gap in this posting",
        });
      }
    }
    if (out.length && parseInt(job.accommodation_readiness, 10) <= 2) {
      out.push({
        key: "confirm_with_employer",
        label: "Confirm adjustments with the employer before applying",
        label_ko: "지원 전 사업주와 조정 가능 여부 확인",
        for_axis: "general",
        reason: "this posting shows low accommodation readiness",
      });
    }
    return out.slice(0, 5);
  }

  function evaluateJob(spec, job, rawProfile, today) {
    const profile = normalizeProfile(rawProfile);
    const cap = capacityFor(spec, profile.disability_type, profile.severity);
    for (const axis of Object.keys(profile.capacity_overrides)) {
      if (Object.prototype.hasOwnProperty.call(cap, axis)) {
        const value = parseInt(profile.capacity_overrides[axis], 10);
        if (value >= 1 && value <= 5) {
          cap[axis] = value;
          profile.assumptions.push({ field: "capacity." + axis, value: String(value), reason: "explicit capacity override" });
        }
      }
    }
    const mitig = mitigationsFor(spec, profile.assistive_tech, job.vision_task || "text");
    const demand = job.demands;
    const effective = {};
    const gaps = {};
    for (const axis of spec.accommodations.axes) {
      effective[axis] = Math.max(1, demand[axis] - mitig[axis]);
      gaps[axis] = Math.max(0, effective[axis] - cap[axis]);
    }
    const sensoryGap = AXIS_WEIGHT.vision * gaps.vision + AXIS_WEIGHT.hearing * gaps.hearing + AXIS_WEIGHT.speech * gaps.speech;
    const physicalGap = AXIS_WEIGHT.physical * gaps.physical + AXIS_WEIGHT.mobility * gaps.mobility;
    const sensory = clamp(100 - 14 * sensoryGap);
    const physical = clamp(100 - 15 * physicalGap);
    const cognitive = clamp(100 - 18 * gaps.cognitive);
    const [skill, skillNote] = skillFit(spec, job, profile);
    const [modeScore, modeNote] = workModeFit(job, profile);
    const accommodation = clamp(50 + 10 * parseInt(job.accommodation_readiness, 10));
    const W = spec.accommodations.dimension_weights;

    const dimensions = [
      { key: "sensory", label: "Sensory fit", score: sensory, weight: W.sensory, note: sensoryNote(gaps, effective, cap, profile.assistive_tech) },
      { key: "physical", label: "Physical fit", score: physical, weight: W.physical, note: physicalNote(gaps, effective, cap) },
      { key: "work_mode", label: "Work mode fit", score: modeScore, weight: W.work_mode, note: modeNote },
      { key: "skill", label: "Role fit", score: skill, weight: W.skill, note: skillNote },
      {
        key: "accommodation",
        label: "Accommodation readiness",
        score: accommodation,
        weight: W.accommodation,
        note: "Employer/role readiness " + job.accommodation_readiness + "/5 — " + job.accommodation_notes,
      },
      {
        key: "cognitive",
        label: "Cognitive load fit",
        score: cognitive,
        weight: W.cognitive,
        note: "Cognitive demand " + demand.cognitive + "/5 against capacity " + cap.cognitive + "/5",
      },
    ];
    let total = 0;
    for (const d of dimensions) total += d.score * d.weight;
    const score = Math.floor(total / 100);
    const band = score >= 85 ? "strong_match" : score >= 70 ? "good_match" : score >= 55 ? "conditional" : "low_match";
    const blockers = blockersFor(job, gaps, profile);
    const accommodations = accommodationsNeeded(spec, job, gaps, profile);
    const verdict = blockers.length ? "review_before_applying" : band;
    const left = daysLeft(job, today);

    const nextSteps = [];
    if (blockers.length) nextSteps.push("Ask " + job.branch + " whether the flagged requirement can be adjusted before you apply.");
    nextSteps.push(job.original_url ? "Apply through the original posting." : "Apply through " + job.branch + " (referral — this posting has no original URL).");
    if (Object.keys(gaps).some((axis) => gaps[axis] > 0)) nextSteps.push("Request the accommodation list in writing before the interview.");
    if (left <= 7) nextSteps.push("Closing in " + left + " day(s) — apply this week.");

    const bandLabel = BAND_LABELS[band][0];
    return {
      model: spec.manifest.model,
      job: {
        job_id: job.id,
        title: job.title,
        employer: job.employer,
        role_label: job.role_label,
        region: job.region,
        work_mode: job.work_mode,
        deadline: job.deadline,
        days_left: left,
        listing_url: job.listing_url,
      },
      profile_used: {
        disability_type: profile.disability_type,
        severity: profile.severity,
        assistive_tech: profile.assistive_tech,
        commute_range: profile.commute_range,
        experience_years: profile.experience_years,
        preferred_roles: profile.preferred_roles,
        capacity: cap,
      },
      score,
      band,
      band_label: bandLabel,
      band_label_ko: BAND_LABELS[band][1],
      verdict,
      dimensions,
      blockers,
      accommodations_needed: accommodations,
      next_steps: nextSteps,
      assumptions: profile.assumptions,
      explain:
        score + "/100 — " + bandLabel.toLowerCase() + ". Sensory " + sensory + ", physical " + physical +
        ", work mode " + modeScore + ", accommodation " + accommodation + ".",
    };
  }

  /* -------------------------------------------------------------------- tools */

  let SPEC = null;

  function toolError(message) {
    return { content: [{ type: "text", text: "Error: " + message }], isError: true };
  }

  function searchAccessibleJobs(args, today) {
    const disability = args.disability_type || null;
    const workMode = args.work_mode || "any";
    const limit = args.limit === undefined ? 5 : parseInt(args.limit, 10);
    const result = searchJobs(SPEC, {
      disability_type: disability,
      work_mode: workMode,
      keyword: args.keyword,
      region: args.region,
      closing_within_days: args.closing_within_days,
      include_closing_today: args.include_closing_today,
      limit,
    }, today);
    const cards = result.jobs.map((job) => jobCard(SPEC, job, today, disability));
    const structured = {
      query: result.meta.filters,
      total_matched: result.meta.total_matched,
      returned: result.meta.returned,
      jobs: cards,
      dataset: { version: SPEC.jobs_doc.dataset.version, captured_at: SPEC.jobs_doc.dataset.captured_at },
      source_note:
        "Posting identity is from ilnaru.com; demand ratings are Geukrim AI enrichment. Apply through each original posting.",
    };
    let text;
    if (!cards.length) {
      text = "No posting matched those filters. Try removing the keyword or widening the work mode.";
    } else {
      const lines = [result.meta.total_matched + " posting(s) matched; showing " + cards.length + " ranked by accessibility."];
      for (const card of cards) {
        const when = card.days_left === 0 ? "closes today" : "D-" + card.days_left;
        lines.push(
          "- " + card.title + " / " + card.employer + " / " + card.work_mode + " / " + card.deadline + " (" + when + ")" +
          " / accessibility " + card.accessibility_index + "/100 / id " + card.job_id
        );
      }
      text = lines.join("\n");
    }
    return { content: [{ type: "text", text }], structuredContent: structured, isError: false };
  }

  function evaluateJobFit(args, today) {
    const job = findJob(args.job_id);
    if (!job) return toolError('Unknown job_id \'' + args.job_id + "'. Use search_accessible_jobs to get valid ids.");
    const profile = args.user_profile;
    if (!profile || typeof profile !== "object") return toolError("user_profile must be an object with at least disability_type");
    if (SPEC.manifest.disability_types.indexOf(profile.disability_type) < 0) {
      return toolError("user_profile.disability_type must be one of " + SPEC.manifest.disability_types.join(", "));
    }
    const result = evaluateJob(SPEC, job, profile, today);
    const lines = [
      "JobFit " + result.score + "/100 (" + result.band_label + ") for " + result.job.title + " at " + result.job.employer + ".",
      "Dimensions: " + result.dimensions.map((d) => d.label + " " + d.score).join(", ") + ".",
    ];
    if (result.blockers.length) lines.push("Blockers: " + result.blockers.map((b) => b.message).join("; ") + ".");
    if (result.accommodations_needed.length) lines.push("Accommodations: " + result.accommodations_needed.map((a) => a.label).join("; ") + ".");
    lines.push("Next: " + result.next_steps[0]);
    return { content: [{ type: "text", text: lines.join("\n") }], structuredContent: result, isError: false };
  }

  function getAccommodationGuide(args) {
    const disability = args.disability_type;
    if (SPEC.manifest.disability_types.indexOf(disability) < 0) {
      return toolError("disability_type must be one of " + SPEC.manifest.disability_types.join(", "));
    }
    let role = args.job_role || null;
    let sourceJob = null;
    if (args.job_id) {
      sourceJob = findJob(args.job_id);
      if (!sourceJob) return toolError("Unknown job_id '" + args.job_id + "'.");
      role = role || sourceJob.role_family;
    }
    if (role && SPEC.manifest.role_families.indexOf(role) < 0) {
      return toolError("job_role must be one of " + SPEC.manifest.role_families.join(", "));
    }
    const entry = SPEC.accommodations.disabilities[disability];
    const roleNote = role ? SPEC.accommodations.role_notes[role] : null;
    const structured = {
      disability_type: disability,
      label: entry.label_en,
      label_ko: entry.label_ko,
      job_role: role,
      role_note: roleNote || null,
      source_job: sourceJob ? { job_id: sourceJob.id, title: sourceJob.title, employer: sourceJob.employer } : null,
      assistive_technology: entry.assistive_technology,
      workplace_practices: entry.workplace_practices,
      onboarding_checklist: entry.onboarding_checklist,
      funding: SPEC.accommodations.funding,
      model: SPEC.manifest.model,
      sources: entry.sources,
    };
    const lines = [entry.label_en + " (" + entry.label_ko + ") — workplace accommodation guide."];
    if (roleNote) lines.push("Role note (" + role + "): " + roleNote);
    lines.push("Assistive technology:");
    for (const item of entry.assistive_technology) lines.push("- " + item.name_en + " (" + item.name_ko + "): " + item.why);
    lines.push("Workplace practices:");
    for (const item of entry.workplace_practices) lines.push("- " + item);
    lines.push("Funding: " + SPEC.accommodations.funding.map((f) => f.name_en + " (" + f.name_ko + ")").join("; "));
    return { content: [{ type: "text", text: lines.join("\n") }], structuredContent: structured, isError: false };
  }

  function pad2(value) {
    return value < 10 ? "0" + value : String(value);
  }

  function formatVoiceBriefing(args, today) {
    const language = args.language || "ko";
    if (["ko", "en"].indexOf(language) < 0) return toolError("language must be 'ko' or 'en'");
    const maxSeconds = args.max_seconds === undefined ? 60 : parseInt(args.max_seconds, 10);
    const profile = args.user_profile && typeof args.user_profile === "object" ? args.user_profile : null;
    const fitResult = args.fit_result && typeof args.fit_result === "object" ? args.fit_result : null;
    let cards = [];

    if (fitResult) {
      const job = findJob(fitResult.job && fitResult.job.job_id);
      if (!job) return toolError("fit_result.job.job_id is unknown");
      cards = [jobCard(SPEC, job, today, profile ? profile.disability_type : null)];
      cards[0].fit_score = fitResult.score;
      cards[0].fit_band = fitResult.band_label;
    } else {
      let ids = args.job_ids;
      if ((!ids || !ids.length) && Array.isArray(args.job_list)) ids = args.job_list.map((c) => c.job_id).filter(Boolean);
      if (ids && ids.length) {
        for (const id of ids) {
          const job = findJob(id);
          if (!job) return toolError("Unknown job_id '" + id + "' in job_ids.");
          cards.push(jobCard(SPEC, job, today, profile ? profile.disability_type : null));
        }
      } else {
        const result = searchJobs(SPEC, {
          disability_type: profile ? profile.disability_type : undefined,
          work_mode: "any",
          limit: 3,
        }, today);
        cards = result.jobs.map((job) => jobCard(SPEC, job, today, profile ? profile.disability_type : null));
      }
    }

    if (profile) {
      for (const card of cards) {
        const result = evaluateJob(SPEC, findJob(card.job_id), profile, today);
        card.fit_score = result.score;
        card.fit_band = result.band_label;
      }
      cards.sort((a, b) => (b.fit_score - a.fit_score) || (a.days_left - b.days_left));
    }

    const segments = [];
    if (language === "ko") {
      let intro = "일나루 음성 브리핑입니다. 조건에 맞는 공고 " + cards.length + "건을 골랐습니다.";
      if (profile) intro += " 잡핏 점수가 높은 순서입니다.";
      segments.push({ label: "intro", text: intro });
      cards.forEach((card, index) => {
        const when = card.days_left === 0 ? "오늘 마감" : card.days_left + "일 남았습니다";
        const score = card.fit_score !== undefined ? " 잡핏 " + card.fit_score + "점." : "";
        const mode = card.work_mode === "remote" ? "재택근무" : card.work_mode === "hybrid" ? "혼합근무" : "출근근무";
        const [year, month, day] = card.deadline.split("-");
        const deadline = year + "년 " + parseInt(month, 10) + "월 " + parseInt(day, 10) + "일 마감";
        segments.push({
          label: "job_" + (index + 1),
          text: index + 1 + "번. " + card.employer + ", " + card.role_label + ". " + mode + "이고, " + deadline + ", " + when + "." + score,
        });
      });
      let action = "지원하려면 일나루에서 공고를 열고 원문 안내를 확인하세요.";
      if (cards.length && cards[0].days_left <= 7) {
        action = "가장 가까운 마감은 " + cards[0].days_left + "일 뒤입니다. 원문을 열어 서류를 확인하세요.";
      }
      segments.push({ label: "action", text: action });
      segments.push({ label: "closing", text: "브리핑을 마칩니다. 더 자세한 평가가 필요하면 말씀해 주세요." });
    } else {
      segments.push({
        label: "intro",
        text: "Ilnaru voice briefing. I found " + cards.length + " posting(s) that match." + (profile ? " Highest JobFit first." : ""),
      });
      cards.forEach((card, index) => {
        const when = card.days_left === 0 ? "closes today" : card.days_left + " day(s) left";
        const mode = { remote: "fully remote", hybrid: "hybrid", onsite: "on site" }[card.work_mode];
        const score = card.fit_score !== undefined ? " JobFit " + card.fit_score + " out of 100." : "";
        segments.push({
          label: "job_" + (index + 1),
          text: "Number " + (index + 1) + ". " + card.employer + ", " + card.role_label + ", " + mode + ". Deadline " + card.deadline + ", " + when + "." + score,
        });
      });
      const action = !cards.length || cards[0].days_left > 7
        ? "Open the posting on Ilnaru and follow the original instructions."
        : "The closest deadline is in " + cards[0].days_left + " day(s); open the original posting and prepare the documents.";
      segments.push({ label: "action", text: action });
      segments.push({ label: "closing", text: "End of briefing. Ask for a detailed JobFit evaluation whenever you want." });
    }

    const estimate = (items, lang) => {
      let chars = 0;
      for (const item of items) chars += item.text.length;
      const rate = lang === "ko" ? 4.6 : 13.0;
      return Math.max(1, Math.round(chars / rate));
    };

    while (segments.length > 3 && estimate(segments, language) > maxSeconds) {
      for (let i = segments.length - 2; i > 0; i -= 1) {
        if (segments[i].label.indexOf("job_") === 0) {
          segments.splice(i, 1);
          break;
        }
      }
    }

    const kept = segments.filter((item) => item.label.indexOf("job_") === 0).length;
    let intro;
    if (language === "ko") {
      intro = "일나루 음성 브리핑입니다. 조건에 맞는 공고 " + kept + "건을 골랐습니다.";
      if (profile) intro += " 잡핏 점수가 높은 순서입니다.";
    } else {
      intro = "Ilnaru voice briefing. I found " + kept + " posting(s) that match.";
      if (profile) intro += " Highest JobFit first.";
    }
    segments[0].text = intro;
    cards = cards.slice(0, kept);

    const text = segments.map((item) => item.text).join("\n");
    const structured = {
      language,
      text,
      plain_text: segments.map((item) => item.text).join(" "),
      segments,
      est_speech_seconds: estimate(segments, language),
      speech: {
        lang: language === "ko" ? "ko-KR" : "en-US",
        rate: 0.95,
        pitch: 1.0,
        volume: 1.0,
      },
      jobs: cards.map((c) => {
        const job = {
          job_id: c.job_id,
          title: c.title,
          employer: c.employer,
          deadline: c.deadline,
          days_left: c.days_left,
          listing_url: c.listing_url,
        };
        if (c.fit_score !== undefined) job.fit_score = c.fit_score;
        return job;
      }),
      a11y_notes: [
        "Sentences are short and end with a full stop so screen readers pause naturally.",
        "No abbreviations such as D-3 are spoken; deadlines are read as the number of days left.",
        "Each segment carries a label so a client can replay one part.",
      ],
      model: SPEC.manifest.model,
    };
    return { content: [{ type: "text", text }], structuredContent: structured, isError: false };
  }

  function getJobDetail(args, today) {
    const job = findJob(args.job_id);
    if (!job) return toolError("Unknown job_id '" + args.job_id + "'. Use search_accessible_jobs first.");
    const detail = Object.assign({}, job);
    detail.days_left = daysLeft(job, today);
    detail.dataset_version = SPEC.jobs_doc.dataset.version;
    const lines = [
      job.title + " — " + job.employer + " (" + job.employer_type + ")",
      "Region: " + job.region + " | Work mode: " + job.work_mode + " | Employment: " + job.employment_type + " | Wage: " + job.wage,
      "Deadline: " + job.deadline + " (" + detail.days_left + " day(s) left) | Branch: " + job.branch,
      "Tasks: " + job.tasks.join("; "),
      "Demand profile: " + SPEC.accommodations.axes.map((axis) => axis + " " + job.demands[axis] + "/5").join(", "),
      "Supports: " + job.supports.join(", ") + " | Accommodation readiness " + job.accommodation_readiness + "/5",
      "Listing: " + job.listing_url + (job.original_url ? " | Original: " + job.original_url : " | No original URL; apply through the branch"),
    ];
    return { content: [{ type: "text", text: lines.join("\n") }], structuredContent: detail, isError: false };
  }

  function findJob(jobId) {
    const jobs = SPEC.jobs_doc.jobs;
    for (const job of jobs) if (job.id === jobId) return job;
    return null;
  }

  const DISPATCH = {
    search_accessible_jobs: searchAccessibleJobs,
    evaluate_job_fit: evaluateJobFit,
    get_accommodation_guide: getAccommodationGuide,
    format_voice_briefing: formatVoiceBriefing,
    get_job_detail: getJobDetail,
  };

  /* ------------------------------------------------------------------ protocol */

  function errorResponse(id, code, message) {
    return { jsonrpc: "2.0", id: id === undefined ? null : id, error: { code, message } };
  }

  function createRuntime(spec, options) {
    SPEC = spec;
    const opts = options || {};
    const state = { initialized: false, clientInfo: null };

    function dispatch(method, params) {
      params = params || {};
      if (method === "initialize") {
        state.clientInfo = params.clientInfo || {};
        state.initialized = true;
        return {
          protocolVersion: "2025-06-18",
          capabilities: { tools: { listChanged: false }, resources: { subscribe: false, listChanged: false } },
          serverInfo: { name: "ilnaru-jobfit-mcp", title: "Ilnaru Voice & JobFit MCP Agent", version: "1.0.0" },
          instructions: INSTRUCTIONS,
        };
      }
      if (method === "notifications/initialized" || method === "initialized") {
        state.initialized = true;
        return {};
      }
      if (method === "ping") return {};
      if (method === "logging/setLevel") return {};
      if (method === "tools/list") return { tools: spec.manifest.tools };
      if (method === "tools/call") {
        const name = params.name;
        if (typeof name !== "string") throw { code: INVALID_PARAMS, message: "tools/call requires a string 'name'" };
        if (!Object.prototype.hasOwnProperty.call(DISPATCH, name)) throw { code: METHOD_NOT_FOUND, message: "Method not found: " + name };
        return DISPATCH[name](params.arguments || {}, opts.today || null);
      }
      if (method === "resources/list") {
        const items = [
          {
            uri: "ilnaru://catalog",
            name: "ilnaru catalog summary",
            description: "Dataset metadata, filters and the list of available postings.",
            mimeType: "application/json",
          },
        ];
        for (const job of spec.jobs_doc.jobs) {
          items.push({
            uri: "ilnaru://jobs/" + job.id,
            name: job.title,
            description: job.employer + " · " + job.region + " · " + job.work_mode + " · closes " + job.deadline,
            mimeType: "application/json",
          });
        }
        return { resources: items };
      }
      if (method === "resources/read") {
        const uri = params.uri;
        if (typeof uri !== "string") throw { code: INVALID_PARAMS, message: "resources/read requires a string 'uri'" };
        if (uri === "ilnaru://catalog") {
          const payload = {
            dataset: spec.jobs_doc.dataset,
            count: spec.jobs_doc.jobs.length,
            disability_types: spec.manifest.disability_types,
            role_families: spec.manifest.role_families,
            job_ids: spec.jobs_doc.jobs.map((job) => job.id),
          };
          return { contents: [{ uri, mimeType: "application/json", text: JSON.stringify(payload, null, 2) }] };
        }
        if (uri.indexOf("ilnaru://jobs/") === 0) {
          const job = findJob(uri.slice("ilnaru://jobs/".length));
          if (job) return { contents: [{ uri, mimeType: "application/json", text: JSON.stringify(job, null, 2) }] };
        }
        throw { code: INVALID_PARAMS, message: "Unknown resource: " + uri };
      }
      if (method === "prompts/list") return { prompts: [] };
      throw { code: METHOD_NOT_FOUND, message: "Method not found: " + method };
    }

    /** Handle one raw JSON-RPC message (string or object). Returns a response object or null. */
    function handle(message) {
      let msg = message;
      if (typeof msg === "string") {
        try {
          msg = JSON.parse(msg);
        } catch (err) {
          return errorResponse(null, PARSE_ERROR, "Parse error: " + err.message);
        }
      }
      if (!msg || typeof msg !== "object" || Array.isArray(msg)) {
        return errorResponse(null, INVALID_REQUEST, "Request must be a JSON object");
      }
      const isNotification = !Object.prototype.hasOwnProperty.call(msg, "id");
      if (msg.jsonrpc !== "2.0" || typeof msg.method !== "string") {
        return isNotification ? null : errorResponse(msg.id, INVALID_REQUEST, "Expected a JSON-RPC 2.0 request with a method");
      }
      let result;
      try {
        result = dispatch(msg.method, msg.params);
      } catch (err) {
        if (isNotification) return null;
        if (err && typeof err.code === "number") return errorResponse(msg.id, err.code, err.message);
        return errorResponse(msg.id, INTERNAL_ERROR, "Internal error while handling the request: " + (err && err.message ? err.message : err));
      }
      if (isNotification) return null;
      return { jsonrpc: "2.0", id: msg.id, result };
    }

    return { handle, state, tools: Object.keys(DISPATCH) };
  }

  global.IlnaruMcp = { createRuntime, kstToday, clamp };
})(window);
