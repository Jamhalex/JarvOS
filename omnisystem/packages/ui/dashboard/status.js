const qs = (sel) => document.querySelector(sel);

function textOr(value, fallback = "-") {
  return value === undefined || value === null || value === "" ? fallback : value;
}

async function api(path) {
  const res = await fetch(path, { method: "GET" });
  if (!res.ok) {
    throw new Error(`Request failed: ${res.status}`);
  }
  return res.json();
}

function renderStatus(status) {
  const state = textOr(status.state, "RESTRICTED");
  const stateEl = qs("#state-value");
  stateEl.textContent = state;
  stateEl.classList.toggle("state-alert", state === "ERROR_SAFE" || state === "REVOKED");
  qs("#state-message").textContent = textOr(status.message, "Estado no disponible.");
  qs("#state-safety").textContent = textOr(status.safety, "ATTENTION");
  qs("#state-pending").textContent = textOr(status.pending_effects_count, 0);
  qs("#state-version").textContent = textOr(status.version, "unknown");
  qs("#state-timestamp").textContent = textOr(status.timestamp, "-");
}

function renderEffects(effects) {
  const pending = effects.pending || [];
  if (!pending.length) {
    qs("#effects-list").innerHTML = "<div class=\"empty\">Sin efectos pendientes.</div>";
    return;
  }
  qs("#effects-list").innerHTML = pending
    .map((effect) => {
      return `
        <div class="list-item">
          <div><strong>${textOr(effect.effect_name, "effect")}</strong> (${textOr(
        effect.status,
        "pending"
      )})</div>
          <div class="meta">ID: ${textOr(effect.effect_id)}</div>
          <div class="meta">Creado: ${textOr(effect.created_at)}</div>
        </div>
      `;
    })
    .join("");
}

function renderAudit(entries) {
  const list = entries || [];
  if (!list.length) {
    qs("#audit-list").innerHTML = "<div class=\"empty\">Sin eventos auditados.</div>";
    return;
  }
  qs("#audit-list").innerHTML = list
    .map((entry) => {
      return `
        <div class="list-item">
          <div><strong>${textOr(entry.type, "Evento")}</strong> - ${textOr(
        entry.decision,
        "-"
      )}</div>
          <div class="meta">Actor: ${textOr(entry.actor_type)} / ${textOr(
        entry.actor_id
      )}</div>
          <div class="meta">Hora: ${textOr(entry.timestamp, "-")}</div>
          <div class="meta">Motivo: ${textOr(entry.reason, "-")}</div>
        </div>
      `;
    })
    .join("");
}

async function refresh() {
  try {
    const [status, effects, audit] = await Promise.all([
      api("/api/status"),
      api("/api/effects?limit=5"),
      api("/api/audit?limit=10"),
    ]);
    renderStatus(status);
    renderEffects(effects);
    renderAudit(audit);
  } catch (err) {
    qs("#state-message").textContent = "Estado no disponible.";
    qs("#effects-list").innerHTML = "<div class=\"empty\">Sin datos.</div>";
    qs("#audit-list").innerHTML = "<div class=\"empty\">Sin datos.</div>";
  }
}

qs("#refresh-btn").addEventListener("click", refresh);
refresh();
setInterval(refresh, 5000);
