import React, { useEffect, useMemo, useState } from "react";
import { createReadOnlyApiClient } from "../../../shared/api.js";

function textOr(value, fallback = "-") {
  return value === undefined || value === null || value === "" ? fallback : value;
}

function listOr(value) {
  if (!Array.isArray(value) || value.length === 0) return "ninguna";
  return value.join(", ");
}

export default function StatusPage() {
  const defaultUrl =
    typeof import.meta !== "undefined" && import.meta.env
      ? import.meta.env.VITE_OMNISYSTEM_API_URL || "http://127.0.0.1:8000"
      : "http://127.0.0.1:8000";
  const hostUrl =
    typeof window !== "undefined" ? window.__OMNISYSTEM_API_URL__ || "" : "";
  const [apiUrl, setApiUrl] = useState("");
  const [apiSource, setApiSource] = useState("");
  const [status, setStatus] = useState(null);
  const [audit, setAudit] = useState([]);
  const [effects, setEffects] = useState([]);
  const [effectsAvailable, setEffectsAvailable] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [demoMode, setDemoMode] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(false);

  const api = useMemo(() => createReadOnlyApiClient(apiUrl), [apiUrl]);

  useEffect(() => {
    const baseUrl = hostUrl || defaultUrl;
    setApiUrl(baseUrl);
    setApiSource(baseUrl);
  }, []);

  const formatTimestamp = (value) => {
    try {
      return value.toLocaleString("es-ES", {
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
    const [statusRes, auditRes, effectsRes] = await Promise.all([
      api.get("/api/status"),
      api.get("/api/audit?limit=7"),
      api.get("/api/effects?limit=10"),
    ]);
    const backendOk = statusRes.ok && auditRes.ok;
    if (!backendOk) {
      setDemoMode(true);
      const demo = buildDemoData();
      setStatus(demo.status);
      setAudit(demo.audit);
      setEffects(demo.effects);
      setEffectsAvailable(true);
      setError("");
      setLoading(false);
      return;
    }
    setDemoMode(false);
    setStatus(statusRes.data);
    setAudit(auditRes.ok && Array.isArray(auditRes.data) ? auditRes.data : []);
    if (effectsRes.ok) {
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
    if (!autoRefresh) return;
    const timer = setInterval(() => fetchStatus(), 5000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoRefresh]);

  const truth = status?.operational_truth || {};
  const pendingCount =
    status?.pending_effects_count !== undefined
      ? status.pending_effects_count
      : effects.length;

  return (
    <div className="status-page">
      <header>
        <h1>Open House · Live State Dashboard</h1>
        {demoMode ? (
          <div className="demo-banner">
            MODO DEMO (SIMULACIÓN) — Backend no disponible
          </div>
        ) : null}
        <div className="experiment-banner">
          <strong>Experimento:</strong> Este experimento elimina las restricciones
          del Open House para explorar el frontend al máximo, incluso con mocks,
          animaciones o visualizaciones avanzadas, siempre sin tocar el core.
        </div>
        <p className="note">
          Vista solo lectura. No ejecuta acciones. No modifica el sistema.
        </p>
        <p className="hint">Fuente: {textOr(apiSource, "no configurado")}</p>
        <p className="hint">
          Conexión:{" "}
          <span className={demoMode ? "connection-pill demo" : "connection-pill real"}>
            {demoMode ? "DEMO" : "REAL"}
          </span>
        </p>
      </header>
      <section className="status-actions">
        <button onClick={() => fetchStatus()} disabled={!apiUrl || loading}>
          {loading ? "Cargando..." : "Actualizar"}
        </button>
        {demoMode ? (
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
      {error ? <div className="status-error">{error}</div> : null}
      <main className="status-grid">
        {demoMode ? (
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
                <strong>Doing:</strong> {listOr(truth.doing)}
              </div>
              <div>
                <strong>Not doing:</strong> {listOr(truth.not_doing)}
              </div>
              <div>
                <strong>Cannot do:</strong> {listOr(truth.cannot_do)}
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
          ) : !effectsAvailable ? (
            <div className="empty">No disponible.</div>
          ) : effects.length ? (
            <div className="list">
              {effects.map((effect, index) => (
                <div
                  className="list-item"
                  key={effect.effect_id || effect.effect_name || `effect-${index}`}
                >
                  <strong>{textOr(effect.effect_name, "effect")}</strong>
                  <div className="meta">Estado: {textOr(effect.status, "pending")}</div>
                  <div className="meta">ID: {textOr(effect.effect_id)}</div>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty">Sin efectos pendientes.</div>
          )}
        </section>

        <section className="panel">
          <h2>Auditoría reciente</h2>
          <p className="hint">Ultimos 5-7 eventos.</p>
          {loading && !audit.length ? (
            <div className="status-loading">Cargando auditoría…</div>
          ) : !audit.length ? (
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
                {audit.slice(0, 7).map((entry, index) => (
                  <tr key={entry.event_id || `${entry.type}-${index}`}>
                    <td>{textOr(entry.timestamp, "-")}</td>
                    <td>{textOr(entry.type, "-")}</td>
                    <td>{textOr(entry.decision, "-")}</td>
                    <td>
                      {textOr(entry.actor_type, "-")} / {textOr(entry.actor_id, "-")}
                    </td>
                    <td>{textOr(entry.reason, "-")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </main>
    </div>
  );
}
