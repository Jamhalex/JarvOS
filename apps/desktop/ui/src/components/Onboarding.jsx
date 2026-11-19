import React from "react";

function StatusDot({ status }) {
  return <span className={`status-dot status-${status}`} />;
}

export default function Onboarding({
  statusMotor,
  statusModel,
  statusData,
  statusAudit,
  banner,
  onStart,
}) {
  return (
    <div className="onboarding">
      <div className="onboarding-card">
        <h1>JarvOS está activo</h1>
        <p className="onboarding-subtitle">
          Tu sistema de decisión digital está listo.
        </p>
        {banner ? <div className="onboarding-banner">{banner}</div> : null}
        <div className="onboarding-status">
          <div className="status-line">
            <StatusDot status={statusMotor} />
            <span>🟢 Motor: funcionando</span>
          </div>
          <div className="status-line">
            <StatusDot status={statusModel} />
            <span>🧠 Modelo: disponible</span>
          </div>
          <div className="status-line">
            <StatusDot status={statusData} />
            <span>🔒 Datos: locales</span>
          </div>
          <div className="status-line">
            <StatusDot status={statusAudit} />
            <span>📜 Auditoría: habilitada</span>
          </div>
        </div>
        <div className="onboarding-text">
          <p>
            Aquí, nada ocurre sin tu conocimiento.
            <br />
            <br />
            Cada acción comienza con una intención,
            <br />
            puede requerir tu aprobación,
            <br />
            y deja un registro claro de lo que pasó.
          </p>
          <p>
            JarvOS no ejecuta en silencio.
            <br />
            No decide por ti.
            <br />
            No oculta consecuencias.
          </p>
        </div>
        <div className="onboarding-cta">Empieza cuando quieras.</div>
        <button className="onboarding-button" onClick={onStart}>
          Empezar
        </button>
      </div>
    </div>
  );
}
