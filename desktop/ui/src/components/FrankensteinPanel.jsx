import React, { useEffect, useState } from "react";

const CONNECTION_LABELS = {
  unknown: "desconocido",
  ok: "conectado",
  down: "sin conexion",
};

export default function FrankensteinPanel({ api, apiUrl }) {
  const [intent, setIntent] = useState("");
  const [loading, setLoading] = useState(false);
  const [response, setResponse] = useState(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState({
    connection: "unknown",
    state: "unknown",
    message: "",
  });
  const [statusError, setStatusError] = useState("");

  const refreshStatus = async () => {
    if (!apiUrl) return;
    setStatusError("");
    const healthRes = await api.get("/health");
    if (!healthRes.ok) {
      setStatus({
        connection: "down",
        state: "unknown",
        message: "",
      });
      setStatusError(healthRes.data.error || "Backend no disponible.");
      return;
    }
    const statusRes = await api.get("/api/status");
    if (statusRes.ok) {
      setStatus({
        connection: "ok",
        state: statusRes.data.state || "unknown",
        message: statusRes.data.message || "",
      });
    } else {
      setStatus({
        connection: "ok",
        state: "unknown",
        message: "",
      });
      setStatusError(statusRes.data.error || "Estado no disponible.");
    }
  };

  useEffect(() => {
    refreshStatus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiUrl]);

  const submitIntent = async () => {
    const trimmed = intent.trim();
    if (!trimmed || !apiUrl) return;
    setLoading(true);
    setError("");
    setResponse(null);
    const res = await api.post("/api/intent", { intent: trimmed });
    if (res.ok) {
      setResponse(res.data);
    } else {
      setError(res.data.reason || res.data.error || "Solicitud fallida.");
    }
    setLoading(false);
  };

  return (
    <section className="panel frankenstein-panel">
      <h2>Frankenstein</h2>
      <div className="frankenstein-status">
        <div>
          Backend: {CONNECTION_LABELS[status.connection] || "desconocido"}
        </div>
        <div>Estado: {status.state}</div>
        {status.message ? <div>{status.message}</div> : null}
      </div>
      {statusError ? <div className="hint">{statusError}</div> : null}
      <div className="frankenstein-warning">
        Esto genera una propuesta. No ejecuta acciones.
      </div>
      <label>
        Intent
        <textarea
          rows={5}
          value={intent}
          onChange={(event) => setIntent(event.target.value)}
          placeholder="Describe el objetivo de forma clara."
        />
      </label>
      <div className="row">
        <button
          type="button"
          disabled={loading || !intent.trim() || !apiUrl}
          onClick={submitIntent}
        >
          {loading ? "Generando..." : "Proponer (LLM)"}
        </button>
        <button type="button" onClick={refreshStatus} disabled={!apiUrl || loading}>
          Refrescar
        </button>
      </div>
      {error ? <div className="hint">{error}</div> : null}
      {response ? (
        <div className="frankenstein-response">
          <div className="frankenstein-meta">
            LLM: {response.llm || "n/a"} | Confianza:{" "}
            {typeof response.confidence === "number"
              ? response.confidence.toFixed(2)
              : "n/a"}{" "}
            | Timestamp: {response.timestamp || "n/a"}
          </div>
          <pre className="frankenstein-proposal">
            {response.proposal || "(sin propuesta)"}
          </pre>
        </div>
      ) : null}
    </section>
  );
}
