const STORAGE_KEY = "lead_pipeline_demo_v1";
const DEDUP_WINDOW_HOURS = 24;
const ACTIVE_STAGES = new Set([
  "new",
  "contacted",
  "replied",
  "interested",
  "prototype_sent",
]);

const BANNED_CLAIM_PATTERNS = [
  ["invented_price_rs", /\b(?:rs\.?|npr|रु)\s*\d/i],
  ["invented_price_usd", /\$\s*\d/i],
  ["invented_price_k", /\b\d+\s*k\s*(?:only|flat|per|\/|\bpackage\b)/i],
  ["starting_at_price", /\bstarting\s+at\b|\bonly\s+\d+\b/i],
  [
    "guaranteed_outcome",
    /\b100%\s*guarantee\w*|\bguaranteed\s+(?:roi|sales|clients|leads|results|growth)\b/i,
  ],
  [
    "double_sales_claim",
    /\b(?:double|triple|10x)\s+your\s+(?:sales|revenue|leads|customers)\b/i,
  ],
  [
    "google_rank_promise",
    /(?<!\w)(?:#1|number\s*one|top\s*rank)\s+on\s+google\b/i,
  ],
  ["free_forever", /\bfree\s+forever\b|\bzero\s+cost\b/i],
  [
    "unrealistic_deadline",
    /\b(?:done|ready|live)\s+(?:in\s+(?:1|2|two)\s+hours?|tonight)\b/i,
  ],
];

const NEED_CONTEXT_LABELS = {
  website: "a website",
  booking_system: "an online booking setup",
  whatsapp_automation: "WhatsApp follow-up / reply automation",
  menu_qr_or_ordering: "a QR menu or online ordering setup",
  inventory_or_pos: "stock/billing workflow tools",
  lead_generation_ads: "local enquiry campaigns",
  google_maps_seo: "your Google Maps / Business profile",
};

const BUSINESS_PATTERNS = [
  ["clinic", [/\bclinic\b/i, /\bdental\b/i, /\bdentist\b/i, /\bdoctor\b/i, /\bphysio/i, /\bdiagnostic\b/i, /\bhospital\b/i, /क्लिनिक/]],
  ["salon", [/\bsalon\b/i, /\bparlo(?:u)?r\b/i, /\bbarber\b/i, /\bbeauty\b/i, /\bhair\s*studio\b/i, /\bspa\b/i, /\bnails?\b/i]],
  ["cafe", [/\bcaf[eé]\b/i, /\bcoffee\b/i, /\btea\s*house\b/i, /\bchiya\b/i, /\brestaurant\b/i, /\bbistro\b/i, /\bmomo\b/i]],
  ["hardware_store", [/\bhardware\b/i, /\bsanitary\b/i, /\bpaints?\b/i, /\bcement\b/i, /\bplumbing\b/i, /\btools?\s*shop\b/i]],
  ["tuition_center", [/\btuition\b/i, /\bcoaching\b/i, /\bacademy\b/i, /\binstitute\b/i, /\bclasses\b/i, /\bielts\b/i, /\bschool\b/i]],
  ["pharmacy", [/\bpharmacy\b/i, /\bmedical\s*(?:hall|store|shop)\b/i, /\bchemist\b/i]],
  ["gym", [/\bgym\b/i, /\bfitness\b/i, /\byoga\b/i]],
  ["bakery", [/\bbakery\b/i, /\bcake\b/i, /\bpastry\b/i]],
  ["retail_shop", [/\bshop\b/i, /\bstore\b/i, /\bboutique\b/i, /\bmart\b/i]],
];

const NEED_PATTERNS = [
  ["booking_system", [/\bbooking\b/i, /\bappointment/i, /\bslots?\b/i, /\breservation/i]],
  ["menu_qr_or_ordering", [/\bqr\s*menu\b/i, /\bmenu\b/i, /\border(?:ing)?\s*system\b/i, /\bonline\s*order/i]],
  ["whatsapp_automation", [/\bwhatsapp\b/i, /\bauto[\s-]*repl/i, /\bfollow[\s-]*up\b/i]],
  ["inventory_or_pos", [/\binventory\b/i, /\bbilling\b/i, /\bpos\b/i, /\bstock\b/i]],
  ["lead_generation_ads", [/\bfacebook\s*ads\b/i, /\bmeta\s*ads\b/i, /\binstagram\s*ads\b/i, /\bads\b/i, /\bcampaign/i]],
  ["google_maps_seo", [/\bgoogle\s*maps\b/i, /\bgbp\b/i, /\bseo\b/i, /\bmaps\b/i]],
  ["website", [/\bwebsite\b/i, /\blanding\s*page\b/i, /\bweb\s*site\b/i, /\bportfolio\b/i]],
];

const CSV_COLUMNS = [
  "id",
  "name",
  "business_name",
  "phone",
  "normalized_phone",
  "business_type",
  "need",
  "budget_signal",
  "urgency",
  "summary",
  "suggested_next_step",
  "low_info_flag",
  "extraction_status",
  "stage",
  "approval_status",
  "duplicate_count",
  "created_at_utc",
  "last_contact_utc",
  "updated_at_utc",
  "raw_message",
  "draft_reply",
  "approved_reply",
];

function normalizePhone(rawPhone) {
  let digits = String(rawPhone || "").replace(/\D+/g, "");
  if (digits.startsWith("00")) {
    digits = digits.slice(2);
  }
  if (digits.length === 10 && (digits.startsWith("97") || digits.startsWith("98"))) {
    return `977${digits}`;
  }
  return digits;
}

function validateDraftSafety(text) {
  const hits = [];
  for (const [name, pattern] of BANNED_CLAIM_PATTERNS) {
    if (pattern.test(text || "")) {
      hits.push(name);
    }
  }
  return hits;
}

function buildWhatsappLink(normalizedPhone, message) {
  const digits = String(normalizedPhone || "").replace(/\D+/g, "");
  const encoded = encodeURIComponent((message || "").trim());
  return `https://wa.me/${digits}?text=${encoded}`;
}

function draftWhatsappReply({
  name,
  business_name,
  stage,
  need,
  business_type,
  low_info_flag,
  urgency = "unknown",
}) {
  const firstName = (name || "").trim().split(/\s+/)[0] || "there";
  const bizRef =
    (business_name || "").trim() ||
    (business_type && business_type !== "unknown"
      ? `your ${business_type.replaceAll("_", " ")}`
      : "your business");
  const needPhrase = NEED_CONTEXT_LABELS[need] || "your online setup";

  if (stage === "won") {
    return (
      `Hi ${firstName}, thanks again for getting started with ${bizRef}. ` +
      "Whenever you're ready, reply here and I'll walk through the first kickoff step with you."
    );
  }
  if (stage === "lost") {
    return (
      `Hi ${firstName}, thanks for letting me know earlier about ${bizRef}. ` +
      "No pressure at all — if priorities change later, feel free to ping me here."
    );
  }
  if (stage === "prototype_sent") {
    return (
      `Hi ${firstName}, just checking in on the preview I shared for ${bizRef}. ` +
      "Did anything feel missing or worth tweaking before we plan next steps?"
    );
  }
  if (stage === "interested") {
    return (
      `Hi ${firstName}, glad the direction for ${bizRef} sounds useful. ` +
      "Would a quick 10-minute call work to confirm exact scope so I can share a clear, realistic quote?"
    );
  }
  if (stage === "replied") {
    return (
      `Hi ${firstName}, thanks for replying! ` +
      `To make sure I suggest the right setup for ${needPhrase} at ${bizRef}, ` +
      "what's the one thing you'd like handled first?"
    );
  }
  if (stage === "contacted") {
    return (
      `Hi ${firstName}, gentle follow-up on my earlier note about ${bizRef}. ` +
      "Still happy to share a simple overview whenever it's a good time — no rush."
    );
  }

  if (low_info_flag) {
    return (
      `Hi ${firstName}, thanks for reaching out! ` +
      "Happy to share details — could you tell me what kind of business this is and what you need help with first " +
      "(for example, bookings, a website, or WhatsApp replies)? " +
      "Once I know the scope, I can share a realistic estimate."
    );
  }

  const urgencyNote =
    urgency === "high"
      ? "Since you mentioned needing this soon, I can prioritize a quick scope check."
      : "If you'd like, we can start with a quick message or 10-minute call to map out scope.";

  return (
    `Hi ${firstName}, thanks for messaging about ${needPhrase} for ${bizRef}. ` +
    `Before giving a quote, could you share how you currently handle enquiries/bookings and what goal matters most right now? ${urgencyNote}`
  );
}

function extractLeadFields(rawMessage, businessName = "") {
  const combined = `${businessName || ""} ${rawMessage || ""}`.trim();
  const msg = (rawMessage || "").trim();

  let business_type = "unknown";
  for (const [label, patterns] of BUSINESS_PATTERNS) {
    if (patterns.some((p) => p.test(combined))) {
      business_type = label;
      break;
    }
  }

  let need = "unknown";
  for (const [label, patterns] of NEED_PATTERNS) {
    if (patterns.some((p) => p.test(msg))) {
      need = label;
      break;
    }
  }

  let budget_signal = "none_mentioned";
  const amountMatch = msg.match(/(?:rs\.?|npr|रु)\s*([\d,]+)\s*(k)?/i);
  if (amountMatch) {
    let val = Number(amountMatch[1].replace(/,/g, ""));
    if (amountMatch[2]) val *= 1000;
    if (val > 0 && val < 15000) budget_signal = "low";
    else if (val >= 15000 && val <= 60000) budget_signal = "medium";
    else if (val > 60000) budget_signal = "high";
  } else if (/\b(?:price|cost|rate|charge|fee|kati|how\s+much|quote|budget)\b/i.test(msg)) {
    budget_signal = "asking_price";
  }

  let urgency = "unknown";
  if (/\b(?:asap|urgent|today|tomorrow|immediately|this\s+week|next\s+week|chito)\b/i.test(msg)) {
    urgency = "high";
  } else if (/\b(?:this\s+month|next\s+month|soon|opening)\b/i.test(msg)) {
    urgency = "medium";
  } else if (/\b(?:no\s+rush|just\s+exploring|exploring|later)\b/i.test(msg)) {
    urgency = "low";
  }

  const wordCount = msg ? msg.split(/\s+/).length : 0;
  const low_info_flag =
    (wordCount <= 4 && (business_type === "unknown" || need === "unknown")) ||
    /^(?:price|details|info|hi|hello|kati|rate)\??!?$/i.test(msg);

  const summary = low_info_flag
    ? `Low-information enquiry ("${msg.slice(0, 60)}"); business type and scope need clarification.`
    : `${business_type.replaceAll("_", " ")} enquiry requesting ${need.replaceAll("_", " ")}.`;

  const suggested_next_step = low_info_flag
    ? "Ask 2 quick clarifying questions (business type + main goal) before quoting."
    : `Review and approve WhatsApp draft for ${need.replaceAll("_", " ")}.`;

  return {
    business_type,
    need,
    budget_signal,
    urgency,
    summary,
    suggested_next_step,
    low_info_flag,
    extraction_status: "extracted",
  };
}

function buildSeedLeads() {
  const now = Date.now();
  const daysAgoIso = (days) => new Date(now - days * 86400 * 1000).toISOString();

  const rawSeeds = [
    {
      id: 1,
      name: "Asha Gurung",
      business_name: "Sunrise Dental Studio",
      phone: "9779800000001",
      raw_message:
        "Hi, we run a dental clinic and need online appointment booking ASAP. Budget is around Rs 30,000.",
      stage: "new",
      approval_status: "pending",
      days_ago: 5,
    },
    {
      id: 2,
      name: "Bikram Thapa",
      business_name: "Corner Steam Cafe",
      phone: "9779800000002",
      raw_message:
        "Namaste, hamro cafe ko lagi QR menu ra WhatsApp order system chahiyo next week samma.",
      stage: "contacted",
      approval_status: "pending",
      days_ago: 4,
    },
    {
      id: 3,
      name: "Maya Shrestha",
      business_name: "",
      phone: "9779800000003",
      raw_message: "price?",
      stage: "new",
      approval_status: "pending",
      days_ago: 0,
    },
    {
      id: 4,
      name: "Rohan Karki",
      business_name: "Peak Tools Hardware",
      phone: "9779800000004",
      raw_message:
        "Need simple inventory and billing tracking for our hardware shop. No rush, just exploring options.",
      stage: "replied",
      approval_status: "pending",
      days_ago: 6,
    },
    {
      id: 5,
      name: "Sita Tamang",
      business_name: "BrightPath Tuition Center",
      phone: "9779800000005",
      raw_message:
        "We want Facebook ads plus WhatsApp auto reply for student admissions before next month.",
      stage: "interested",
      approval_status: "pending",
      days_ago: 1,
    },
    {
      id: 6,
      name: "Nabin Adhikari",
      business_name: "Himalayan Brew Bakery",
      phone: "9779800000006",
      raw_message:
        "Looking for a clean website with custom cake pre-order form for our bakery.",
      stage: "prototype_sent",
      approval_status: "approved",
      days_ago: 4,
    },
  ];

  const leads = rawSeeds.map((item) => {
    const created = daysAgoIso(item.days_ago);
    const ext = extractLeadFields(item.raw_message, item.business_name);
    const draft = draftWhatsappReply({
      name: item.name,
      business_name: item.business_name,
      stage: item.stage,
      need: ext.need,
      business_type: ext.business_type,
      low_info_flag: ext.low_info_flag,
      urgency: ext.urgency,
    });
    const approvedReply = item.approval_status === "approved" ? draft : null;
    const events = [
      {
        id: item.id * 10 + 1,
        event_type: "raw_saved",
        detail: "Raw enquiry saved durably prior to extraction.",
        created_at_utc: created,
      },
      {
        id: item.id * 10 + 2,
        event_type: "extraction_completed",
        detail: `provider=deterministic, status=extracted, low_info=${ext.low_info_flag}`,
        created_at_utc: created,
      },
    ];
    if (approvedReply) {
      events.push({
        id: item.id * 10 + 3,
        event_type: "draft_approved",
        detail: `Human approved reply (${approvedReply.length} chars). wa.me link generated; manual send required.`,
        created_at_utc: created,
      });
    }

    return {
      id: item.id,
      name: item.name,
      business_name: item.business_name,
      phone: item.phone,
      normalized_phone: normalizePhone(item.phone),
      raw_message: item.raw_message,
      ...ext,
      stage: item.stage,
      draft_reply: draft,
      approved_reply: approvedReply,
      approval_status: item.approval_status,
      duplicate_count: 0,
      created_at_utc: created,
      last_contact_utc: item.stage !== "new" ? created : null,
      updated_at_utc: created,
      events,
    };
  });

  return {
    nextId: 7,
    nextEventId: 100,
    leads,
  };
}

function loadStore() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && Array.isArray(parsed.leads) && parsed.leads.length > 0) {
        return parsed;
      }
    }
  } catch {
    // Fall back to fresh seed.
  }
  const seeded = buildSeedLeads();
  saveStore(seeded);
  return seeded;
}

function saveStore(store) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
  } catch {
    // Ignore storage quota errors in restricted browsing modes.
  }
}

function stripEvents(lead) {
  const { events, ...rest } = lead;
  return rest;
}

export function demoFetchHealth() {
  return {
    status: "ok",
    auto_send: false,
    llm_provider: "deterministic (browser demo)",
    dedup_window_hours: DEDUP_WINDOW_HOURS,
    google_sheets: {
      status: "disabled",
      detail: "Browser Demo Mode uses localStorage.",
    },
    demo_mode: true,
  };
}

export function demoFetchLeads({ stage = "", search = "", lowInfo = false } = {}) {
  const store = loadStore();
  let rows = [...store.leads].sort((a, b) => {
    const tDiff = new Date(b.updated_at_utc).getTime() - new Date(a.updated_at_utc).getTime();
    return tDiff !== 0 ? tDiff : b.id - a.id;
  });

  if (stage) {
    rows = rows.filter((r) => r.stage === stage);
  }
  if (lowInfo) {
    rows = rows.filter((r) => Boolean(r.low_info_flag));
  }
  if (search && search.trim()) {
    const needle = search.trim().toLowerCase();
    rows = rows.filter(
      (r) =>
        (r.name || "").toLowerCase().includes(needle) ||
        (r.business_name || "").toLowerCase().includes(needle) ||
        (r.phone || "").toLowerCase().includes(needle) ||
        (r.normalized_phone || "").toLowerCase().includes(needle) ||
        (r.raw_message || "").toLowerCase().includes(needle) ||
        (r.business_type || "").toLowerCase().includes(needle) ||
        (r.need || "").toLowerCase().includes(needle)
    );
  }

  return {
    count: rows.length,
    leads: rows.map(stripEvents),
  };
}

export function demoFetchLead(id) {
  const store = loadStore();
  const lead = store.leads.find((l) => l.id === Number(id));
  if (!lead) {
    throw new Error(`Lead ${id} not found.`);
  }
  return structuredClone(lead);
}

export function demoSubmitIntake(payload) {
  const name = String(payload?.name || "").trim();
  const business_name = String(payload?.business_name || "").trim();
  const phone = String(payload?.phone || "").trim();
  const raw_message = String(payload?.raw_message || "").trim();

  if (!name) throw new Error("Owner name is required.");
  if (!raw_message) throw new Error("Raw message is required.");
  const normalized = normalizePhone(phone);
  if (normalized.length < 7 || normalized.length > 15) {
    throw new Error("Phone number must contain between 7 and 15 digits.");
  }

  const store = loadStore();
  const now = new Date();
  const nowIso = now.toISOString();
  const cutoffMs = now.getTime() - DEDUP_WINDOW_HOURS * 3600 * 1000;

  const existing = [...store.leads]
    .filter((l) => l.normalized_phone === normalized)
    .sort((a, b) => new Date(b.updated_at_utc).getTime() - new Date(a.updated_at_utc).getTime())[0];

  let lead;
  let is_duplicate = false;

  if (existing && new Date(existing.updated_at_utc || existing.created_at_utc).getTime() >= cutoffMs) {
    is_duplicate = true;
    existing.duplicate_count = (existing.duplicate_count || 0) + 1;
    if (name) existing.name = name;
    if (business_name) existing.business_name = business_name;
    if (raw_message && raw_message !== existing.raw_message.trim()) {
      existing.raw_message = `${existing.raw_message}\n---\n${raw_message}`;
    }
    existing.updated_at_utc = nowIso;
    existing.events = existing.events || [];
    existing.events.push({
      id: store.nextEventId++,
      event_type: "duplicate_merged",
      detail: `Merged repeat enquiry (#${existing.duplicate_count}) within ${DEDUP_WINDOW_HOURS}h window. Message: ${raw_message}`,
      created_at_utc: nowIso,
    });
    lead = existing;
  } else {
    lead = {
      id: store.nextId++,
      name,
      business_name,
      phone,
      normalized_phone: normalized,
      raw_message,
      business_type: "unknown",
      need: "unknown",
      budget_signal: "none_mentioned",
      urgency: "unknown",
      summary: "",
      suggested_next_step: "",
      low_info_flag: false,
      extraction_status: "needs_review",
      stage: "new",
      draft_reply: "",
      approved_reply: null,
      approval_status: "pending",
      duplicate_count: 0,
      created_at_utc: nowIso,
      last_contact_utc: null,
      updated_at_utc: nowIso,
      events: [
        {
          id: store.nextEventId++,
          event_type: "raw_saved",
          detail: "Raw enquiry saved durably prior to extraction.",
          created_at_utc: nowIso,
        },
      ],
    };
    store.leads.push(lead);
  }

  const ext = extractLeadFields(lead.raw_message, lead.business_name);
  Object.assign(lead, ext);

  const draft = draftWhatsappReply({
    name: lead.name,
    business_name: lead.business_name,
    stage: lead.stage,
    need: lead.need,
    business_type: lead.business_type,
    low_info_flag: lead.low_info_flag,
    urgency: lead.urgency,
  });
  lead.draft_reply = draft;
  lead.approval_status = "pending";
  lead.updated_at_utc = nowIso;
  lead.events.push({
    id: store.nextEventId++,
    event_type: "extraction_completed",
    detail: `provider=deterministic, status=extracted, low_info=${ext.low_info_flag}`,
    created_at_utc: nowIso,
  });

  const safety_hits = validateDraftSafety(draft);
  if (safety_hits.length > 0) {
    lead.events.push({
      id: store.nextEventId++,
      event_type: "draft_safety_warning",
      detail: `Flagged patterns: ${safety_hits.join(", ")}`,
      created_at_utc: nowIso,
    });
  }

  saveStore(store);

  return {
    is_duplicate,
    lead: structuredClone(lead),
    sheets_sync: { status: "disabled", detail: "Browser Demo Mode" },
    draft_safety_warnings: safety_hits,
    auto_send: false,
  };
}

export function demoUpdateLeadStage(id, stage) {
  const store = loadStore();
  const lead = store.leads.find((l) => l.id === Number(id));
  if (!lead) {
    throw new Error(`Lead ${id} not found.`);
  }
  const oldStage = lead.stage;
  const nowIso = new Date().toISOString();
  lead.stage = stage;
  lead.updated_at_utc = nowIso;

  if (lead.approval_status === "pending") {
    lead.draft_reply = draftWhatsappReply({
      name: lead.name,
      business_name: lead.business_name,
      stage: lead.stage,
      need: lead.need,
      business_type: lead.business_type,
      low_info_flag: lead.low_info_flag,
      urgency: lead.urgency,
    });
  }

  lead.events = lead.events || [];
  lead.events.push({
    id: store.nextEventId++,
    event_type: "stage_changed",
    detail: `Stage changed from ${oldStage} to ${stage}.`,
    created_at_utc: nowIso,
  });

  saveStore(store);
  return structuredClone(lead);
}

export function demoApproveLeadDraft(id, { action = "approve", replyText = "" } = {}) {
  const store = loadStore();
  const lead = store.leads.find((l) => l.id === Number(id));
  if (!lead) {
    throw new Error(`Lead ${id} not found.`);
  }
  const nowIso = new Date().toISOString();
  lead.events = lead.events || [];

  if (action === "skip") {
    lead.approval_status = "skipped";
    lead.approved_reply = null;
    lead.updated_at_utc = nowIso;
    lead.events.push({
      id: store.nextEventId++,
      event_type: "draft_skipped",
      detail: "Human skipped sending a reply.",
      created_at_utc: nowIso,
    });
    saveStore(store);
    return {
      lead: structuredClone(lead),
      wa_link: null,
      safety_warnings: [],
      auto_send: false,
      manual_send_notice: "Draft skipped. No WhatsApp message opened or sent.",
    };
  }

  const chosenText = (replyText != null ? String(replyText) : lead.draft_reply || "").trim();
  if (!chosenText) {
    throw new Error("Reply text cannot be empty when approving.");
  }

  const originalDraft = (lead.draft_reply || "").trim();
  let eventType = "draft_approved";
  if (chosenText === originalDraft) {
    lead.approval_status = "approved";
  } else {
    lead.approval_status = "edited_approved";
    eventType = "draft_edited_approved";
  }

  lead.approved_reply = chosenText;
  lead.last_contact_utc = nowIso;
  lead.updated_at_utc = nowIso;

  const wa_link = buildWhatsappLink(lead.normalized_phone, chosenText);
  const safety_warnings = validateDraftSafety(chosenText);

  lead.events.push({
    id: store.nextEventId++,
    event_type: eventType,
    detail: `Human approved reply (${chosenText.length} chars). wa.me link generated; manual send required.`,
    created_at_utc: nowIso,
  });

  saveStore(store);
  return {
    lead: structuredClone(lead),
    wa_link,
    safety_warnings,
    auto_send: false,
    manual_send_notice:
      "Draft approved. Open the wa.me link and send manually — this system never auto-sends.",
  };
}

export function demoFetchFollowUpDigest(staleDays = 3) {
  const store = loadStore();
  const nowMs = Date.now();
  const cutoffMs = nowMs - Math.max(0, Number(staleDays) || 0) * 86400 * 1000;

  const activeLeads = store.leads
    .filter((l) => ACTIVE_STAGES.has(l.stage))
    .sort((a, b) => new Date(a.updated_at_utc).getTime() - new Date(b.updated_at_utc).getTime());

  const grouped_by_stage = {};
  let total_stale = 0;

  for (const lead of activeLeads) {
    const anchorIso = lead.last_contact_utc || lead.updated_at_utc || lead.created_at_utc;
    const anchorMs = anchorIso ? new Date(anchorIso).getTime() : 0;
    if (anchorMs && anchorMs <= cutoffMs) {
      const days_stale = Math.max(0, Math.floor((nowMs - anchorMs) / 86400000));
      if (!grouped_by_stage[lead.stage]) grouped_by_stage[lead.stage] = [];
      grouped_by_stage[lead.stage].push({
        id: lead.id,
        name: lead.name,
        business_name: lead.business_name,
        phone: lead.phone,
        normalized_phone: lead.normalized_phone,
        stage: lead.stage,
        days_stale,
        low_info_flag: lead.low_info_flag,
        approval_status: lead.approval_status,
        suggested_next_step: lead.suggested_next_step,
        summary: lead.summary,
      });
      total_stale += 1;
    }
  }

  return {
    generated_at_utc: new Date(nowMs).toISOString(),
    stale_days: staleDays,
    total_stale,
    grouped_by_stage,
  };
}

function sanitizeCsvCell(value, isPhone = false) {
  if (value === null || value === undefined) return "";
  let text = String(value);
  if (!isPhone && /^[=+\-@\t\r]/.test(text)) {
    text = `'${text}`;
  }
  if (/[",\n\r]/.test(text)) {
    return `"${text.replace(/"/g, '""')}"`;
  }
  return text;
}

export function demoBuildCsv() {
  const { leads } = demoFetchLeads();
  const header = CSV_COLUMNS.join(",");
  const lines = leads.map((lead) =>
    CSV_COLUMNS.map((col) =>
      sanitizeCsvCell(lead[col], col === "phone" || col === "normalized_phone")
    ).join(",")
  );
  return [header, ...lines].join("\r\n");
}

export function demoResetSeed() {
  const seeded = buildSeedLeads();
  saveStore(seeded);
  return seeded;
}
