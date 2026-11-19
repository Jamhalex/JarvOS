const qs = (sel) => document.querySelector(sel);
const qsAll = (sel) => Array.from(document.querySelectorAll(sel));

const tabs = qsAll(".nav button");
tabs.forEach((btn) => {
  btn.addEventListener("click", () => {
    tabs.forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    const tab = btn.getAttribute("data-tab");
    qsAll(".panel").forEach((panel) => {
      panel.classList.toggle("active", panel.id === tab);
    });
  });
});
tabs[0].classList.add("active");

async function api(path, options = {}) {
  const res = await fetch(path, options);
  return res.json();
}

function renderStatus(status) {
  qs("#status-bar").innerHTML = `
    <span>Runtime: ${status.runtime || "unknown"}</span>
    <span>Items: ${status.item_count}</span>
    <span>Audit: ${status.audit_count}</span>
    <span>JarvOS: ${status.jarvos_mode}</span>
  `;
  qs("#jarvos-mode").textContent = status.jarvos_mode;
  qs("#jarvos-internal-mode").textContent = status.jarvos_mode;
}

async function refreshStatus() {
  const [items, audit, jarvos, mode] = await Promise.all([
    api("/data-core/items"),
    api("/audit"),
    api("/jarvos/status"),
    api("/mode"),
  ]);
  renderStatus({
    runtime: jarvos.runtime,
    item_count: (items.items || []).length,
    audit_count: (audit.entries || []).length,
    jarvos_mode: jarvos.mode || "READ_ONLY",
  });
  if (mode && mode.mode) {
    qs("#mode-select").value = mode.mode;
  }
}

async function refreshAudit() {
  const search = qs("#audit-search").value.toLowerCase();
  const data = await api("/audit");
  const list = data.entries || [];
  const filtered = search
    ? list.filter((entry) => JSON.stringify(entry).toLowerCase().includes(search))
    : list;
  qs("#audit-list").innerHTML = filtered
    .map((entry) => {
      const del = entry.deletable
        ? `<button data-del="${entry.entry_id}">Delete</button>`
        : "";
      return `<div class="card"><strong>${entry.what}</strong><pre>${JSON.stringify(
        entry,
        null,
        2
      )}</pre>${del}</div>`;
    })
    .join("");
  qsAll("#audit-list button[data-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Delete audit entry?")) return;
      await api(`/audit/${btn.dataset.del}`, { method: "DELETE" });
      refreshAudit();
      refreshStatus();
    });
  });
}

async function refreshConsents() {
  const data = await api("/consents");
  const list = data.consents || [];
  qs("#consent-list").innerHTML = list
    .map(
      (c) =>
        `<div class="card"><strong>${c.consent_id}</strong><pre>${JSON.stringify(
          c,
          null,
          2
        )}</pre><button data-revoke="${c.consent_id}">Revoke</button></div>`
    )
    .join("");
  qsAll("#consent-list button[data-revoke]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Revoke consent?")) return;
      await api(`/consents/${btn.dataset.revoke}/revoke`, { method: "POST" });
      refreshConsents();
    });
  });
}

async function refreshItems() {
  const type = qs("#filter-type").value;
  const source = qs("#filter-source").value;
  const q = qs("#search-q").value;
  let url = "/data-core/items";
  if (q) {
    const params = new URLSearchParams({ q });
    url = `/data-core/search?${params.toString()}`;
  } else {
    const params = new URLSearchParams();
    if (type) params.set("type", type);
    if (source) params.set("source", source);
    url = `/data-core/items?${params.toString()}`;
  }
  const data = await api(url);
  const items = data.items || [];
  qs("#items-list").innerHTML = items
    .map(
      (item) =>
        `<div class="card"><strong>${item.event_type}</strong><p>${item.record_id}</p><button data-item="${item.record_id}">View</button></div>`
    )
    .join("");
  qsAll("#items-list button[data-item]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const detail = await api(`/data-core/items/${btn.dataset.item}`);
      qs("#item-detail").textContent = JSON.stringify(detail.item, null, 2);
    });
  });
}

async function refreshDecisions() {
  const data = await api("/agent/decisions");
  const list = data.decisions || [];
  qs("#agent-decisions").innerHTML = list
    .map(
      (entry) =>
        `<div class="card"><strong>${entry.what}</strong><pre>${JSON.stringify(
          entry,
          null,
          2
        )}</pre></div>`
    )
    .join("");
}

async function refreshDsar() {
  const data = await api("/dsar/cases");
  const cases = data.cases || [];
  qs("#dsar-list").innerHTML = cases
    .map(
      (c) =>
        `<div class="card"><strong>${c.controller}</strong><p>${c.case_id}</p><button data-case="${c.case_id}">View</button></div>`
    )
    .join("");
  qsAll("#dsar-list button[data-case]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const detail = await api(`/dsar/cases/${btn.dataset.case}`);
      qs("#dsar-detail").textContent = JSON.stringify(detail.case, null, 2);
    });
  });
}

async function refreshSessions() {
  const data = await api("/sessions");
  const sessions = data.sessions || [];
  const prefs = data.preferences || {};
  qs("#session-prefs-detail").textContent = JSON.stringify(prefs, null, 2);
  qs("#session-reuse-minutes").value = prefs.allow_reuse_minutes || 0;
  qs("#session-list").innerHTML = sessions
    .map(
      (s) => `
        <div class="card">
          <strong>${s.domain}</strong>
          <p>TTL: ${s.ttl_minutes} min</p>
          <p>Expires: ${s.expires_at}</p>
          <p>Last used: ${s.last_used}</p>
          <button data-session-del="${s.domain}">Revoke</button>
          <pre>${JSON.stringify(s.summary || {}, null, 2)}</pre>
        </div>
      `
    )
    .join("");
  qsAll("[data-session-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Revoke session?")) return;
      await api(`/sessions/${btn.dataset.sessionDel}`, { method: "DELETE" });
      refreshSessions();
    });
  });
}

async function refreshPolicyPack() {
  const data = await api("/policy/active");
  qs("#policy-pack-detail").textContent = JSON.stringify(data, null, 2);
}

async function refreshReputation() {
  const data = await api("/reputation/sites");
  const sites = data.sites || [];
  qs("#reputation-list").innerHTML = sites
    .map(
      (site) => `
        <div class="card">
          <strong>${site.domain}</strong>
          <p>Trust: ${site.trust_tier}</p>
          <p>Trackers: ${(site.signals || {}).trackers_detected_count || 0}</p>
          <button data-reputation-view="${site.domain}">View</button>
        </div>
      `
    )
    .join("");
  qsAll("[data-reputation-view]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const detail = await api(`/reputation/sites/${btn.dataset.reputationView}`);
      qs("#reputation-detail").textContent = JSON.stringify(detail.site, null, 2);
      qs("#reputation-domain").value = detail.site.domain || "";
      qs("#reputation-tier").value = detail.site.trust_tier || "UNKNOWN";
      qs("#reputation-notes").value = detail.site.notes || "";
    });
  });
}

async function refreshTwin() {
  const subject = qs("#twin-subject").value.trim();
  const consentId = qs("#twin-consent-id").value.trim();
  const qsParams = new URLSearchParams();
  if (subject) qsParams.set("subject_id", subject);
  if (consentId) qsParams.set("consent_id", consentId);
  const features = await api(`/twin/features?${qsParams.toString()}`);
  const insights = await api(`/twin/insights?${qsParams.toString()}`);
  const recs = await api(`/twin/recommendations?${qsParams.toString()}`);
  qs("#twin-features").textContent = JSON.stringify(features.features || [], null, 2);
  qs("#twin-insights").innerHTML = (insights.insights || [])
    .map(
      (ins) =>
        `<div class="card"><strong>${ins.message}</strong><pre>${JSON.stringify(
          ins.sources,
          null,
          2
        )}</pre></div>`
    )
    .join("");
  qs("#twin-recommendations").innerHTML = (recs.recommendations || [])
    .map(
      (rec) =>
        `<div class="card"><strong>${rec.type}</strong><p>${rec.message}</p><button data-rec="${rec.id}">Apply</button><pre>${JSON.stringify(
          rec.changes,
          null,
          2
        )}</pre></div>`
    )
    .join("");
  qsAll("[data-rec]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const rec = (recs.recommendations || []).find((r) => r.id === btn.dataset.rec);
      if (!rec) return;
      const plan = await api("/airlock/plan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          created_by: "agent_smith",
          action_type: "APPLY_RECOMMENDATION",
          purpose: "apply twin recommendation",
          scopes: ["policy.apply"],
          retention: "1d",
          confidence: 0.9,
          target: { kind: "policy" },
          payload: { recommendation_id: rec.id, changes: rec.changes },
          capability_id: "policy.apply",
          consent_id: consentId,
        }),
      });
      qs("#twin-build-result").textContent = JSON.stringify(plan, null, 2);
    });
  });
}
async function refreshAirlock() {
  const data = await api("/airlock/plans");
  const plans = data.plans || [];
  qs("#airlock-list").innerHTML = plans
    .map(
      (plan) => `
        <div class="card">
          <strong>${plan.action_type}</strong>
          <p>${plan.plan_id}</p>
          <p>${plan.target && plan.target.kind === "http" ? `${plan.target.method || "POST"} ${plan.target.url || ""}` : ""}</p>
          <p>Status: ${plan.status}</p>
          <div class="actions">
            <button data-airlock-view="${plan.plan_id}">View</button>
            <button data-airlock-preview="${plan.plan_id}">Preview</button>
            <button data-airlock-approve="${plan.plan_id}">Approve</button>
            <button data-airlock-execute="${plan.plan_id}">Execute</button>
            <button data-airlock-cancel="${plan.plan_id}">Cancel</button>
          </div>
        </div>
      `
    )
    .join("");

  qsAll("[data-airlock-view]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const detail = await api(`/airlock/plan/${btn.dataset.airlockView}`);
      qs("#airlock-detail").textContent = JSON.stringify(detail, null, 2);
      qs("#airlock-preview").textContent = JSON.stringify(detail.preview || {}, null, 2);
    });
  });

  qsAll("[data-airlock-preview]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const result = await api(`/airlock/plan/${btn.dataset.airlockPreview}/preview`, {
        method: "POST",
      });
      qs("#airlock-detail").textContent = JSON.stringify(result, null, 2);
      const detail = await api(`/airlock/plan/${btn.dataset.airlockPreview}`);
      qs("#airlock-preview").textContent = JSON.stringify(detail.preview || {}, null, 2);
      refreshAirlock();
      refreshAudit();
    });
  });

  qsAll("[data-airlock-approve]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const token = qs("#airlock-approval-token").value.trim();
      const consentId = qs("#airlock-consent-id").value.trim();
      if (!token || token.toUpperCase() !== "APPROVE") {
        alert("Type APPROVE as the approval token.");
        return;
      }
      const result = await api(`/airlock/plan/${btn.dataset.airlockApprove}/approve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ approval_token: token, consent_id: consentId }),
      });
      qs("#airlock-detail").textContent = JSON.stringify(result, null, 2);
      refreshAirlock();
      refreshAudit();
    });
  });

  qsAll("[data-airlock-execute]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Execute this plan?")) return;
      const result = await api(`/airlock/plan/${btn.dataset.airlockExecute}/execute`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ actor_role: "user" }),
      });
      qs("#airlock-detail").textContent = JSON.stringify(result, null, 2);
      refreshAirlock();
      refreshAudit();
      refreshItems();
    });
  });

  qsAll("[data-airlock-cancel]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Cancel this plan?")) return;
      const result = await api(`/airlock/plan/${btn.dataset.airlockCancel}/cancel`, {
        method: "POST",
      });
      qs("#airlock-detail").textContent = JSON.stringify(result, null, 2);
      refreshAirlock();
      refreshAudit();
    });
  });
}

async function refreshImmune() {
  const subject = qs("#immune-subject").value.trim();
  const qsParams = new URLSearchParams();
  if (subject) qsParams.set("subject_id", subject);
  const data = await api(`/immune/interventions?${qsParams.toString()}`);
  const interventions = data.interventions || [];
  qs("#immune-list").innerHTML = interventions
    .map(
      (item) => `
        <div class="card">
          <strong>${item.trigger_type}</strong>
          <p>${item.intervention_id}</p>
          <p>Status: ${item.status}</p>
          <div class="actions">
            <button data-immune-view="${item.intervention_id}">View</button>
            <button data-immune-apply="${item.intervention_id}">Apply</button>
            <button data-immune-override="${item.intervention_id}">Override</button>
            <button data-immune-snooze="${item.intervention_id}">Snooze</button>
          </div>
        </div>
      `
    )
    .join("");
  qsAll("[data-immune-view]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const detail = interventions.find((i) => i.intervention_id === btn.dataset.immuneView);
      qs("#immune-detail").textContent = JSON.stringify(detail, null, 2);
    });
  });
  qsAll("[data-immune-apply]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const plan = await api(`/immune/interventions/${btn.dataset.immuneApply}/apply`, {
        method: "POST",
      });
      qs("#immune-detail").textContent = JSON.stringify(plan, null, 2);
      refreshAirlock();
    });
  });
  qsAll("[data-immune-override]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const acknowledgement = prompt("Type acknowledgement to override:");
      if (!acknowledgement) return;
      const result = await api(`/immune/interventions/${btn.dataset.immuneOverride}/override`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ acknowledgement }),
      });
      qs("#immune-detail").textContent = JSON.stringify(result, null, 2);
      refreshImmune();
    });
  });
  qsAll("[data-immune-snooze]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const expires_at = prompt("Snooze until (ISO8601):");
      if (!expires_at) return;
      const result = await api(`/immune/interventions/${btn.dataset.immuneSnooze}/snooze`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ expires_at }),
      });
      qs("#immune-detail").textContent = JSON.stringify(result, null, 2);
      refreshImmune();
    });
  });
  const state = await api("/immune/state");
  qs("#immune-state").textContent = JSON.stringify(state.state || {}, null, 2);
}

async function refreshMemory() {
  const consentId = qs("#memory-consent-id").value.trim();
  const limit = parseInt(qs("#memory-limit").value || "50", 10);
  const log = await api(`/memory/log?limit=${limit}&consent_id=${consentId}`);
  qs("#memory-log").textContent = JSON.stringify(log.entries || [], null, 2);
}
qs("#submit-event").addEventListener("click", async () => {
  const raw = qs("#event-json").value.trim();
  if (!raw) return;
  let payload;
  try {
    payload = JSON.parse(raw);
  } catch (err) {
    qs("#submit-result").textContent = "Invalid JSON";
    return;
  }
  const result = await api("/agent/submit-event", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  qs("#submit-result").textContent = JSON.stringify(result, null, 2);
  refreshAudit();
  refreshItems();
  refreshDecisions();
  refreshStatus();
});

qs("#jarvos-query-btn").addEventListener("click", async () => {
  const text = qs("#jarvos-query").value.trim();
  if (!text) return;
  const result = await api("/jarvos/query", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, source: "agent_smith" }),
  });
  qs("#jarvos-answer").textContent = result.answer || "";
  qs("#jarvos-audit-id").textContent = result.audit_id || "-";
  qs("#jarvos-sources").textContent = (result.used_item_ids || []).join(", ") || "-";
  qs("#jarvos-confidence").textContent =
    result.confidence === undefined ? "-" : String(result.confidence);
  qs("#jarvos-uncertainty").textContent = result.uncertainty || "-";
  refreshAudit();
  refreshStatus();
});

qs("#jarvos-export-audit").addEventListener("click", async () => {
  const consentId = qs("#jarvos-consent").value.trim();
  const out = qs("#jarvos-out").value.trim();
  if (!consentId || !out) return;
  const result = await api("/jarvos/action", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      action_type: "EXPORT_AUDIT_LOG",
      params: { out },
      purpose: "export audit log",
      scope: "audit_export",
      retention: "1d",
      confidence: 0.9,
      consent_id: consentId,
    }),
  });
  qs("#jarvos-action-result").textContent = JSON.stringify(result, null, 2);
  refreshAudit();
});

qs("#jarvos-export-manifest").addEventListener("click", async () => {
  const consentId = qs("#jarvos-consent").value.trim();
  const out = qs("#jarvos-out").value.trim();
  if (!consentId || !out) return;
  const result = await api("/jarvos/action", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      action_type: "EXPORT_DATA_CORE_MANIFEST",
      params: { out },
      purpose: "export manifest",
      scope: "manifest_export",
      retention: "1d",
      confidence: 0.9,
      consent_id: consentId,
    }),
  });
  qs("#jarvos-action-result").textContent = JSON.stringify(result, null, 2);
  refreshAudit();
});

qs("#refresh-items").addEventListener("click", refreshItems);
qs("#audit-search").addEventListener("input", refreshAudit);
qs("#airlock-refresh").addEventListener("click", refreshAirlock);
qs("#session-save-prefs").addEventListener("click", async () => {
  const minutes = parseInt(qs("#session-reuse-minutes").value || "0", 10);
  const result = await api("/sessions/preferences", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ allow_reuse_minutes: minutes }),
  });
  qs("#session-prefs-detail").textContent = JSON.stringify(result.preferences, null, 2);
});
qs("#policy-pack-set").addEventListener("click", async () => {
  const name = qs("#policy-pack-name").value.trim();
  if (!name) return;
  const result = await api("/policy/active", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
  qs("#policy-pack-detail").textContent = JSON.stringify(result, null, 2);
});
qs("#reputation-save").addEventListener("click", async () => {
  const domain = qs("#reputation-domain").value.trim();
  if (!domain) return;
  const trustTier = qs("#reputation-tier").value.trim();
  const notes = qs("#reputation-notes").value.trim();
  const result = await api(`/reputation/sites/${domain}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ trust_tier: trustTier, notes }),
  });
  qs("#reputation-detail").textContent = JSON.stringify(result.site, null, 2);
  refreshReputation();
});
qs("#reputation-reset").addEventListener("click", async () => {
  const domain = qs("#reputation-domain").value.trim();
  if (!domain) return;
  if (!confirm("Reset site profile?")) return;
  await api(`/reputation/sites/${domain}`, { method: "DELETE" });
  qs("#reputation-detail").textContent = "";
  refreshReputation();
});
qs("#twin-build").addEventListener("click", async () => {
  const consentId = qs("#twin-consent-id").value.trim();
  const subjectId = qs("#twin-subject").value.trim() || "miami";
  const windowDays = parseInt(qs("#twin-window").value || "30", 10);
  const exclusions = qs("#twin-exclusions")
    .value.split(",")
    .map((v) => v.trim())
    .filter(Boolean);
  const result = await api("/twin/build", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      consent_id: consentId,
      subject_id: subjectId,
      window_days: windowDays,
      exclusions,
    }),
  });
  qs("#twin-build-result").textContent = JSON.stringify(result, null, 2);
  refreshTwin();
});
qs("#immune-evaluate").addEventListener("click", async () => {
  const subject_id = qs("#immune-subject").value.trim() || "miami";
  const result = await api("/immune/evaluate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ subject_id }),
  });
  qs("#immune-eval-result").textContent = JSON.stringify(result, null, 2);
  refreshImmune();
});
qs("#memory-refresh").addEventListener("click", async () => {
  refreshMemory();
});
qs("#memory-analyze").addEventListener("click", async () => {
  const consentId = qs("#memory-consent-id").value.trim();
  const days = parseInt(qs("#memory-analyze-days").value || "30", 10);
  const result = await api("/memory/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ window_days: days, consent_id: consentId }),
  });
  qs("#memory-analysis").textContent = JSON.stringify(result, null, 2);
});
qs("#memory-reconstruct").addEventListener("click", async () => {
  const consentId = qs("#memory-consent-id").value.trim();
  const memoryId = qs("#memory-reconstruct-id").value.trim();
  if (!memoryId) return;
  const result = await api("/memory/reconstruct", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ memory_id: memoryId, consent_id: consentId }),
  });
  qs("#memory-reconstruction").textContent = JSON.stringify(result, null, 2);
});
qs("#mode-apply").addEventListener("click", async () => {
  const mode = qs("#mode-select").value;
  const consentId = qs("#mode-consent-id").value.trim();
  if (!consentId) {
    alert("consent_id required to change mode.");
    return;
  }
  const confirmText = prompt(`Type CONFIRM to switch to ${mode}`);
  if (confirmText !== "CONFIRM") return;
  const result = await api("/mode", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode, consent_id: consentId, confidence: 1.0 }),
  });
  qs("#mode-consent-id").value = "";
  refreshStatus();
  alert(JSON.stringify(result));
});

refreshStatus();
refreshAudit();
refreshConsents();
refreshItems();
refreshDecisions();
refreshDsar();
refreshAirlock();
refreshSessions();
refreshPolicyPack();
refreshReputation();
refreshTwin();
refreshImmune();
refreshMemory();
