import React, { useEffect, useMemo, useState } from "react";
import {
  createApiClient,
  getApiBaseUrl,
  isValidApiBaseUrl,
  logApiBaseUrl,
  resolveConnectionState,
} from "../../shared/api.js";

import ChatPanel from "./components/ChatPanel.jsx";
import AirlockPanel from "./components/AirlockPanel.jsx";
import AuditPanel from "./components/AuditPanel.jsx";
import ConsentPanel from "./components/ConsentPanel.jsx";
import ModelPanel from "./components/ModelPanel.jsx";
import SettingsPanel from "./components/SettingsPanel.jsx";
import Onboarding from "./components/Onboarding.jsx";
import FrankensteinPanel from "./components/FrankensteinPanel.jsx";

import "./styles.css";

const SETTINGS_KEY = "jarvos_settings";
const ONBOARDED_KEY = "jarvos_onboarded";

function airlockConsentDefaults(plan) {
  return {
    purpose: plan?.purpose || "airlock approval",
    scope: (plan?.scopes || ["airlock.execute"]).join(" "),
    retention: plan?.retention || "1d",
    source: "desktop-ui",
  };
}

function loadLocalSettings() {
  const raw = localStorage.getItem(SETTINGS_KEY);
  return raw ? JSON.parse(raw) : {};
}

function safePortFromUrl(url) {
  try {
    return url ? new URL(url).port || "" : "";
  } catch {
    return "";
  }
}

export default function App() {
  const [apiUrl, setApiUrl] = useState("");
  const [port, setPort] = useState("");
  const [insecureTls, setInsecureTls] = useState(false);
  const [settingsHint, setSettingsHint] = useState("");
  const [onboarded, setOnboarded] = useState(
    typeof window !== "undefined" &&
      window.localStorage.getItem(ONBOARDED_KEY) === "1"
  );

  const [statusMotor, setStatusMotor] = useState("unknown");
  const [statusModel, setStatusModel] = useState("unknown");
  const [statusData, setStatusData] = useState("unknown");
  const [statusAudit, setStatusAudit] = useState("unknown");
  const [statusBanner, setStatusBanner] = useState("");

  const [chatLog, setChatLog] = useState([]);
  const [chatInput, setChatInput] = useState("");

  const [auditEntries, setAuditEntries] = useState([]);
  const [auditFilter, setAuditFilter] = useState("");
  const [auditDetail, setAuditDetail] = useState("");

  const [airlockPlans, setAirlockPlans] = useState([]);
  const [airlockStatus, setAirlockStatus] = useState("");

  const [consents, setConsents] = useState([]);
  const [consentForm, setConsentForm] = useState({
    purpose: "Airlock approval",
    scope: "airlock.execute",
    retention: "1d",
  });
  const [consentHint, setConsentHint] = useState("");

  const [modelStatus, setModelStatus] = useState("");
  const [modelHint, setModelHint] = useState("");
  const [modelPullName, setModelPullName] = useState("");

  const [forceDemo, setForceDemo] = useState(false);
  const [connectionState, setConnectionState] = useState("unknown");
  const [connectionError, setConnectionError] = useState("");
  const [connectionLoading, setConnectionLoading] = useState(false);

  const api = useMemo(() => createApiClient(apiUrl), [apiUrl]);

  useEffect(() => {
    const boot = async () => {
      const saved = loadLocalSettings();
      const baseUrl = getApiBaseUrl();
      const savedUrl = (saved.apiUrl || "").trim();

      const nextUrl =
        savedUrl && isValidApiBaseUrl(savedUrl) ? savedUrl : baseUrl;

      setApiUrl(nextUrl);
      logApiBaseUrl(nextUrl);
      setPort(saved.port || safePortFromUrl(nextUrl));
      setInsecureTls(Boolean(saved.insecureTls));

      if (savedUrl && isValidApiBaseUrl(savedUrl)) {
        setSettingsHint("Using saved API URL override.");
      } else {
        setSettingsHint("Using default API URL.");
      }
    };

    boot();
  }, []);

  useEffect(() => {
    if (!apiUrl) {
      setConnectionState("error");
      setConnectionError("API URL no configurado.");
      setConnectionLoading(false);
      return;
    }

    const checkConnection = async () => {
      if (forceDemo) {
        setConnectionState("demo");
        setConnectionError("");
        setConnectionLoading(false);
        return;
      }

      setConnectionLoading(true);
      const healthRes = await api.get("/health");
      const nextState = resolveConnectionState({
        forceDemo,
        healthOk: healthRes.ok,
      });

      setConnectionState(nextState);
      setConnectionError(
        healthRes.ok ? "" : healthRes.data.error || "No se pudo conectar."
      );
      setConnectionLoading(false);
    };

    checkConnection();
  }, [apiUrl, api, forceDemo]);

  useEffect(() => {
    if (!apiUrl) return;

    if (!onboarded) {
      refreshStatus();
      return;
    }

    refreshAudit();
    refreshAirlock();
    refreshConsents();
    refreshModel();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiUrl, airlockStatus, onboarded]);

  const refreshStatus = async () => {
    setStatusBanner("");
    setStatusMotor("unknown");
    setStatusData("unknown");
    setStatusAudit("unknown");
    setStatusModel("unknown");

    const healthRes = await api.get("/health");
    if (healthRes.ok) {
      setStatusMotor("ok");
      setStatusData("ok");
      setStatusAudit("ok");
    } else {
      setStatusMotor("down");
      setStatusData("unknown");
      setStatusAudit("unknown");
      setStatusBanner(
        "No se pudo conectar al motor local. Puedes continuar en modo interfaz."
      );
    }

    const modelRes = await api.get("/models/status");
    if (modelRes.ok) {
      const ollama = modelRes.data.ollama || {};
      setStatusModel(modelRes.data.ok && ollama.available ? "ok" : "degraded");
    } else {
      setStatusModel("down");
    }
  };

  const refreshAudit = async () => {
    const res = await api.get("/audit");
    if (res.ok) {
      setAuditEntries(res.data.entries || []);
      setAuditDetail("");
    } else {
      setAuditEntries([]);
      setAuditDetail(res.data.error || "Failed to load audit");
    }
  };

  const refreshAirlock = async () => {
    const qs = airlockStatus
      ? `?status=${encodeURIComponent(airlockStatus)}`
      : "";
    const res = await api.get(`/airlock/plans${qs}`);
    setAirlockPlans(res.ok ? res.data.plans || [] : []);
  };

  const refreshConsents = async () => {
    const res = await api.get("/consents");
    if (res.ok) {
      setConsents(res.data.consents || []);
      setConsentHint("");
    } else {
      setConsents([]);
      setConsentHint(res.data.error || "Consent list unavailable");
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
      if (consentRes.ok) finalConsent = consentRes.data.consent_id;
    }

    const res = await api.post(`/airlock/plan/${plan.plan_id}/approve`, {
      approval_token: "",
      consent_id: finalConsent,
    });

    if (!res.ok) setSettingsHint(res.data.error || "Approve failed");
    refreshAirlock();
    refreshConsents();
  };

  const executePlan = async (plan) => {
    const res = await api.post(`/airlock/plan/${plan.plan_id}/execute`, {
      actor_role: "user",
    });

    if (!res.ok) setSettingsHint(res.data.error || "Execute failed");
    refreshAirlock();
  };

  const handleModel = async (path, payload) => {
    await api.post(path, payload);
    refreshModel();
  };

  const copyModelCommand = async () => {
    const command = modelPullName
      ? `ollama pull ${modelPullName}`
      : "ollama serve";

    try {
      await navigator.clipboard.writeText(command);
      setModelHint(`Copied: ${command}`);
    } catch {
      setModelHint(`Copy failed: ${command}`);
    }
  };

  const saveSettings = async () => {
    const trimmedApi = apiUrl.trim();
    if (trimmedApi && !isValidApiBaseUrl(trimmedApi)) {
      setSettingsHint("API URL invalida. Usa http(s)://host:puerto.");
      return;
    }

    const next = { apiUrl, port, insecureTls };
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(next));

    if (window.jarvosDesktop?.setApiUrl) {
      const res = await window.jarvosDesktop.setApiUrl(apiUrl);
      if (res?.ok === false) {
        setSettingsHint(res.error || "Failed to update host API URL.");
        return;
      }
    }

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

  if (!onboarded) {
    return (
      <Onboarding
        statusMotor={statusMotor}
        statusModel={statusModel}
        statusData={statusData}
        statusAudit={statusAudit}
        banner={statusBanner}
        onStart={() => {
          localStorage.setItem(ONBOARDED_KEY, "1");
          setOnboarded(true);
        }}
      />
    );
  }

  return (
    <div className="app-shell status-page page">
      <header className="topbar">
        <div className="topbar-left">
          <img
            className="brand-mark"
            src="/jarvos-logo.png"
            alt="JarvOS"
            draggable="false"
          />
          <div className="brand-stack">
            <h1 className="brand-title">JarvOS Cockpit</h1>
            <div className="brand-sub">Lab Runtime</div>
          </div>
        </div>

        <div className="topbar-center">
          <div className="topbar-line">
            <span className="label">Modo:</span>
            <span className="value">
              Frankenstein • Solo lectura • Auditoría activa
            </span>
          </div>
          <div className="topbar-line">
            <span className="label">Fuente:</span>
            <span className="value mono">{apiUrl || "no configurado"}</span>
          </div>
          {connectionError ? (
            <div className="topbar-error">{connectionError}</div>
          ) : (
            <div className="topbar-hint">{settingsHint}</div>
          )}
        </div>

        <div className="topbar-right">
          <div className="pills">
            <span
              className={`pill ${
                connectionState === "connected"
                  ? "pill-ok"
                  : connectionState === "demo"
                    ? "pill-demo"
                    : "pill-bad"
              }`}
            >
              {connectionState === "connected"
                ? "CONNECTED"
                : connectionState === "demo"
                  ? "DEMO"
                  : "ERROR"}
            </span>
            <span className="pill pill-neutral">FRANKENSTEIN</span>
            <span className="pill pill-neutral">DATA CORE</span>
            <span className="pill pill-neutral">AGENTSMITH</span>
          </div>

          <div className="actions">
            <label className="toggle">
              <input
                type="checkbox"
                checked={forceDemo}
                onChange={(e) => setForceDemo(e.target.checked)}
              />
              <span>Force Demo</span>
            </label>

            <button
              className="btn"
              onClick={() => {
                if (!apiUrl) return;
                setConnectionLoading(true);
                api.get("/health").then((healthRes) => {
                  const nextState = resolveConnectionState({
                    forceDemo,
                    healthOk: healthRes.ok,
                  });
                  setConnectionState(nextState);
                  setConnectionError(
                    healthRes.ok
                      ? ""
                      : healthRes.data.error || "No se pudo conectar."
                  );
                  setConnectionLoading(false);
                });
              }}
              disabled={connectionLoading}
            >
              {connectionLoading ? "Checking..." : "Retry"}
            </button>

            <button
              className="btn btn-ghost"
              onClick={() => {
                document
                  .querySelector(".panel.settings-panel")
                  ?.scrollIntoView({ behavior: "smooth", block: "start" });
              }}
            >
              Settings
            </button>
          </div>
        </div>
      </header>

      <main className="main-grid">
        <FrankensteinPanel api={api} apiUrl={apiUrl} />
        <ChatPanel
          chatLog={chatLog}
          chatInput={chatInput}
          onInputChange={setChatInput}
          onSend={sendChat}
        />
        <AirlockPanel
          plans={filteredPlans}
          status={airlockStatus}
          onStatusChange={setAirlockStatus}
          onRefresh={refreshAirlock}
          onApprove={approvePlan}
          onExecute={executePlan}
        />
        <AuditPanel
          entries={filteredAudit}
          filter={auditFilter}
          onFilterChange={setAuditFilter}
          onRefresh={refreshAudit}
          detail={auditDetail}
          onSelect={(entry) => setAuditDetail(JSON.stringify(entry, null, 2))}
        />
        <ConsentPanel
          form={consentForm}
          onFormChange={setConsentForm}
          onCreate={async () => {
            const res = await api.post("/consents", {
              ...consentForm,
              source: "desktop-ui",
            });
            if (res.ok) {
              setConsentHint(`Consent created: ${res.data.consent_id}`);
            } else {
              setConsentHint(res.data.error || "Consent creation failed");
            }
            refreshConsents();
          }}
          onRefresh={refreshConsents}
          consents={consents}
          hint={consentHint}
        />
        <ModelPanel
          status={modelStatus}
          hint={modelHint}
          pullName={modelPullName}
          onPullNameChange={setModelPullName}
          onAction={handleModel}
          onCopy={copyModelCommand}
        />
        <SettingsPanel
          apiUrl={apiUrl}
          port={port}
          insecureTls={insecureTls}
          onChange={(next) => {
            if (Object.prototype.hasOwnProperty.call(next, "apiUrl")) {
              setApiUrl(next.apiUrl);
              setPort(safePortFromUrl(next.apiUrl));
            }
            if (Object.prototype.hasOwnProperty.call(next, "port")) {
              setPort(next.port);
            }
            if (Object.prototype.hasOwnProperty.call(next, "insecureTls")) {
              setInsecureTls(next.insecureTls);
            }
          }}
          onSave={saveSettings}
          hint={settingsHint}
        />
      </main>
    </div>
  );
}

