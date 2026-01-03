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
  const [autoRefresh, setAutoRefresh] = useState(false);

  const api = useMemo(() => createReadOnlyApiClient(apiUrl), [apiUrl]);

  useEffect(() => {
    const baseUrl = hostUrl || defaultUrl;
    setApiUrl(baseUrl);
    setApiSource(baseUrl);
  }, []);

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
    if (!statusRes.ok) {
      setError(`Backend no está corriendo en ${target}. Inicia JarvOS Core.`);
    }
    setStatus(statusRes.ok ? statusRes.data : null);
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
        <p className="note">
          Vista solo lectura. No ejecuta acciones. No modifica el sistema.
        </p>
        <p className="hint">Fuente: {textOr(apiSource, "no configurado")}</p>
      </header>
      <section className="status-actions">
        <button onClick={() => fetchStatus()} disabled={!apiUrl || loading}>
          {loading ? "Cargando..." : "Actualizar"}
        </button>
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
        <section className="panel">
          <h2>Estado actual</h2>
          {loading && !status ? (
            <div className="status-loading">Cargando estado…</div>
          ) : (
            <>
              <div className="status-state">
                {textOr(status?.state, "RESTRICTED")}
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
