import React, { useEffect, useMemo, useState } from "react";
import { createApiClient, defaultApiUrl } from "../../../shared/api.js";

const SETTINGS_KEY = "jarvos_settings";

function airlockConsentDefaults(plan) {
  return {
    purpose: plan?.purpose || "airlock approval",
    scope: (plan?.scopes || ["airlock.execute"]).join(" "),
    retention: plan?.retention || "1d",
    source: "purist-ui",
  };
}

async function loadConfigFile() {
  try {
    const res = await fetch("/config.json");
    if (!res.ok) return {};
    return await res.json();
  } catch (err) {
    return {};
  }
}

export default function App() {
  const [apiUrl, setApiUrl] = useState(defaultApiUrl());
  const [runtimeDir, setRuntimeDir] = useState("");
  const [port, setPort] = useState("");
  const [insecureTls, setInsecureTls] = useState(false);
  const [chatLog, setChatLog] = useState([]);
  const [chatInput, setChatInput] = useState("");
  const [auditEntries, setAuditEntries] = useState([]);
  const [auditFilter, setAuditFilter] = useState("");
  const [auditDetail, setAuditDetail] = useState("");
  const [airlockPlans, setAirlockPlans] = useState([]);
  const [airlockStatus, setAirlockStatus] = useState("");
  const [modelStatus, setModelStatus] = useState("");
  const [modelHint, setModelHint] = useState("");
  const [modelPullName, setModelPullName] = useState("");
  const [settingsHint, setSettingsHint] = useState("");

  const api = useMemo(() => createApiClient(apiUrl), [apiUrl]);

  useEffect(() => {
    const boot = async () => {
      const saved = localStorage.getItem(SETTINGS_KEY);
      const parsed = saved ? JSON.parse(saved) : {};
      const config = await loadConfigFile();
      const envUrl =
        import.meta.env.VITE_OMNISYSTEM_API_URL || import.meta.env.VITE_API_URL;
      const nextUrl =
        parsed.apiUrl || config.apiUrl || envUrl || defaultApiUrl();
      setApiUrl(nextUrl);
      setRuntimeDir(parsed.runtimeDir || "");
      setPort(parsed.port || "");
      setInsecureTls(Boolean(parsed.insecureTls));
      setSettingsHint("Purist client connects to a running local API.");
    };
    boot();
  }, []);

  useEffect(() => {
    refreshAudit();
    refreshAirlock();
    refreshModel();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiUrl]);

  const refreshAudit = async () => {
    const res = await api.get("/audit");
    if (res.ok) {
      setAuditEntries(res.data.entries || []);
    } else {
      setAuditEntries([]);
      setAuditDetail(res.data.error || "Failed to load audit");
    }
  };

  const refreshAirlock = async () => {
    const res = await api.get("/airlock/plans");
    if (res.ok) {
      setAirlockPlans(res.data.plans || []);
    } else {
      setAirlockPlans([]);
    }
  };

  const refreshModel = async () => {
    const res = await api.get("/models/status");
    if (!res.ok) {
      setModelStatus(res.data.error || "Model status unavailable");
      return;
    }
    const ollama = res.data.ollama || {};
    setModelStatus(
      `available: ${ollama.available} | running: ${ollama.running} | models: ${(ollama.models || []).join(", ")}`
    );
    setModelHint(
      ollama.available
        ? "Manage local Ollama via the controls."
        : "Ollama not found; install or set OMNISYSTEM_OLLAMA_COMMAND."
    );
  };

  const sendChat = async () => {
    const text = chatInput.trim();
    if (!text) return;
    setChatLog((prev) => [{ role: "user", text }, ...prev]);
    setChatInput("");
    const res = await api.post("/jarvos/query", { text, source: "user" });
    if (res.ok) {
      setChatLog((prev) => [
        {
          role: "jarvos",
          text: `${res.data.answer || "(no answer)"} (audit: ${res.data.audit_id || "n/a"})`,
        },
        ...prev,
      ]);
    } else {
      setChatLog((prev) => [
        { role: "error", text: res.data.error || "Request failed" },
        ...prev,
      ]);
    }
  };

  const approvePlan = async (plan) => {
    const consentId = plan?.linked?.consent_id || "";
    let finalConsent = consentId;
    if (!finalConsent) {
      const defaults = airlockConsentDefaults(plan);
      const consentRes = await api.post("/consents", defaults);
      if (consentRes.ok) {
        finalConsent = consentRes.data.consent_id;
      }
    }
    const res = await api.post(`/airlock/plan/${plan.plan_id}/approve`, {
      approval_token: "",
      consent_id: finalConsent,
    });
    if (!res.ok) {
      setSettingsHint(res.data.error || "Approve failed");
    }
    refreshAirlock();
  };

  const handleModel = async (path, payload) => {
    await api.post(path, payload);
    refreshModel();
  };

  const saveSettings = () => {
    const next = {
      apiUrl,
      runtimeDir,
      port,
      insecureTls,
    };
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(next));
    setSettingsHint("Settings saved.");
  };

  const filteredAudit = auditEntries
    .filter((entry) => {
      if (!auditFilter) return true;
      const blob = `${entry.what || ""} ${entry.source || ""}`.toLowerCase();
      return blob.includes(auditFilter.toLowerCase());
    })
    .slice()
    .reverse();

  const filteredPlans = airlockPlans.filter((plan) =>
    airlockStatus ? plan.status === airlockStatus : true
  );

  return (
    <div className="page">
      <header>
        <h1>JarvOS Purist Client</h1>
        <p>Thin client for a systemd-managed local API.</p>
      </header>
      <main>
        <section className="panel">
          <h2>Chat / Query</h2>
          <div className="scroll">
            {chatLog.map((entry, idx) => (
              <div key={idx} className="entry">
                <strong>{entry.role}</strong>
                <div>{entry.text}</div>
              </div>
            ))}
          </div>
          <div className="row">
            <input
              value={chatInput}
              onChange={(event) => setChatInput(event.target.value)}
              placeholder="Ask JarvOS..."
            />
            <button onClick={sendChat}>Send</button>
          </div>
        </section>
        <section className="panel">
          <h2>Airlock Queue</h2>
          <div className="row">
            <label>
              Status filter
              <select
                value={airlockStatus}
                onChange={(event) => setAirlockStatus(event.target.value)}
              >
                <option value="">All</option>
                <option value="PENDING">PENDING</option>
                <option value="APPROVED">APPROVED</option>
                <option value="EXECUTED">EXECUTED</option>
                <option value="CANCELLED">CANCELLED</option>
              </select>
            </label>
            <button onClick={refreshAirlock}>Refresh</button>
          </div>
          <div className="scroll">
            {filteredPlans.map((plan) => (
              <div className="entry" key={plan.plan_id}>
                <strong>
                  {plan.action_type} ({plan.status})
                </strong>
                <div>{plan.plan_id}</div>
                <div className="row">
                  <button onClick={() => approvePlan(plan)}>Approve</button>
                  <button disabled>Execute (restricted)</button>
                </div>
              </div>
            ))}
          </div>
        </section>
        <section className="panel">
          <h2>Audit Viewer</h2>
          <div className="row">
            <input
              value={auditFilter}
              onChange={(event) => setAuditFilter(event.target.value)}
              placeholder="Filter by type/source"
            />
            <button onClick={refreshAudit}>Refresh</button>
          </div>
          <div className="scroll">
            {filteredAudit.map((entry) => (
              <div
                className="entry"
                key={entry.entry_id || `${entry.timestamp}-${entry.what}`}
                onClick={() => setAuditDetail(JSON.stringify(entry, null, 2))}
              >
                {entry.timestamp} {entry.what}
              </div>
            ))}
          </div>
          <pre className="detail">{auditDetail}</pre>
        </section>
        <section className="panel">
          <h2>Model Control (Ollama)</h2>
          <div>{modelStatus}</div>
          <div className="row">
            <button onClick={() => handleModel("/models/ollama/start")}>Start</button>
            <button onClick={() => handleModel("/models/ollama/stop")}>Stop</button>
            <button onClick={() => handleModel("/models/ollama/restart")}>Restart</button>
          </div>
          <div className="row">
            <input
              value={modelPullName}
              onChange={(event) => setModelPullName(event.target.value)}
              placeholder="model name (e.g., llama3)"
            />
            <button onClick={() => handleModel("/models/ollama/pull", { model: modelPullName })}>
              Pull
            </button>
            <button
              onClick={() => {
                const cmd = modelPullName ? `ollama pull ${modelPullName}` : "ollama serve";
                navigator.clipboard.writeText(cmd);
                setModelHint(`Copied: ${cmd}`);
              }}
            >
              Copy Command
            </button>
          </div>
          <div className="hint">{modelHint}</div>
        </section>
        <section className="panel">
          <h2>Settings</h2>
          <label>
            API URL
            <input value={apiUrl} onChange={(event) => setApiUrl(event.target.value)} />
          </label>
          <label>
            Runtime dir
            <input
              value={runtimeDir}
              onChange={(event) => setRuntimeDir(event.target.value)}
            />
          </label>
          <label>
            Port
            <input value={port} onChange={(event) => setPort(event.target.value)} />
          </label>
          <label className="row">
            <input
              type="checkbox"
              checked={insecureTls}
              onChange={(event) => setInsecureTls(event.target.checked)}
            />
            <span>Allow insecure TLS for dev</span>
          </label>
          <div className="row">
            <button onClick={saveSettings}>Save</button>
          </div>
          <div className="hint">{settingsHint}</div>
        </section>
      </main>
    </div>
  );
}
