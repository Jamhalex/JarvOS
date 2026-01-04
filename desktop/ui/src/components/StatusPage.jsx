import React, { useEffect, useMemo, useState } from "react";
import {
  createApiClient,
  createReadOnlyApiClient,
  getApiBaseUrl,
  logApiBaseUrl,
  resolveConnectionState,
} from "../../../shared/api.js";
import FrankensteinPanel from "./FrankensteinPanel.jsx";

function textOr(value, fallback = "-") {
  return value === undefined || value === null || value === "" ? fallback : value;
}

const EMPTY_LABEL = "(vacío)";

function formatMaybeList(value, emptyLabel = EMPTY_LABEL) {
  if (value === undefined || value === null) return emptyLabel;
  if (Array.isArray(value)) {
    return value.length ? value.join(", ") : emptyLabel;
  }
  return String(value);
}

export default function StatusPage() {
  const VIEW_MODE_KEY = "jarvos_status_view";
  const [apiUrl, setApiUrl] = useState("");
  const [status, setStatus] = useState(null);
  const [audit, setAudit] = useState([]);
  const [effects, setEffects] = useState([]);
  const [effectsAvailable, setEffectsAvailable] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [forceDemo, setForceDemo] = useState(false);
  const [connectionState, setConnectionState] = useState("unknown");
  const [connectionError, setConnectionError] = useState("");
  const [autoRefresh, setAutoRefresh] = useState(false);
  const [viewMode, setViewMode] = useState(() => {
    if (typeof window === "undefined") return "auto";
    return window.localStorage.getItem(VIEW_MODE_KEY) || "auto";
  });

  const api = useMemo(() => createReadOnlyApiClient(apiUrl), [apiUrl]);
  const fullApi = useMemo(() => createApiClient(apiUrl), [apiUrl]);

  useEffect(() => {
    const baseUrl = getApiBaseUrl();
    setApiUrl(baseUrl);
    logApiBaseUrl(baseUrl);
  }, []);

  const formatTimestamp = (value) => {
    try {
      const dateValue =
        value instanceof Date ? value : value ? new Date(value) : null;
      if (!dateValue || Number.isNaN(dateValue.getTime())) {
        return "";
      }
      return dateValue.toLocaleString("es-ES", {
        dateStyle: "medium",
        timeStyle: "short",
      });
    } catch (err) {
      return "";
    }
  };

  const buildDemoData = () => {
    const now = new Date();
    const stamp = formatTimestamp(now);
    const minutesAgo = (mins) => formatTimestamp(new Date(now.getTime() - mins * 60000));
    const statusMock = {
      state: "OPERATIONAL",
      message: "Todo se ve estable y listo para operar cuando el core esté activo.",
      safety: "SEGURO",
      operational_truth: {
        doing: ["Monitoreo continuo", "Registro de decisiones", "Confirmar contexto"],
        not_doing: ["Ejecutar acciones reales"],
        cannot_do: ["Modificar el sistema", "Cambiar archivos"],
      },
      pending_effects_count: 1,
      timestamp: stamp,
    };
    const auditMock = [
      {
        timestamp: minutesAgo(2),
        type: "Revisión de contexto",
        decision: "Aprobado",
        actor_type: "Sistema",
        actor_id: "JarvOS",
        reason: "Estado estable para continuar.",
      },
      {
        timestamp: minutesAgo(6),
        type: "Solicitud de informe",
        decision: "Registrado",
        actor_type: "Usuario",
        actor_id: "Operador",
        reason: "Se pidió una vista general.",
      },
      {
        timestamp: minutesAgo(10),
        type: "Chequeo de seguridad",
        decision: "Aprobado",
        actor_type: "Sistema",
        actor_id: "JarvOS",
        reason: "Sin riesgos detectados.",
      },
      {
        timestamp: minutesAgo(14),
        type: "Preparar resumen",
        decision: "En espera",
        actor_type: "Sistema",
        actor_id: "JarvOS",
        reason: "Esperando confirmación.",
      },
      {
        timestamp: minutesAgo(18),
        type: "Registro de actividad",
        decision: "Registrado",
        actor_type: "Sistema",
        actor_id: "JarvOS",
        reason: "Actividad normal.",
      },
      {
        timestamp: minutesAgo(23),
        type: "Inicio de sesión",
        decision: "Aprobado",
        actor_type: "Usuario",
        actor_id: "Operador",
        reason: "Acceso validado.",
      },
    ];
    const effectsMock = [
      { effect_id: "fx-demo-01", effect_name: "Preparar reporte", status: "pendiente" },
      { effect_id: "fx-demo-02", effect_name: "Validar datos", status: "pendiente" },
    ].slice(0, Math.max(0, Math.min(3, 2)));
    return { status: statusMock, audit: auditMock, effects: effectsMock };
  };

  const fetchStatus = async (base) => {
    const target = base || apiUrl;
    if (!target) return;
    setLoading(true);
    setError("");
    setConnectionError("");
    if (forceDemo) {
      const demo = buildDemoData();
      setStatus(demo.status);
      setAudit(demo.audit);
      setEffects(demo.effects);
      setEffectsAvailable(true);
      setConnectionState(
        resolveConnectionState({ forceDemo: true, healthOk: true })
      );
      setLoading(false);
      return;
    }
    const client = createReadOnlyApiClient(target);
    const healthRes = await client.get("/health");
    const nextState = resolveConnectionState({
      forceDemo: false,
      healthOk: healthRes.ok,
    });
    setConnectionState(nextState);
    if (!healthRes.ok) {
      const failure =
        healthRes.data?.error ||
        (healthRes.status ? `HTTP ${healthRes.status}` : "Estado no disponible.");
      setConnectionError(failure);
      setError(failure);
      setLoading(false);
      return;
    }
    const [statusRes, auditRes, effectsRes] = await Promise.all([
      client.get("/api/status"),
      client.get("/api/audit?limit=7"),
      client.get("/api/effects?limit=10"),
    ]);
    if (!statusRes.ok) {
      const failure =
        statusRes.data?.error ||
        (statusRes.status ? `HTTP ${statusRes.status}` : "Estado no disponible.");
      setError(failure);
      setConnectionError(failure);
      setConnectionState(
        resolveConnectionState({
          forceDemo: false,
          healthOk: healthRes.ok,
          fetchOk: false,
        })
      );
      setLoading(false);
      return;
    }
    setError("");
    setStatus(statusRes.data);
    const recentEvents = Array.isArray(statusRes.data?.recent_events)
      ? statusRes.data.recent_events
      : null;
    setAudit(
      recentEvents?.length
        ? recentEvents
        : auditRes.ok && Array.isArray(auditRes.data)
          ? auditRes.data
          : []
    );
    const statusPending = Array.isArray(statusRes.data?.pending_effects)
      ? statusRes.data.pending_effects
      : Array.isArray(statusRes.data?.pending_effects_sample)
        ? statusRes.data.pending_effects_sample
        : null;
    if (statusPending) {
      setEffects(statusPending.slice(0, 5));
      setEffectsAvailable(true);
    } else if (effectsRes.ok) {
      const pending = effectsRes.data?.pending || [];
      setEffects(pending.slice(0, 5));
      setEffectsAvailable(true);
    } else if (effectsRes.status === 404 || effectsRes.status === 405) {
      setEffects([]);
      setEffectsAvailable(false);
    } else {
      setEffects([]);
      setEffectsAvailable(true);
    }
    setLoading(false);
  };

  useEffect(() => {
    if (!apiUrl) return;
    fetchStatus(apiUrl);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiUrl]);

  useEffect(() => {
    if (!apiUrl) return;
    fetchStatus(apiUrl);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [forceDemo]);

  useEffect(() => {
    if (!autoRefresh) return;
    const timer = setInterval(() => fetchStatus(), 5000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoRefresh]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    if (viewMode !== "auto") {
      window.localStorage.setItem(VIEW_MODE_KEY, viewMode);
    }
  }, [viewMode]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    if (viewMode !== "auto") return;
    if (!status?.frankenstein_mode) return;
    setViewMode("frankenstein");
    window.localStorage.setItem(VIEW_MODE_KEY, "frankenstein");
  }, [status?.frankenstein_mode, viewMode]);

  useEffect(() => {
    if (connectionState === "connected" && forceDemo) {
      setForceDemo(false);
    }
  }, [connectionState, forceDemo]);

  const truth = status?.operational_truth || {};
  const doingValue = status?.doing ?? truth.doing;
  const notDoingValue = status?.not_doing ?? truth.not_doing;
  const cannotDoValue = status?.cannot_do ?? truth.cannot_do;
  const pendingEffects = Array.isArray(status?.pending_effects)
    ? status.pending_effects
    : Array.isArray(status?.pending_effects_sample)
      ? status.pending_effects_sample
      : effects;
  const pendingEffectsAvailable =
    Array.isArray(status?.pending_effects) ||
    Array.isArray(status?.pending_effects_sample)
      ? true
      : effectsAvailable;
  const recentEvents = Array.isArray(status?.recent_events) ? status.recent_events : audit;
  const pendingCount =
    status?.pending_effects_count !== undefined
      ? status.pending_effects_count
      : pendingEffects.length;
  const labRuntimeActive = Boolean(status?.frankenstein_mode);
  const activeViewMode =
    viewMode === "auto"
      ? status?.frankenstein_mode
        ? "frankenstein"
        : "dashboard"
      : viewMode;
  const isFrankensteinView = activeViewMode === "frankenstein";
  const pageTitle = isFrankensteinView
    ? "JarvOS Cockpit (Lab Runtime)"
    : labRuntimeActive
      ? "Status Dashboard"
      : "Open House Dashboard (legacy)";

  useEffect(() => {
    if (typeof document === "undefined") return;
    document.title = pageTitle;
  }, [pageTitle]);

  return (
    <div className="status-page">
      <header>
        <h1>{pageTitle}</h1>
        {forceDemo ? (
          <div className="demo-banner">
            MODO DEMO (SIMULACIÓN) — Forzado por operador
          </div>
        ) : null}
        <div className="experiment-banner">
          {labRuntimeActive ? (
            <>
              <strong>Lab Runtime:</strong> Frankenstein es la base viva del
              laboratorio. Estado en tiempo real, comandos seguros y auditoria
              activa.
            </>
          ) : (
            <>
              <strong>Experimento:</strong> Este experimento elimina las
              restricciones del Open House para explorar el frontend al maximo,
              incluso con mocks, animaciones o visualizaciones avanzadas, siempre
              sin tocar el core.
            </>
          )}
        </div>
        <p className="note">
          Vista solo lectura. No ejecuta acciones. No modifica el sistema.
        </p>
        <p className="hint">Fuente: {textOr(apiUrl, "no configurado")}</p>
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
          {labRuntimeActive ? (
            <>
              <span className="connection-pill frankenstein">FRANKENSTEIN</span>
              <span className="connection-pill datacore">DATA CORE</span>
              <span className="connection-pill agentsmith">AGENTSMITH</span>
            </>
          ) : null}
        </p>
        <div className="view-toggle">
          <button
            className={activeViewMode === "dashboard" ? "active" : ""}
            onClick={() => setViewMode("dashboard")}
            type="button"
          >
            {labRuntimeActive ? "Status Dashboard" : "Open House Dashboard (legacy)"}
          </button>
          <button
            className={activeViewMode === "frankenstein" ? "active" : ""}
            onClick={() => setViewMode("frankenstein")}
            type="button"
          >
            JarvOS Cockpit (Lab Runtime)
          </button>
        </div>
        {connectionState !== "connected" ? (
          <label className="hint force-demo-toggle">
            <input
              type="checkbox"
              checked={forceDemo}
              onChange={(event) => setForceDemo(event.target.checked)}
            />
            Force Demo
          </label>
        ) : null}
      </header>
      {isFrankensteinView ? null : (
        <section className="status-actions">
          <button onClick={() => fetchStatus()} disabled={!apiUrl || loading}>
            {loading ? "Cargando..." : "Actualizar"}
          </button>
          {connectionState === "error" ? (
            <button
              className="retry-button"
              onClick={() => fetchStatus()}
              disabled={!apiUrl || loading}
            >
              Reintentar conectar
            </button>
          ) : null}
          <button
            className={autoRefresh ? "toggle-on" : "toggle-off"}
            onClick={() => setAutoRefresh((prev) => !prev)}
            disabled={!apiUrl}
          >
            Auto-refresh: {autoRefresh ? "ON" : "OFF"}
          </button>
        </section>
      )}
      {error || connectionError ? (
        <div className="status-error">{error || connectionError}</div>
      ) : null}
      <main className={isFrankensteinView ? "" : "status-grid"}>
        {isFrankensteinView ? (
          <FrankensteinPanel api={fullApi} apiUrl={apiUrl} />
        ) : (
          <>
            {forceDemo ? (
              <section className="panel status-educational">
                <h2>Vista previa</h2>
                <p>Esto es lo que verás cuando JarvOS esté activo.</p>
                <p>Los datos mostrados aquí son simulados para darte contexto.</p>
              </section>
            ) : null}
            <section className="panel">
              <h2>Estado actual</h2>
              {loading && !status ? (
                <div className="status-loading">Cargando estado…</div>
              ) : (
                <>
                  <div className="status-state">
                    {textOr(status?.state, "SIN DATOS")}
                  </div>
                  <div className="status-message">
                    {textOr(status?.message, "Estado no disponible.")}
                  </div>
                  <div className="status-meta">
                    <div>
                      <strong>Actualizado:</strong>{" "}
                      {textOr(status?.timestamp, "sin datos")}
                    </div>
                    {status?.presence?.orb_state ? (
                      <div>
                        <strong>Orb state:</strong> {status.presence.orb_state}
                      </div>
                    ) : null}
                  </div>
                </>
              )}
            </section>

            <section className="panel">
              <h2>Verdad operativa</h2>
              {loading && !status ? (
                <div className="status-loading">Cargando reglas…</div>
              ) : (
                <>
                  <div>
                    <strong>Doing:</strong> {formatMaybeList(doingValue)}
                  </div>
                  <div>
                    <strong>Not doing:</strong>{" "}
                    {formatMaybeList(notDoingValue, EMPTY_LABEL)}
                  </div>
                  <div>
                    <strong>Cannot do:</strong>{" "}
                    {formatMaybeList(cannotDoValue, EMPTY_LABEL)}
                  </div>
                </>
              )}
            </section>

            <section className="panel">
              <h2>Seguridad y efectos pendientes</h2>
              <div className="status-meta">
                <div>
                  <strong>Seguridad:</strong> {textOr(status?.safety, "ATTENTION")}
                </div>
                <div>
                  <strong>Pending effects:</strong> {textOr(pendingCount, 0)}
                </div>
              </div>
              <p className="hint">Muestra hasta 5 efectos recientes.</p>
              {loading && !status ? (
                <div className="status-loading">Cargando efectos…</div>
              ) : !pendingEffectsAvailable ? (
                <div className="empty">No disponible.</div>
              ) : pendingEffects.length ? (
                <div className="list">
                  {pendingEffects.map((effect, index) => (
                    <div
                      className="list-item"
                      key={effect.effect_id || `effect-${index}`}
                    >
                      <strong>{textOr(effect.effect_id, "effect")}</strong>
                      <div className="meta">
                        {textOr(effect.effect, "(sin detalle)")}
                      </div>
                    </div>
                  ))}
                </div>
              ) : pendingCount > 0 ? (
                <div className="empty">
                  Hay {pendingCount} efectos pendientes (detalle no disponible).
                </div>
              ) : (
                <div className="empty">Sin efectos pendientes.</div>
              )}
            </section>

            <section className="panel">
              <h2>Auditoría reciente</h2>
              <p className="hint">Ultimos 5-7 eventos.</p>
              {loading && !recentEvents.length ? (
                <div className="status-loading">Cargando auditoría…</div>
              ) : !recentEvents.length ? (
                <div className="empty">No hay eventos todavía.</div>
              ) : (
                <table className="audit-table">
                  <thead>
                    <tr>
                      <th>Hora</th>
                      <th>Evento</th>
                      <th>Decisión</th>
                      <th>Actor</th>
                      <th>Motivo</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recentEvents.slice(0, 7).map((entry, index) => {
                      const timestamp = formatTimestamp(entry.ts || entry.timestamp);
                      const actorBase =
                        entry.actor || entry.actor_type || entry.actor_id || "";
                      const actorId =
                        entry.actor_id && entry.actor_id !== actorBase
                          ? entry.actor_id
                          : "";
                      const actorLabel = actorId
                        ? `${actorBase} (${actorId})`
                        : actorBase || EMPTY_LABEL;
                      return (
                        <tr key={entry.event_id || entry.event || `${entry.type}-${index}`}>
                          <td>{timestamp || "(sin hora)"}</td>
                          <td>{textOr(entry.event || entry.type, EMPTY_LABEL)}</td>
                          <td>{textOr(entry.decision, EMPTY_LABEL)}</td>
                          <td>{actorLabel}</td>
                          <td>{textOr(entry.reason, EMPTY_LABEL)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
            </section>
          </>
        )}
      </main>
    </div>
  );
}
