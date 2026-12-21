import { useCallback, useEffect, useState } from "react";
import {
  approveLeadDraft,
  downloadCsvExport,
  fetchFollowUpDigest,
  fetchHealth,
  fetchLead,
  fetchLeads,
  isDemoMode,
  submitIntake,
  updateLeadStage,
} from "./api.js";

const STAGES = [
  "new",
  "contacted",
  "replied",
  "interested",
  "prototype_sent",
  "won",
  "lost",
];

function labelize(value) {
  if (!value) return "—";
  return String(value).replaceAll("_", " ");
}

function formatUtc(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

export default function App() {
  const [tab, setTab] = useState("leads");
  const [health, setHealth] = useState(null);
  const [demoMode, setDemoMode] = useState(() => isDemoMode());
  const [leads, setLeads] = useState([]);
  const [stageFilter, setStageFilter] = useState("");
  const [search, setSearch] = useState("");
  const [lowInfoOnly, setLowInfoOnly] = useState(false);
  const [loadingLeads, setLoadingLeads] = useState(false);
  const [error, setError] = useState("");
  const [banner, setBanner] = useState("");

  const [selectedLead, setSelectedLead] = useState(null);
  const [draftText, setDraftText] = useState("");
  const [approvalResult, setApprovalResult] = useState(null);
  const [savingDrawer, setSavingDrawer] = useState(false);

  const [staleDays, setStaleDays] = useState(3);
  const [digest, setDigest] = useState({ total_stale: 0, grouped_by_stage: {} });

  const [intakeForm, setIntakeForm] = useState({
    name: "",
    business_name: "",
    phone: "9779800000099",
    raw_message: "",
  });
  const [submittingIntake, setSubmittingIntake] = useState(false);

  const loadLeads = useCallback(async () => {
    setLoadingLeads(true);
    setError("");
    try {
      const data = await fetchLeads({
        stage: stageFilter,
        search,
        lowInfo: lowInfoOnly,
      });
      setLeads(data.leads || []);
      setDemoMode(isDemoMode());
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingLeads(false);
    }
  }, [stageFilter, search, lowInfoOnly]);

  const loadDigest = useCallback(async (days = staleDays) => {
    try {
      const data = await fetchFollowUpDigest(days);
      setDigest(data);
    } catch (err) {
      setError(err.message);
    }
  }, [staleDays]);

  useEffect(() => {
    fetchHealth()
      .then((h) => {
        setHealth(h);
        setDemoMode(Boolean(h?.demo_mode) || isDemoMode());
      })
      .catch(() => setHealth(null));
  }, []);

  useEffect(() => {
    loadLeads();
  }, [loadLeads]);

  useEffect(() => {
    loadDigest(staleDays);
  }, [loadDigest, staleDays]);

  async function openLead(id) {
    setError("");
    setApprovalResult(null);
    try {
      const full = await fetchLead(id);
      setSelectedLead(full);
      setDraftText(full.approved_reply || full.draft_reply || "");
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleStageChange(newStage) {
    if (!selectedLead) return;
    setSavingDrawer(true);
    setError("");
    try {
      const updated = await updateLeadStage(selectedLead.id, newStage);
      setSelectedLead(updated);
      if (updated.approval_status === "pending") {
        setDraftText(updated.draft_reply || "");
      }
      await Promise.all([loadLeads(), loadDigest(staleDays)]);
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingDrawer(false);
    }
  }

  async function handleApprove(action) {
    if (!selectedLead) return;
    setSavingDrawer(true);
    setError("");
    try {
      const res = await approveLeadDraft(selectedLead.id, {
        action,
        replyText: draftText,
      });
      setSelectedLead(res.lead);
      setApprovalResult(res);
      await Promise.all([loadLeads(), loadDigest(staleDays)]);
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingDrawer(false);
    }
  }

  async function handleIntakeSubmit(event) {
    event.preventDefault();
    setSubmittingIntake(true);
    setError("");
    setBanner("");
    try {
      const res = await submitIntake(intakeForm);
      setBanner(
        res.is_duplicate
          ? `Repeat phone merged into existing lead #${res.lead.id} (duplicate_count=${res.lead.duplicate_count}).`
          : `Lead #${res.lead.id} saved raw first, qualified, and queued for human review.`
      );
      setIntakeForm({
        name: "",
        business_name: "",
        phone: "9779800000099",
        raw_message: "",
      });
      await Promise.all([loadLeads(), loadDigest(staleDays)]);
      setSelectedLead(res.lead);
      setDraftText(res.lead.draft_reply || "");
      setApprovalResult(null);
      setTab("leads");
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmittingIntake(false);
    }
  }

  const lowInfoCount = leads.filter((l) => l.low_info_flag).length;
  const pendingCount = leads.filter((l) => l.approval_status === "pending").length;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <h1>Lead Pipeline Approval Board</h1>
          <p>
            Save raw first · Deduplicate by phone · Human approves every WhatsApp reply
          </p>
        </div>
        <div className="topbar-actions">
          <span className={`guardrail-pill ${demoMode ? "demo-pill" : ""}`}>
            {demoMode
              ? "Demo Mode (Browser Storage) · Human-in-the-loop: AI drafts, human sends"
              : "AI drafts, human sends — never auto-sends"}
          </span>
          <button type="button" className="btn" onClick={downloadCsvExport}>
            Export CSV
          </button>
        </div>
      </header>

      <section className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-label">Visible Leads</div>
          <div className="kpi-value">{leads.length}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Pending Approval</div>
          <div className="kpi-value">{pendingCount}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Low-Info Flagged</div>
          <div className="kpi-value">{lowInfoCount}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Stale Follow-Ups ({staleDays}d+)</div>
          <div className="kpi-value">{digest.total_stale || 0}</div>
        </div>
      </section>

      {error && <div className="notice notice-error">{error}</div>}
      {banner && <div className="notice notice-ok">{banner}</div>}

      <nav className="tabs">
        <button
          type="button"
          className={`tab-btn ${tab === "leads" ? "active" : ""}`}
          onClick={() => setTab("leads")}
        >
          Leads Board
        </button>
        <button
          type="button"
          className={`tab-btn ${tab === "digest" ? "active" : ""}`}
          onClick={() => setTab("digest")}
        >
          Follow-up Digest ({digest.total_stale || 0})
        </button>
        <button
          type="button"
          className={`tab-btn ${tab === "intake" ? "active" : ""}`}
          onClick={() => setTab("intake")}
        >
          Submit Test Enquiry
        </button>
      </nav>

      {tab === "leads" && (
        <section className="panel">
          <div className="filters">
            <input
              type="text"
              className="search-input"
              placeholder="Search name, business, phone, message, or need…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <select value={stageFilter} onChange={(e) => setStageFilter(e.target.value)}>
              <option value="">All stages</option>
              {STAGES.map((stage) => (
                <option key={stage} value={stage}>
                  {labelize(stage)}
                </option>
              ))}
            </select>
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={lowInfoOnly}
                onChange={(e) => setLowInfoOnly(e.target.checked)}
              />
              Low-info only
            </label>
            <button type="button" className="btn" onClick={loadLeads}>
              Refresh
            </button>
          </div>

          {loadingLeads ? (
            <div className="empty-state">Loading leads…</div>
          ) : leads.length === 0 ? (
            <div className="empty-state">
              No leads match these filters. Use “Submit Test Enquiry” to add one.
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Lead</th>
                    <th>Qualification</th>
                    <th>Stage</th>
                    <th>Flags</th>
                    <th>Approval</th>
                    <th>Updated</th>
                  </tr>
                </thead>
                <tbody>
                  {leads.map((lead) => (
                    <tr key={lead.id} onClick={() => openLead(lead.id)}>
                      <td>
                        <strong>{lead.name}</strong>
                        {lead.business_name && <div className="muted">{lead.business_name}</div>}
                        <div className="muted">{lead.phone}</div>
                      </td>
                      <td>
                        <div>
                          {labelize(lead.business_type)} · {labelize(lead.need)}
                        </div>
                        <div className="muted">
                          budget: {labelize(lead.budget_signal)} · urgency: {labelize(lead.urgency)}
                        </div>
                      </td>
                      <td>
                        <span className="badge badge-stage">{labelize(lead.stage)}</span>
                      </td>
                      <td>
                        {lead.low_info_flag && (
                          <span className="badge badge-warn">low info</span>
                        )}{" "}
                        {lead.extraction_status === "failed_fallback" && (
                          <span className="badge badge-danger">fallback</span>
                        )}{" "}
                        {lead.duplicate_count > 0 && (
                          <span className="badge badge-muted">+{lead.duplicate_count} dup</span>
                        )}
                      </td>
                      <td>
                        <span
                          className={`badge ${
                            lead.approval_status === "approved" ||
                            lead.approval_status === "edited_approved"
                              ? "badge-ok"
                              : lead.approval_status === "skipped"
                              ? "badge-muted"
                              : "badge-warn"
                          }`}
                        >
                          {labelize(lead.approval_status)}
                        </span>
                      </td>
                      <td className="muted">{formatUtc(lead.updated_at_utc)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {tab === "digest" && (
        <section className="panel">
          <div className="filters">
            <label className="checkbox-label">
              Stale threshold (days):
              <input
                type="number"
                min={0}
                max={365}
                value={staleDays}
                style={{ width: 84 }}
                onChange={(e) => setStaleDays(Math.max(0, Number(e.target.value) || 0))}
              />
            </label>
            <button type="button" className="btn" onClick={() => loadDigest(staleDays)}>
              Refresh Digest
            </button>
          </div>

          {!digest.total_stale ? (
            <div className="empty-state">
              No active leads are older than {staleDays} day(s). You are caught up.
            </div>
          ) : (
            Object.entries(digest.grouped_by_stage || {}).map(([stageName, items]) => (
              <div className="digest-group" key={stageName}>
                <div className="digest-group-header">
                  <span>{labelize(stageName)}</span>
                  <span>{items.length} lead(s)</span>
                </div>
                {items.map((item) => (
                  <div
                    className="digest-item"
                    key={item.id}
                    onClick={() => openLead(item.id)}
                  >
                    <div>
                      <strong>
                        #{item.id} {item.name}
                      </strong>
                      {item.business_name && <span className="muted"> — {item.business_name}</span>}
                      <div className="muted">{item.suggested_next_step || item.summary}</div>
                    </div>
                    <div style={{ textAlign: "right" }}>
                      <span className="badge badge-warn">{item.days_stale}d stale</span>
                      <div className="muted">{item.phone}</div>
                    </div>
                  </div>
                ))}
              </div>
            ))
          )}
        </section>
      )}

      {tab === "intake" && (
        <section className="panel">
          <p className="muted" style={{ marginTop: 0 }}>
            Use invented demo businesses and placeholder phones (`977980000000X`). Submitting the
            same phone within {health?.dedup_window_hours || 24}h updates the existing lead instead
            of creating a duplicate.
          </p>
          <form className="form-grid" onSubmit={handleIntakeSubmit}>
            <div className="form-field">
              <label htmlFor="intake-name">Owner Name *</label>
              <input
                id="intake-name"
                type="text"
                required
                placeholder="e.g. Asha Gurung"
                value={intakeForm.name}
                onChange={(e) => setIntakeForm({ ...intakeForm, name: e.target.value })}
              />
            </div>
            <div className="form-field">
              <label htmlFor="intake-biz">Business Name</label>
              <input
                id="intake-biz"
                type="text"
                placeholder="e.g. Sunrise Dental Studio"
                value={intakeForm.business_name}
                onChange={(e) => setIntakeForm({ ...intakeForm, business_name: e.target.value })}
              />
            </div>
            <div className="form-field">
              <label htmlFor="intake-phone">Phone *</label>
              <input
                id="intake-phone"
                type="tel"
                required
                placeholder="9779800000099"
                value={intakeForm.phone}
                onChange={(e) => setIntakeForm({ ...intakeForm, phone: e.target.value })}
              />
            </div>
            <div className="form-field">
              <label htmlFor="intake-msg">Raw Message *</label>
              <textarea
                id="intake-msg"
                rows={4}
                required
                placeholder="e.g. We run a dental clinic and need online appointment booking ASAP. Budget around Rs 30,000."
                value={intakeForm.raw_message}
                onChange={(e) => setIntakeForm({ ...intakeForm, raw_message: e.target.value })}
              />
            </div>
            <div>
              <button type="submit" className="btn btn-primary" disabled={submittingIntake}>
                {submittingIntake ? "Saving & Qualifying…" : "Submit Enquiry"}
              </button>
            </div>
          </form>
        </section>
      )}

      {selectedLead && (
        <div
          className="drawer-backdrop"
          onClick={(e) => {
            if (e.target === e.currentTarget) setSelectedLead(null);
          }}
        >
          <aside className="drawer">
            <div className="drawer-header">
              <div>
                <h2 style={{ margin: 0, fontSize: "1.15rem" }}>
                  #{selectedLead.id} {selectedLead.name}
                </h2>
                <div className="muted">
                  {selectedLead.business_name || "(No business name)"} · {selectedLead.phone}
                </div>
              </div>
              <button type="button" className="btn" onClick={() => setSelectedLead(null)}>
                Close
              </button>
            </div>

            <div className="drawer-section">
              <h3>Pipeline Stage</h3>
              <select
                value={selectedLead.stage}
                disabled={savingDrawer}
                onChange={(e) => handleStageChange(e.target.value)}
              >
                {STAGES.map((stage) => (
                  <option key={stage} value={stage}>
                    {labelize(stage)}
                  </option>
                ))}
              </select>{" "}
              {selectedLead.low_info_flag && (
                <span className="badge badge-warn">low info — ask before quoting</span>
              )}{" "}
              {selectedLead.extraction_status === "failed_fallback" && (
                <span className="badge badge-danger">extraction fallback</span>
              )}
            </div>

            <div className="drawer-section">
              <h3>Raw Message (Saved First)</h3>
              <div className="raw-box">{selectedLead.raw_message}</div>
            </div>

            <div className="drawer-section">
              <h3>Extracted Qualification</h3>
              <div className="field-grid">
                <div className="field-cell">
                  <strong>Business Type</strong>
                  {labelize(selectedLead.business_type)}
                </div>
                <div className="field-cell">
                  <strong>Need</strong>
                  {labelize(selectedLead.need)}
                </div>
                <div className="field-cell">
                  <strong>Budget Signal</strong>
                  {labelize(selectedLead.budget_signal)}
                </div>
                <div className="field-cell">
                  <strong>Urgency</strong>
                  {labelize(selectedLead.urgency)}
                </div>
              </div>
              <p className="muted" style={{ marginBottom: 4 }}>
                <strong>Summary:</strong> {selectedLead.summary || "—"}
              </p>
              <p className="muted" style={{ marginTop: 0 }}>
                <strong>Next step:</strong> {selectedLead.suggested_next_step || "—"}
              </p>
            </div>

            <div className="drawer-section">
              <h3>Editable WhatsApp Draft (Human Sends Manually)</h3>
              <textarea
                className="draft-textarea"
                value={draftText}
                onChange={(e) => setDraftText(e.target.value)}
              />
              <div className="drawer-actions">
                <button
                  type="button"
                  className="btn btn-wa"
                  disabled={savingDrawer || !draftText.trim()}
                  onClick={() => handleApprove("approve")}
                >
                  Approve & Generate WhatsApp Link
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={savingDrawer}
                  onClick={() => handleApprove("skip")}
                >
                  Skip Draft
                </button>
              </div>
              <p className="muted" style={{ marginTop: 8 }}>
                Nothing is ever auto-sent. Approving generates a prefilled <code>wa.me</code> link
                so you review and press send yourself.
              </p>

              {approvalResult && approvalResult.safety_warnings?.length > 0 && (
                <div className="notice notice-warn">
                  Warning: your edited draft matched safety checks:{" "}
                  {approvalResult.safety_warnings.join(", ")}. Double-check before sending.
                </div>
              )}

              {approvalResult && (
                <div className="notice notice-ok">
                  <div>{approvalResult.manual_send_notice}</div>
                  {approvalResult.wa_link && (
                    <div style={{ marginTop: 8 }}>
                      <a
                        className="btn btn-wa"
                        href={approvalResult.wa_link}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Open WhatsApp (wa.me)
                      </a>
                    </div>
                  )}
                </div>
              )}
            </div>

            <div className="drawer-section">
              <h3>Audit Trail</h3>
              <ul className="audit-list">
                {(selectedLead.events || []).map((ev) => (
                  <li key={ev.id}>
                    <strong>{ev.event_type}</strong> — {ev.detail}
                    <div className="muted">{formatUtc(ev.created_at_utc)}</div>
                  </li>
                ))}
              </ul>
            </div>
          </aside>
        </div>
      )}

      <footer className="muted app-footer">
        Provider: <code>{health?.llm_provider || "deterministic"}</code> · Storage:{" "}
        {demoMode ? (
          <code>localStorage (browser demo)</code>
        ) : (
          <>
            SQLite default (Google Sheets:{" "}
            <code>{health?.google_sheets?.status || "disabled"}</code>)
          </>
        )}{" "}
        · Demo data is 100% invented.
      </footer>
    </div>
  );
}
