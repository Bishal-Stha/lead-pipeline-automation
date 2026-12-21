import {
  demoApproveLeadDraft,
  demoBuildCsv,
  demoFetchFollowUpDigest,
  demoFetchHealth,
  demoFetchLead,
  demoFetchLeads,
  demoSubmitIntake,
  demoUpdateLeadStage,
} from "./demoBackend.js";

const CONFIGURED_API = (
  import.meta.env.VITE_API_URL ||
  import.meta.env.VITE_API_BASE ||
  ""
)
  .trim()
  .replace(/\/$/, "");

const API_BASE = CONFIGURED_API || "http://127.0.0.1:8000";

function isLocalHostname() {
  if (typeof window === "undefined") return true;
  const host = window.location.hostname;
  return host === "localhost" || host === "127.0.0.1" || host === "::1";
}

let demoModeActive = !CONFIGURED_API && !isLocalHostname();

export function isDemoMode() {
  return demoModeActive;
}

async function request(path, options = {}, demoFallback = null) {
  if (demoModeActive && demoFallback) {
    return demoFallback();
  }

  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
  } catch (err) {
    if (!CONFIGURED_API && demoFallback) {
      demoModeActive = true;
      return demoFallback();
    }
    throw err;
  }

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail || body);
    } catch {
      // Keep fallback message.
    }
    throw new Error(detail);
  }
  return res.json();
}

export function fetchHealth() {
  return request("/health", {}, () => demoFetchHealth());
}

export function fetchLeads({ stage = "", search = "", lowInfo = false } = {}) {
  const params = new URLSearchParams();
  if (stage) params.set("stage", stage);
  if (search.trim()) params.set("search", search.trim());
  if (lowInfo) params.set("low_info", "true");
  const qs = params.toString();
  return request(`/leads${qs ? `?${qs}` : ""}`, {}, () =>
    demoFetchLeads({ stage, search, lowInfo })
  );
}

export function fetchLead(id) {
  return request(`/leads/${id}`, {}, () => demoFetchLead(id));
}

export function submitIntake(payload) {
  return request(
    "/intake",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    () => demoSubmitIntake(payload)
  );
}

export function updateLeadStage(id, stage) {
  return request(
    `/leads/${id}/stage`,
    {
      method: "PATCH",
      body: JSON.stringify({ stage }),
    },
    () => demoUpdateLeadStage(id, stage)
  );
}

export function approveLeadDraft(id, { action = "approve", replyText = "" }) {
  return request(
    `/leads/${id}/approve-draft`,
    {
      method: "POST",
      body: JSON.stringify({ action, reply_text: action === "approve" ? replyText : null }),
    },
    () => demoApproveLeadDraft(id, { action, replyText })
  );
}

export function fetchFollowUpDigest(staleDays = 3) {
  return request(
    `/digest/follow-ups?stale_days=${encodeURIComponent(staleDays)}`,
    {},
    () => demoFetchFollowUpDigest(staleDays)
  );
}

export function getCsvExportUrl() {
  return `${API_BASE}/export/csv`;
}

export function downloadCsvExport() {
  if (demoModeActive) {
    const csv = demoBuildCsv();
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "leads.csv";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
    return;
  }
  window.open(getCsvExportUrl(), "_blank", "noreferrer");
}
