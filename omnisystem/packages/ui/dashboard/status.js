const qs = (sel) => document.querySelector(sel);

function textOr(value, fallback = "-") {
  return value === undefined || value === null || value === "" ? fallback : value;
}

function listOr(value) {
  if (!Array.isArray(value) || value.length === 0) {
    return "ninguna";
  }
  return value.join(", ");
}

async function api(path) {
  const res = await fetch(path, { method: "GET" });
  if (!res.ok) {
    throw new Error(`Request failed: ${res.status}`);
  }
  return res.json();
}

function renderStatus(status) {
  const safeStatus = status || {};
  const state = textOr(safeStatus.state, "RESTRICTED");
  const stateEl = qs("#state-value");
  stateEl.textContent = state;
  stateEl.classList.toggle("state-alert", state === "ERROR_SAFE" || state === "REVOKED");
  qs("#state-message").textContent = textOr(safeStatus.message, "Estado no disponible.");
  qs("#state-safety").textContent = textOr(safeStatus.safety, "ATTENTION");
  qs("#state-pending").textContent = textOr(safeStatus.pending_effects_count, 0);
  qs("#state-version").textContent = textOr(safeStatus.version, "unknown");
  qs("#state-timestamp").textContent = textOr(safeStatus.timestamp, "-");
  const truth = safeStatus.operational_truth || {};
  qs("#truth-doing").textContent = listOr(truth.doing);
  qs("#truth-not-doing").textContent = listOr(truth.not_doing);
  qs("#truth-cannot-do").textContent = listOr(truth.cannot_do);
}

function renderEffects(effects) {
  const pending = (effects && effects.pending) || [];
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
  const list = Array.isArray(entries) ? entries : [];
  const emptyEl = qs("#audit-empty");
  const rowsEl = qs("#audit-rows");
  if (!list.length) {
    rowsEl.innerHTML = "";
    emptyEl.style.display = "block";
    return;
  }
  emptyEl.style.display = "none";
  rowsEl.innerHTML = list
    .map((entry) => {
      return `
        <tr>
          <td>${textOr(entry.timestamp, "-")}</td>
          <td>${textOr(entry.type, "Evento")}</td>
          <td>${textOr(entry.decision, "-")}</td>
          <td>${textOr(entry.actor_type)} / ${textOr(entry.actor_id)}</td>
          <td>${textOr(entry.reason, "-")}</td>
        </tr>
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
    qs("#audit-rows").innerHTML = "";
    qs("#audit-empty").style.display = "block";
  }
}

qs("#refresh-btn").addEventListener("click", refresh);
refresh();
setInterval(refresh, 5000);
