import { createApiClient, defaultApiUrl } from "../../shared/api.js";

const chatLog = document.getElementById("chat-log");
const chatInput = document.getElementById("chat-input");
const chatSend = document.getElementById("chat-send");
const airlockList = document.getElementById("airlock-list");
const airlockRefresh = document.getElementById("airlock-refresh");
const airlockStatus = document.getElementById("airlock-status");
const auditList = document.getElementById("audit-list");
const auditDetail = document.getElementById("audit-detail");
const auditFilter = document.getElementById("audit-filter");
const auditRefresh = document.getElementById("audit-refresh");
const modelStatus = document.getElementById("model-status");
const modelStart = document.getElementById("model-start");
const modelStop = document.getElementById("model-stop");
const modelRestart = document.getElementById("model-restart");
const modelPullInput = document.getElementById("model-pull-input");
const modelPull = document.getElementById("model-pull");
const modelCopy = document.getElementById("model-copy");
const modelHint = document.getElementById("model-hint");
const settingApiUrl = document.getElementById("setting-api-url");
const settingRuntimeDir = document.getElementById("setting-runtime-dir");
const settingPort = document.getElementById("setting-port");
const settingInsecure = document.getElementById("setting-insecure");
const settingsSave = document.getElementById("settings-save");
const settingsRestart = document.getElementById("settings-restart");
const settingsHint = document.getElementById("settings-hint");

let apiUrl = defaultApiUrl();
let api = createApiClient(apiUrl);

function renderChatEntry(label, text) {
  const div = document.createElement("div");
  div.className = "entry";
  div.innerHTML = `<strong>${label}</strong><div>${text}</div>`;
  chatLog.prepend(div);
}

function loadSettings() {
  if (window.jarvosDesktop?.getSettings) {
    return window.jarvosDesktop.getSettings();
  }
  const raw = localStorage.getItem("jarvos_settings");
  return raw ? JSON.parse(raw) : { apiUrl };
}

function saveSettings(next) {
  if (window.jarvosDesktop?.setSettings) {
    return window.jarvosDesktop.setSettings(next);
  }
  localStorage.setItem("jarvos_settings", JSON.stringify(next));
  return Promise.resolve(next);
}

async function boot() {
  const settings = await loadSettings();
  apiUrl = settings.apiUrl || defaultApiUrl();
  api = createApiClient(apiUrl);
  settingApiUrl.value = apiUrl;
  settingRuntimeDir.value = settings.runtimeDir || "";
  settingPort.value = settings.port || "";
  settingInsecure.checked = Boolean(settings.insecureTls);
  settingsHint.textContent = "Backend runs locally with TLS by default.";
  refreshAudit();
  refreshAirlock();
  refreshModelStatus();
}

async function sendChat() {
  const text = chatInput.value.trim();
  if (!text) return;
  renderChatEntry("You", text);
  chatInput.value = "";
  const res = await api.post("/jarvos/query", { text, source: "user" });
  if (res.ok) {
    renderChatEntry(
      "JarvOS",
      `${res.data.answer || "(no answer)"} (audit: ${res.data.audit_id || "n/a"})`
    );
  } else {
    renderChatEntry("Error", res.data.error || "Request failed");
  }
}

async function refreshAudit() {
  const res = await api.get("/audit");
  auditList.innerHTML = "";
  if (!res.ok) {
    auditList.textContent = res.data.error || "Failed to load audit";
    return;
  }
  const filterText = auditFilter.value.trim().toLowerCase();
  (res.data.entries || [])
    .filter((entry) => {
      if (!filterText) return true;
      const blob = `${entry.what || ""} ${entry.source || ""}`.toLowerCase();
      return blob.includes(filterText);
    })
    .slice()
    .reverse()
    .forEach((entry) => {
      const div = document.createElement("div");
      div.className = "entry";
      div.textContent = `${entry.timestamp || ""} ${entry.what || ""}`;
      div.addEventListener("click", () => {
        auditDetail.textContent = JSON.stringify(entry, null, 2);
      });
      auditList.appendChild(div);
    });
}

function airlockConsentDefaults(plan) {
  return {
    purpose: plan?.purpose || "airlock approval",
    scope: (plan?.scopes || ["airlock.execute"]).join(" "),
    retention: plan?.retention || "1d",
    source: "desktop-ui",
  };
}

async function refreshAirlock() {
  const res = await api.get("/airlock/plans");
  airlockList.innerHTML = "";
  if (!res.ok) {
    airlockList.textContent = res.data.error || "Failed to load plans";
    return;
  }
  const statusFilter = airlockStatus.value;
  (res.data.plans || [])
    .filter((plan) => (statusFilter ? plan.status === statusFilter : true))
    .reverse()
    .forEach((plan) => {
      const div = document.createElement("div");
      div.className = "entry";
      const title = `${plan.action_type || ""} (${plan.status || "UNKNOWN"})`;
      const consentId = plan.linked?.consent_id || "";
      div.innerHTML = `<strong>${title}</strong><div>${plan.plan_id || ""}</div>`;

      const approve = document.createElement("button");
      approve.textContent = "Approve";
      approve.addEventListener("click", async () => {
        const payload = { approval_token: "", consent_id: consentId || "" };
        if (!consentId) {
          const defaults = airlockConsentDefaults(plan);
          const consentRes = await api.post("/consents", defaults);
          if (consentRes.ok) {
            payload.consent_id = consentRes.data.consent_id;
          }
        }
        const resApprove = await api.post(
          `/airlock/plan/${plan.plan_id}/approve`,
          payload
        );
        if (!resApprove.ok) {
          alert(resApprove.data.error || "Approve failed");
        }
        refreshAirlock();
      });

      const execute = document.createElement("button");
      execute.textContent = "Execute (restricted)";
      execute.disabled = true;

      const row = document.createElement("div");
      row.className = "row";
      row.appendChild(approve);
      row.appendChild(execute);
      div.appendChild(row);
      airlockList.appendChild(div);
    });
}

async function refreshModelStatus() {
  const res = await api.get("/models/status");
  if (!res.ok) {
    modelStatus.textContent = res.data.error || "Failed to load model status";
    return;
  }
  const ollama = res.data.ollama || {};
  modelStatus.textContent = `available: ${ollama.available} | running: ${ollama.running} | models: ${(
    ollama.models || []
  ).join(", ")}`;
  modelHint.textContent = ollama.available
    ? "Use controls to manage local Ollama."
    : "Ollama command not found; install or set OMNISYSTEM_OLLAMA_COMMAND.";
}

async function modelControl(path, payload) {
  const res = await api.post(path, payload);
  if (!res.ok) {
    modelHint.textContent = res.data.error || "Model control failed";
  }
  refreshModelStatus();
}

chatSend.addEventListener("click", sendChat);
chatInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    sendChat();
  }
});

airlockRefresh.addEventListener("click", refreshAirlock);
airlockStatus.addEventListener("change", refreshAirlock);
auditRefresh.addEventListener("click", refreshAudit);
auditFilter.addEventListener("input", refreshAudit);

modelStart.addEventListener("click", () => modelControl("/models/ollama/start"));
modelStop.addEventListener("click", () => modelControl("/models/ollama/stop"));
modelRestart.addEventListener("click", () => modelControl("/models/ollama/restart"));
modelPull.addEventListener("click", () =>
  modelControl("/models/ollama/pull", { model: modelPullInput.value.trim() })
);
modelCopy.addEventListener("click", async () => {
  const model = modelPullInput.value.trim();
  const command = model ? `ollama pull ${model}` : "ollama serve";
  await navigator.clipboard.writeText(command);
  modelHint.textContent = `Copied: ${command}`;
});

settingsSave.addEventListener("click", async () => {
  const next = {
    apiUrl: settingApiUrl.value.trim(),
    runtimeDir: settingRuntimeDir.value.trim(),
    port: Number(settingPort.value || 0),
    insecureTls: settingInsecure.checked,
  };
  const saved = await saveSettings(next);
  apiUrl = saved.apiUrl || defaultApiUrl();
  api = createApiClient(apiUrl);
  settingsHint.textContent = "Settings saved.";
});

settingsRestart.addEventListener("click", async () => {
  if (window.jarvosDesktop?.restartBackend) {
    const res = await window.jarvosDesktop.restartBackend();
    settingsHint.textContent = res.ok
      ? "Backend restarted."
      : "Backend restart failed.";
    refreshModelStatus();
    refreshAirlock();
    refreshAudit();
  } else {
    settingsHint.textContent = "Restart only available in Electron.";
  }
});

boot();
