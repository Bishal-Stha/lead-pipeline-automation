const API_BASE = (
  import.meta.env.VITE_API_URL ||
  import.meta.env.VITE_API_BASE ||
  "http://127.0.0.1:8000"
).replace(/\/$/, "");

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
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
  return request("/health");
}

export function fetchLeads({ stage = "", search = "", lowInfo = false } = {}) {
  const params = new URLSearchParams();
  if (stage) params.set("stage", stage);
  if (search.trim()) params.set("search", search.trim());
  if (lowInfo) params.set("low_info", "true");
  const qs = params.toString();
  return request(`/leads${qs ? `?${qs}` : ""}`);
}

export function fetchLead(id) {
  return request(`/leads/${id}`);
}

export function submitIntake(payload) {
  return request("/intake", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateLeadStage(id, stage) {
  return request(`/leads/${id}/stage`, {
    method: "PATCH",
    body: JSON.stringify({ stage }),
  });
}

export function approveLeadDraft(id, { action = "approve", replyText = "" }) {
  return request(`/leads/${id}/approve-draft`, {
    method: "POST",
    body: JSON.stringify({ action, reply_text: action === "approve" ? replyText : null }),
  });
}

export function fetchFollowUpDigest(staleDays = 3) {
  return request(`/digest/follow-ups?stale_days=${encodeURIComponent(staleDays)}`);
}

export function getCsvExportUrl() {
  return `${API_BASE}/export/csv`;
}
