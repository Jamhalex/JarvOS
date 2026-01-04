import React, { useEffect, useMemo, useState } from "react";
import { resolveConnectionState } from "../../../shared/api.js";

const CONNECTION_LABELS = {
  unknown: "desconocido",
  connected: "conectado",
  demo: "demo",
  error: "error",
};

const ORB_LABELS = {
  idle: "idle",
  listening: "escuchando",
  thinking: "pensando",
  stressed: "estres",
  locked: "bloqueado",
  speaking: "hablando",
  error_safe: "error_safe",
};

function eventTitle(item) {
  if (!item) return "evento";
  return item.type || item.event || item.kind || "evento";
}

export default function FrankensteinPanel({ api, apiUrl }) {
  const [intent, setIntent] = useState("");
  const [intentRoute, setIntentRoute] = useState("auto");
  const [intentModel, setIntentModel] = useState("");
  const [loading, setLoading] = useState(false);
  const [response, setResponse] = useState(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState({
    connection: "unknown",
    state: "unknown",
    message: "",
    llm_active: "fallback",
    llm_model: "fallback",
    kill_switch: false,
  });
  const [statusError, setStatusError] = useState("");
  const [timeline, setTimeline] = useState([]);
  const [timelineError, setTimelineError] = useState("");
  const [modes, setModes] = useState({ nani_mode: false, streak_mode: false });
  const [streaks, setStreaks] = useState({ current_streak: 0, best_streak: 0 });
  const [llmStatus, setLlmStatus] = useState(null);
  const [jumpTs, setJumpTs] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [sensorTranscript, setSensorTranscript] = useState("");
  const [listening, setListening] = useState(false);
  const [orbState, setOrbState] = useState("idle");
  const [actionHint, setActionHint] = useState("");
  const [stressActive, setStressActive] = useState(false);
  const [stressProgress, setStressProgress] = useState({ current: 0, total: 0 });
  const [stressErrors, setStressErrors] = useState([]);
  const [stressProposal, setStressProposal] = useState("");
  const [stressConfig, setStressConfig] = useState({
    mode: "concurrent",
    count: 30,
    concurrency: 6,
  });
  const [stressDegraded, setStressDegraded] = useState(0);
  const [stressErrored, setStressErrored] = useState(0);
  const [viewModeTs, setViewModeTs] = useState("");
  const [timelineCompare, setTimelineCompare] = useState({ now: null, then: null });
  const [commandCatalog, setCommandCatalog] = useState([]);
  const [commandError, setCommandError] = useState("");
  const [commandLoading, setCommandLoading] = useState(false);
  const [selectedCommandId, setSelectedCommandId] = useState("");
  const [commandArgs, setCommandArgs] = useState({});
  const [commandOutcome, setCommandOutcome] = useState("");
  const [commandResult, setCommandResult] = useState(null);
  const [commandLatency, setCommandLatency] = useState(null);
  const [commandAuditId, setCommandAuditId] = useState("");
  const [liveAck, setLiveAck] = useState(false);
  const [cinematicMode, setCinematicMode] = useState(false);
  const [forceDemo, setForceDemo] = useState(false);
  const [connectionState, setConnectionState] = useState("unknown");
  const [connectionError, setConnectionError] = useState("");
  const [connectionLoading, setConnectionLoading] = useState(false);
  const [presence, setPresence] = useState(null);
  const [jarvosLine, setJarvosLine] = useState("");
  const [sayText, setSayText] = useState("");
  const [sayHistory, setSayHistory] = useState([]);
  const [sayDetails, setSayDetails] = useState(null);
  const [sayLoading, setSayLoading] = useState(false);

  const canCall = Boolean(apiUrl);

  const refreshAll = async () => {
    if (!apiUrl) return;
    setStatusError("");
    setTimelineError("");
    setConnectionError("");
    if (forceDemo) {
      const nextState = resolveConnectionState({ forceDemo: true, healthOk: true });
      setConnectionState(nextState);
      setStatus((prev) => ({ ...prev, connection: nextState }));
      setConnectionLoading(false);
      return;
    }
    setConnectionLoading(true);
    const healthRes = await api.get("/health");
    if (!healthRes.ok) {
      const failure = healthRes.data.error || "Backend no disponible.";
      const nextState = resolveConnectionState({ forceDemo: false, healthOk: false });
      setConnectionState(nextState);
      setStatus((prev) => ({ ...prev, connection: nextState }));
      setStatusError(failure);
      setConnectionError(failure);
      setConnectionLoading(false);
      return;
    }
    const [statusRes, timelineRes, modesRes, llmRes] = await Promise.all([
      api.get("/api/status"),
      api.get("/api/timeline?limit=12"),
      api.get("/api/modes"),
      api.get("/api/llm/status"),
    ]);
    if (statusRes.ok) {
      setStatus({
        connection: "connected",
        state: statusRes.data.state || "unknown",
        message: statusRes.data.message || "",
        llm_active: statusRes.data.llm_active || "fallback",
        llm_model: statusRes.data.llm_model || "fallback",
        kill_switch: Boolean(statusRes.data.kill_switch),
        view_mode: statusRes.data.view_mode || {},
        pending_effects: statusRes.data.pending_effects || [],
      });
      setViewModeTs(statusRes.data.view_mode?.ts || "");
      if (statusRes.data.presence) {
        setPresence(statusRes.data.presence);
        setJarvosLine(statusRes.data.presence?.voice?.line || "");
      }
    } else {
      const failure = statusRes.data.error || "Estado no disponible.";
      const nextState = resolveConnectionState({
        forceDemo: false,
        healthOk: true,
        fetchOk: false,
      });
      setConnectionState(nextState);
      setStatus((prev) => ({ ...prev, connection: nextState }));
      setStatusError(failure);
      setConnectionError(failure);
    }
    if (timelineRes.ok) {
      setTimeline(timelineRes.data.events || []);
    } else {
      setTimeline([]);
      setTimelineError(timelineRes.data.error || "Timeline no disponible.");
    }
    if (modesRes.ok) {
      setModes(modesRes.data.modes || {});
      setStreaks(modesRes.data.streaks || {});
    }
    if (llmRes.ok) {
      setLlmStatus(llmRes.data.llm || {});
    }
    const finalState = resolveConnectionState({
      forceDemo: false,
      healthOk: true,
      fetchOk: statusRes.ok,
    });
    setConnectionState(finalState);
    setConnectionLoading(false);
  };

  const refreshPresence = async () => {
    if (!apiUrl) return;
    const res = await api.get("/api/presence");
    if (res.ok) {
      setPresence(res.data.presence || null);
      setJarvosLine(res.data.presence?.voice?.line || "");
    }
  };

  const loadCommands = async () => {
    if (!apiUrl) return;
    setCommandError("");
    const res = await api.get("/api/commands");
    if (res.ok) {
      const items = res.data.commands || [];
      setCommandCatalog(items);
      if (!selectedCommandId && items.length) {
        setSelectedCommandId(items[0].id);
      }
    } else {
      setCommandCatalog([]);
      setCommandError(res.data.error || "Catalogo de comandos no disponible.");
    }
  };

  useEffect(() => {
    refreshAll();
    loadCommands();
    refreshPresence();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiUrl]);

  useEffect(() => {
    if (!apiUrl) return;
    refreshAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [forceDemo]);

  useEffect(() => {
    if (!cinematicMode || !apiUrl) return;
    const timer = setInterval(() => {
      refreshPresence();
    }, 1500);
    return () => clearInterval(timer);
  }, [cinematicMode, apiUrl]);

  useEffect(() => {
    let next = "idle";
    if (loading) {
      next = "thinking";
    } else if (listening) {
      next = "listening";
    } else if (status.state === "PAUSED" || status.state === "ERROR_SAFE") {
      next = "error_safe";
    }
    setOrbState(next);
  }, [loading, listening, status.state]);

  useEffect(() => {
    if (!response) return;
    setOrbState("speaking");
    const timer = setTimeout(() => setOrbState("idle"), 1400);
    return () => clearTimeout(timer);
  }, [response]);

  useEffect(() => {
    const command = commandCatalog.find((item) => item.id === selectedCommandId);
    if (!command) return;
    const defaults = {};
    Object.entries(command.args_schema || {}).forEach(([key, schema]) => {
      if (schema && Object.prototype.hasOwnProperty.call(schema, "default")) {
        defaults[key] = schema.default;
      }
    });
    setCommandArgs(defaults);
    setCommandOutcome("");
    setCommandResult(null);
    setCommandLatency(null);
    setCommandAuditId("");
    setLiveAck(false);
  }, [commandCatalog, selectedCommandId]);

  const submitIntent = async () => {
    const trimmed = intent.trim();
    if (!trimmed || !apiUrl) return;
    setLoading(true);
    setError("");
    setResponse(null);
    const payload = {
      intent: trimmed,
      route: intentRoute === "auto" ? "" : intentRoute,
      model: intentModel.trim(),
    };
    const res = await api.post("/api/intent", payload);
    if (res.ok) {
      setResponse(res.data);
    } else {
      setError(res.data.reason || res.data.error || "Solicitud fallida.");
    }
    setLoading(false);
    refreshAll();
  };

  const togglePause = async () => {
    if (!canCall) return;
    const res = await api.post("/api/kill", { enabled: !status.kill_switch });
    if (res.ok) {
      setActionHint(res.data.enabled ? "Sistema en pausa." : "Sistema reanudado.");
      refreshAll();
    } else {
      setActionHint(res.data.error || "No se pudo cambiar pausa.");
    }
  };

  const triggerKillSwitch = async () => {
    if (!canCall) return;
    const res = await api.post("/api/kill", { enabled: true });
    if (res.ok) {
      setActionHint("Kill switch activado. Todo queda en modo seguro.");
      refreshAll();
    } else {
      setActionHint(res.data.error || "Kill switch fallido.");
    }
  };

  const clearMemory = async () => {
    if (!canCall) return;
    const res = await api.post("/api/memory/clear");
    if (res.ok) {
      setActionHint("Solicitud de limpieza registrada (modo seguro).");
      refreshAll();
    } else {
      setActionHint(res.data.error || "No se pudo limpiar memoria.");
    }
  };

  const jumpTimeline = async () => {
    if (!canCall) return;
    const res = await api.post("/api/jump", { ts: jumpTs.trim() });
    if (res.ok) {
      setActionHint(res.data.view_mode?.mode === "view" ? "Vista en modo historico." : "Vista en tiempo real.");
      refreshAll();
    } else {
      setActionHint(res.data.error || "No se pudo saltar en timeline.");
    }
  };

  const searchTimeline = async () => {
    if (!canCall || !searchQuery.trim()) return;
    const res = await api.get(`/api/search?q=${encodeURIComponent(searchQuery.trim())}`);
    if (res.ok) {
      setSearchResults(res.data.results || []);
    } else {
      setSearchResults([]);
      setActionHint(res.data.error || "Busqueda no disponible.");
    }
  };

  const setMode = async (key, value) => {
    if (!canCall) return;
    const res = await api.post("/api/modes", { [key]: value });
    if (res.ok) {
      setModes(res.data.modes || {});
      setStreaks(res.data.streaks || {});
      setActionHint("Modo actualizado.");
    } else {
      setActionHint(res.data.error || "No se pudo actualizar modo.");
    }
  };

  const ingestMock = async (category) => {
    if (!canCall) return;
    await api.post("/api/agent/ingest", { simulate: true, category, count: 1 });
    refreshAll();
  };

  const sendTranscript = async () => {
    const trimmed = sensorTranscript.trim();
    if (!trimmed || !canCall) return;
    await api.post("/api/agent/ingest", {
      events: [
        {
          source: "sensor_audio",
          type: "audio_transcript",
          confidence: 0.58,
          payload_min: { transcript: trimmed, listening: true },
        },
      ],
    });
    setSensorTranscript("");
    refreshAll();
  };

  const snapshotState = async () => {
    if (!canCall) return;
    await api.post("/api/agent/ingest", {
      snapshot: { label: "snapshot_manual", note: "manual cockpit snapshot" },
    });
    refreshAll();
  };

  const runStress = async () => {
    if (!canCall || stressActive) return;
    setStressActive(true);
    setStressErrors([]);
    setStressProposal("");
    setStressDegraded(0);
    setStressErrored(0);
    setStressProgress({ current: 0, total: stressConfig.count });
    const res = await api.post("/api/stress", {
      count: stressConfig.count,
      mode: stressConfig.mode,
      concurrency: stressConfig.concurrency,
    });
    if (res.ok) {
      const results = res.data.results || [];
      let errors = [];
      let degraded = 0;
      let errored = 0;
      results.forEach((item, index) => {
        if (item.outcome === "degraded") {
          degraded += 1;
        }
        if (item.outcome === "error") {
          errored += 1;
          errors.push(`Paso ${index + 1}: ${item.kind} (${item.outcome})`);
        }
      });
      setStressDegraded(degraded);
      setStressErrored(errored);
      setStressErrors(errors);
      setStressProposal(res.data.last_proposal || "");
      setStressProgress({ current: results.length, total: res.data.total || results.length });
    } else {
      setStressErrors([res.data.error || "Fallo en modo estres."]);
    }
    setStressActive(false);
    refreshAll();
  };

  const updateStressConfig = (key, value) => {
    setStressConfig((prev) => ({ ...prev, [key]: value }));
  };

  const generateTimelineEvents = async () => {
    if (!canCall) return;
    await api.post("/api/agent/ingest", { simulate: true, category: "navigation", count: 100 });
    refreshAll();
  };

  const jumpRandomMoment = async () => {
    if (!canCall) return;
    const res = await api.get("/api/timeline?limit=50");
    if (!res.ok || !(res.data.events || []).length) return;
    const events = res.data.events || [];
    const pick = events[Math.floor(Math.random() * events.length)];
    const ts = pick.ts || "";
    if (!ts) return;
    await api.post("/api/jump", { ts });
    setViewModeTs(ts);
    refreshAll();
  };

  const compareNowThen = async () => {
    if (!canCall) return;
    const nowRes = await api.get("/api/status");
    let thenRes = null;
    if (viewModeTs) {
      thenRes = await api.get(`/api/moment?ts=${encodeURIComponent(viewModeTs)}`);
    }
    setTimelineCompare({
      now: nowRes.ok ? nowRes.data : null,
      then: thenRes && thenRes.ok ? thenRes.data.moment : null,
    });
  };

  const effectiveOrbState = useMemo(() => {
    if (cinematicMode && presence?.orb_state) {
      return presence.orb_state;
    }
    return orbState;
  }, [cinematicMode, presence, orbState]);

  const orbClasses = useMemo(() => {
    return `orb orb-${effectiveOrbState}`;
  }, [effectiveOrbState]);

  const selectedCommand = useMemo(() => {
    return commandCatalog.find((item) => item.id === selectedCommandId) || null;
  }, [commandCatalog, selectedCommandId]);

  const commandGroups = useMemo(() => {
    return commandCatalog.reduce((groups, command) => {
      const key = command.component || "Otros";
      if (!groups[key]) {
        groups[key] = [];
      }
      groups[key].push(command);
      return groups;
    }, {});
  }, [commandCatalog]);

  const updateCommandArg = (key, value) => {
    setCommandArgs((prev) => ({ ...prev, [key]: value }));
  };

  const runCommand = async (live = false) => {
    if (!selectedCommand || !canCall) return;
    const killBlocked =
      status.kill_switch && selectedCommand.id !== "jarvos.status";
    if (killBlocked) return;
    if (live && !liveAck) return;
    if (live) {
      const confirmed = window.confirm(`Ejecutar ${selectedCommand.name} en vivo?`);
      if (!confirmed) return;
    }
    setCommandLoading(true);
    setCommandOutcome("");
    setCommandResult(null);
    setCommandLatency(null);
    setCommandAuditId("");
    const res = await api.post("/api/command", {
      command_id: selectedCommand.id,
      args: commandArgs,
      dry_run: !live,
      confirm: live,
    });
    if (res.ok) {
      setCommandOutcome(res.data.outcome || "ok");
      setCommandResult(res.data.result);
      setCommandLatency(res.data.latency_ms || null);
      setCommandAuditId(res.data.audit_event_id || "");
    } else {
      setCommandOutcome(res.data.outcome || "error");
      setCommandResult(res.data.result || res.data.error || res.data);
      setCommandLatency(res.data.latency_ms || null);
      setCommandAuditId(res.data.audit_event_id || "");
    }
    setCommandLoading(false);
    refreshAll();
  };

  const sendSay = async () => {
    const trimmed = sayText.trim();
    if (!trimmed || !canCall || sayLoading) return;
    if (status.kill_switch || presence?.orb_state === "locked") return;
    setSayLoading(true);
    setSayDetails(null);
    setSayText("");
    setSayHistory((prev) => [...prev, { role: "user", text: trimmed }].slice(-4));
    const res = await api.post("/api/say", { text: trimmed, dry_run: true });
    if (res.ok) {
      const line = res.data.voice?.line || "Listo.";
      setPresence(res.data.presence || null);
      setJarvosLine(line);
      setSayHistory((prev) =>
        [...prev, { role: "jarvos", text: line }].slice(-4)
      );
      setSayDetails(res.data);
    } else {
      const line = res.data.error || "No pude procesarlo.";
      setSayHistory((prev) =>
        [...prev, { role: "jarvos", text: line }].slice(-4)
      );
      setSayDetails(res.data);
    }
    setSayLoading(false);
  };

  return (
    <section className="panel frankenstein-panel cockpit-panel">
      <div className="cockpit-header">
        <div>
          <h2>JarvOS Cockpit (Lab Runtime)</h2>
          <p>
            Lab Runtime (Frankenstein): estado vivo, sensores simulados y timeline
            auditable.
          </p>
        </div>
        <div className="orb-stack">
          <div className={orbClasses} />
          <div className="orb-label">{ORB_LABELS[effectiveOrbState]}</div>
        </div>
      </div>
      <div className="cockpit-meta">
        <p className="hint">Fuente: {apiUrl || "no configurado"}</p>
        <p className="hint">
          Conexión:{" "}
          <span
            className={`connection-pill ${
              connectionState === "connected"
                ? "real"
                : connectionState === "demo"
                  ? "demo"
                  : "error"
            }`}
          >
            {connectionState === "connected"
              ? "CONNECTED"
              : connectionState === "demo"
                ? "DEMO"
                : "ERROR"}
          </span>
          <span className="connection-pill frankenstein">FRANKENSTEIN</span>
          <span className="connection-pill datacore">DATA CORE</span>
          <span className="connection-pill agentsmith">AGENTSMITH</span>
        </p>
        <label className="hint force-demo-toggle">
          <input
            type="checkbox"
            checked={forceDemo}
            onChange={(event) => setForceDemo(event.target.checked)}
          />
          Force Demo
        </label>
        {connectionError ? <div className="hint">{connectionError}</div> : null}
        {connectionState === "error" ? (
          <button
            className="retry-button"
            type="button"
            onClick={refreshAll}
            disabled={connectionLoading}
          >
            {connectionLoading ? "Reintentando..." : "Retry"}
          </button>
        ) : null}
      </div>

      <div className="cockpit-grid">
        <div className="cockpit-card cinematic-card">
          <div className="cinematic-header">
            <h3>Cinematic Mode</h3>
            <label className="cinematic-toggle">
              <input
                type="checkbox"
                checked={cinematicMode}
                onChange={(event) => setCinematicMode(event.target.checked)}
              />
              Cinematic Mode
            </label>
          </div>
          {cinematicMode ? (
            <div className="cinematic-body">
              <div className="cinematic-orb">
                <div className={`${orbClasses} orb-large`} />
                <div className="orb-label">{ORB_LABELS[effectiveOrbState]}</div>
              </div>
              <div className="cinematic-line">
                {jarvosLine || presence?.voice?.line || "En espera."}
              </div>
              {status.kill_switch ? (
                <div className="command-banner">
                  Kill switch activo: entrada bloqueada.
                </div>
              ) : null}
              <div className="cinematic-input">
                <input
                  value={sayText}
                  onChange={(event) => setSayText(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") {
                      sendSay();
                    }
                  }}
                  placeholder="JarvOS, ..."
                  disabled={status.kill_switch || sayLoading}
                />
                <button
                  type="button"
                  onClick={sendSay}
                  disabled={status.kill_switch || sayLoading || !sayText.trim()}
                >
                  {sayLoading ? "Procesando..." : "Enviar"}
                </button>
              </div>
              <div className="cinematic-chat">
                {sayHistory.map((entry, index) => (
                  <div key={`${entry.role}-${index}`} className={`line ${entry.role}`}>
                    {entry.text}
                  </div>
                ))}
              </div>
              {sayDetails ? (
                <details className="cinematic-details">
                  <summary>Detalles</summary>
                  <pre>{JSON.stringify(sayDetails, null, 2)}</pre>
                </details>
              ) : null}
            </div>
          ) : (
            <div className="hint">
              Modo cinematografico: voz sintetica y comandos naturales.
            </div>
          )}
        </div>
        <div className="cockpit-card status-card">
          <h3>Estado del motor</h3>
          <div className="frankenstein-status">
            <div>
              Backend: {CONNECTION_LABELS[status.connection] || "desconocido"}
            </div>
            <div>Estado: {status.state}</div>
            <div>LLM: {status.llm_active}</div>
            <div>Modelo: {status.llm_model}</div>
            <div>Kill Switch: {status.kill_switch ? "activo" : "inactivo"}</div>
          </div>
          {status.message ? <div className="hint">{status.message}</div> : null}
          {statusError ? <div className="hint">{statusError}</div> : null}
          <div className="pill-row">
            <span className={`pill ${modes.nani_mode ? "pill-on" : ""}`}>Nani Mode</span>
            <span className={`pill ${modes.streak_mode ? "pill-on" : ""}`}>Streak Mode</span>
            <span className={`pill ${status.view_mode?.mode === "view" ? "pill-on" : ""}`}>
              Timeline View
            </span>
          </div>
          {status.pending_effects?.length ? (
            <div className="effects-list">
              {status.pending_effects.map((effect) => (
                <div key={effect.effect_id} className="effect-chip">
                  {effect.effect}
                </div>
              ))}
            </div>
          ) : null}
        </div>

        <div className="cockpit-card controls-card">
          <h3>Controles seguros</h3>
          <div className="row">
            <button type="button" onClick={togglePause} disabled={!canCall}>
              {status.kill_switch ? "Reanudar" : "Pausar"}
            </button>
            <button type="button" onClick={triggerKillSwitch} disabled={!canCall}>
              Kill Switch
            </button>
            <button type="button" onClick={clearMemory} disabled={!canCall}>
              Clear Memory
            </button>
          </div>
          <div className="row">
            <button type="button" onClick={snapshotState} disabled={!canCall}>
              Snapshot estado
            </button>
            <button type="button" onClick={refreshAll} disabled={!canCall || loading}>
              Refrescar
            </button>
          </div>
          {actionHint ? <div className="hint">{actionHint}</div> : null}
        </div>

        <div className="cockpit-card command-card">
          <h3>Command Console</h3>
          {status.kill_switch ? (
            <div className="command-banner">
              Kill switch activo: solo se permite consultar status.
            </div>
          ) : null}
          {commandError ? <div className="hint">{commandError}</div> : null}
          <div className="command-grid">
            <div className="command-list">
              {Object.entries(commandGroups).map(([group, commands]) => (
                <div className="command-group" key={group}>
                  <div className="command-group-title">{group}</div>
                  <div className="command-chips">
                    {commands.map((command) => (
                      <button
                        key={command.id}
                        type="button"
                        className={`command-chip ${
                          selectedCommandId === command.id ? "is-active" : ""
                        }`}
                        onClick={() => setSelectedCommandId(command.id)}
                      >
                        {command.name}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
            <div className="command-detail">
              {selectedCommand ? (
                <>
                  <div className="command-title">{selectedCommand.name}</div>
                  <div className="command-desc">{selectedCommand.description}</div>
                  {selectedCommand.safety?.requires_confirmation ? (
                    <div className="command-warning">
                      Requiere confirmacion extra para ejecutar en vivo.
                    </div>
                  ) : null}
                  {Object.keys(selectedCommand.args_schema || {}).length ? (
                    <div className="command-args">
                      {Object.entries(selectedCommand.args_schema || {}).map(
                        ([key, schema]) => {
                          const inputType = schema.type === "number" ? "number" : "text";
                          const value = commandArgs[key] ?? "";
                          return (
                            <label key={key}>
                              {key}
                              <input
                                type={inputType}
                                value={value}
                                onChange={(event) => {
                                  const next = event.target.value;
                                  if (inputType === "number") {
                                    updateCommandArg(
                                      key,
                                      next === "" ? "" : Number(next)
                                    );
                                  } else {
                                    updateCommandArg(key, next);
                                  }
                                }}
                              />
                            </label>
                          );
                        }
                      )}
                    </div>
                  ) : (
                    <div className="hint">Sin argumentos.</div>
                  )}
                  <div className="row command-actions">
                    <button
                      type="button"
                      onClick={() => runCommand(false)}
                      disabled={
                        !canCall ||
                        commandLoading ||
                        (status.kill_switch && selectedCommand.id !== "jarvos.status")
                      }
                    >
                      {commandLoading ? "Ejecutando..." : "Run (dry)"}
                    </button>
                    <button
                      type="button"
                      onClick={() => runCommand(true)}
                      disabled={
                        !canCall ||
                        commandLoading ||
                        !liveAck ||
                        (status.kill_switch && selectedCommand.id !== "jarvos.status")
                      }
                    >
                      Run (live)
                    </button>
                  </div>
                  <label className="command-ack">
                    <input
                      type="checkbox"
                      checked={liveAck}
                      onChange={(event) => setLiveAck(event.target.checked)}
                    />
                    I understand (enable live)
                  </label>
                  {commandOutcome ? (
                    <div className="command-meta">
                      Outcome: {commandOutcome}{" "}
                      {commandLatency !== null ? `| ${commandLatency}ms` : ""}
                    </div>
                  ) : null}
                  {commandAuditId ? (
                    <div className="command-meta">
                      Audit: {commandAuditId}
                    </div>
                  ) : null}
                  {commandResult ? (
                    <pre className="command-result">
                      {JSON.stringify(commandResult, null, 2)}
                    </pre>
                  ) : null}
                </>
              ) : (
                <div className="hint">Selecciona un comando del catalogo.</div>
              )}
            </div>
          </div>
        </div>

        <div className="cockpit-card stress-card">
          <h3>Stress: Cognitive Flood</h3>
          <div className="stress-warning">
            Modo estres activo. Resultados pueden ser incoherentes.
          </div>
          <div className="stress-controls">
            <label>
              Mode
              <select
                value={stressConfig.mode}
                onChange={(event) => updateStressConfig("mode", event.target.value)}
              >
                <option value="sequential">sequential</option>
                <option value="concurrent">concurrent</option>
              </select>
            </label>
            <label>
              Count
              <input
                type="number"
                min="1"
                max="60"
                value={stressConfig.count}
                onChange={(event) => updateStressConfig("count", Number(event.target.value))}
              />
            </label>
            <label>
              Concurrency
              <input
                type="number"
                min="1"
                max="12"
                value={stressConfig.concurrency}
                onChange={(event) =>
                  updateStressConfig("concurrency", Number(event.target.value))
                }
              />
            </label>
          </div>
          <div className="row">
            <button type="button" onClick={runStress} disabled={!canCall || stressActive}>
              {stressActive ? "Inundando..." : "Stress: Cognitive Flood"}
            </button>
            <div className="stress-progress">
              {stressProgress.current}/{stressProgress.total} completado
            </div>
          </div>
          <div className="stress-metrics">
            <div>Degradados: {stressDegraded}</div>
            <div>Errores: {stressErrored}</div>
          </div>
          {stressErrors.length ? (
            <div className="stress-errors">
              {stressErrors.map((item) => (
                <div key={item}>{item}</div>
              ))}
            </div>
          ) : null}
          {stressProposal ? (
            <div className="stress-proposal">
              Ultima propuesta recibida:
              <pre>{stressProposal}</pre>
            </div>
          ) : null}
        </div>

        <div className="cockpit-card intent-card">
          <h3>Intents y routing</h3>
          <div className="frankenstein-warning">
            Esto genera una propuesta. No ejecuta acciones irreversibles.
          </div>
          <label>
            Intent
            <textarea
              rows={4}
              value={intent}
              onChange={(event) => setIntent(event.target.value)}
              placeholder="Describe el objetivo con riesgos, alcance y limites."
            />
          </label>
          <div className="row">
            <label>
              Ruta
              <select
                value={intentRoute}
                onChange={(event) => setIntentRoute(event.target.value)}
              >
                <option value="auto">auto</option>
                <option value="fast">fast</option>
                <option value="deep">deep</option>
              </select>
            </label>
            <label>
              Modelo
              <input
                value={intentModel}
                onChange={(event) => setIntentModel(event.target.value)}
                placeholder="ollama/llama3.1"
              />
            </label>
          </div>
          <div className="row">
            <button
              type="button"
              disabled={loading || !intent.trim() || !canCall}
              onClick={submitIntent}
            >
              {loading ? "Generando..." : "Proponer (LLM)"}
            </button>
          </div>
          {error ? <div className="hint">{error}</div> : null}
          {response ? (
            <div className="frankenstein-response">
              <div className="frankenstein-meta">
                LLM: {response.llm || "n/a"} | Modelo: {response.model || "n/a"} | Ruta:{" "}
                {response.route || "n/a"} | Confianza:{" "}
                {typeof response.confidence === "number"
                  ? response.confidence.toFixed(2)
                  : "n/a"}{" "}
                | Timestamp: {response.timestamp || "n/a"}
              </div>
              {response.nani_notice ? (
                <div className="nani-banner">
                  Nani: {response.nani_notice.message || "Modo explicativo activo"}
                </div>
              ) : null}
              <pre className="frankenstein-proposal">
                {response.proposal || "(sin propuesta)"}
              </pre>
            </div>
          ) : null}
        </div>

        <div className="cockpit-card timeline-card">
          <h3>Timeline & busquedas</h3>
          <div className="timeline-banner">
            Vista historica (read-only). No cambia el estado real.
          </div>
          <div className="timeline-view">
            View-mode ts: {viewModeTs || "live"}
          </div>
          <div className="row">
            <input
              value={jumpTs}
              onChange={(event) => setJumpTs(event.target.value)}
              placeholder="timestamp ISO para saltar"
            />
            <button type="button" onClick={jumpTimeline} disabled={!canCall}>
              Timeline Jump
            </button>
          </div>
          <div className="row">
            <input
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
              placeholder="buscar en timeline"
            />
            <button type="button" onClick={searchTimeline} disabled={!canCall}>
              Search
            </button>
          </div>
          {timelineError ? <div className="hint">{timelineError}</div> : null}
          <div className="scroll timeline-scroll">
            {timeline.map((item) => (
              <div className="entry" key={item.event_id || item.snapshot_id || item.ts}>
                <strong>{eventTitle(item)}</strong>
                <div>{item.ts}</div>
                <div className="entry-meta">{item.source || item.actor || item.kind}</div>
              </div>
            ))}
          </div>
          {searchResults.length ? (
            <div className="search-results">
              {searchResults.map((item) => (
                <div className="entry" key={`search-${item.event_id || item.snapshot_id}`}>
                  <strong>{eventTitle(item)}</strong>
                  <div>{item.ts}</div>
                  <div className="entry-meta">{item.source || item.actor || item.kind}</div>
                </div>
              ))}
            </div>
          ) : null}
        </div>

        <div className="cockpit-card timeline-stress-card">
          <h3>Timeline Stress</h3>
          <div className="row">
            <button type="button" onClick={generateTimelineEvents} disabled={!canCall}>
              Generate 100 agent events
            </button>
            <button type="button" onClick={jumpRandomMoment} disabled={!canCall}>
              Jump random moment
            </button>
          </div>
          <div className="row">
            <button type="button" onClick={compareNowThen} disabled={!canCall}>
              Compare now vs then
            </button>
          </div>
          {timelineCompare.now || timelineCompare.then ? (
            <div className="compare-grid">
              <div>
                <div className="compare-title">Ahora</div>
                <pre>{JSON.stringify(timelineCompare.now, null, 2)}</pre>
              </div>
              <div>
                <div className="compare-title">Vista historica</div>
                <pre>{JSON.stringify(timelineCompare.then, null, 2)}</pre>
              </div>
            </div>
          ) : null}
        </div>

        <div className="cockpit-card sensors-card">
          <h3>AgentSmith + sensores</h3>
          <div className="row">
            <button type="button" onClick={() => ingestMock("navigation")} disabled={!canCall}>
              Simular Navegacion
            </button>
            <button type="button" onClick={() => ingestMock("file")} disabled={!canCall}>
              Simular Archivo
            </button>
            <button type="button" onClick={() => ingestMock("media")} disabled={!canCall}>
              Simular Media
            </button>
          </div>
          <div className="row">
            <button type="button" onClick={() => ingestMock("camera")} disabled={!canCall}>
              Capturar Frame
            </button>
            <button type="button" onClick={() => ingestMock("save")} disabled={!canCall}>
              Guardar Foto
            </button>
          </div>
          <label>
            Transcript (audio simulado)
            <textarea
              rows={3}
              value={sensorTranscript}
              onChange={(event) => setSensorTranscript(event.target.value)}
              placeholder="Pega o escribe un transcript de prueba."
            />
          </label>
          <div className="row">
            <button type="button" onClick={sendTranscript} disabled={!canCall}>
              Enviar transcript
            </button>
            <button
              type="button"
              onClick={() => setListening((prev) => !prev)}
              disabled={!canCall}
            >
              {listening ? "Detener escucha" : "Escuchar"}
            </button>
          </div>
        </div>

        <div className="cockpit-card modes-card">
          <h3>Modos especiales</h3>
          <div className="mode-line">
            <div>
              <strong>Nani Mode</strong>
              <p>Te frena cuando falta claridad o hay riesgo.</p>
            </div>
            <button
              type="button"
              onClick={() => setMode("nani_mode", !modes.nani_mode)}
              disabled={!canCall}
            >
              {modes.nani_mode ? "Desactivar" : "Activar"}
            </button>
          </div>
          <div className="mode-line">
            <div>
              <strong>Streak Mode</strong>
              <p>Rachas diarias simuladas para productividad.</p>
            </div>
            <button
              type="button"
              onClick={() => setMode("streak_mode", !modes.streak_mode)}
              disabled={!canCall}
            >
              {modes.streak_mode ? "Desactivar" : "Activar"}
            </button>
          </div>
          <div className="streak-card">
            <div>Racha actual: {streaks.current_streak || 0} dias</div>
            <div>Mejor racha: {streaks.best_streak || 0} dias</div>
          </div>
        </div>
      </div>

      <div className="cockpit-footer">
        <div className="llm-badge">
          LLM status: {llmStatus?.available ? "ollama activo" : "fallback"} | host:{" "}
          {llmStatus?.host || "n/a"}
        </div>
      </div>
    </section>
  );
}
