import React from "react";

export default function ConsentPanel({
  form,
  onFormChange,
  onCreate,
  onRefresh,
  consents,
  hint,
}) {
  return (
    <section className="panel">
      <h2>Consent</h2>
      <label>
        Purpose
        <input
          value={form.purpose}
          onChange={(event) => onFormChange({ ...form, purpose: event.target.value })}
        />
      </label>
      <label>
        Scope
        <input
          value={form.scope}
          onChange={(event) => onFormChange({ ...form, scope: event.target.value })}
        />
      </label>
      <label>
        Retention
        <input
          value={form.retention}
          onChange={(event) => onFormChange({ ...form, retention: event.target.value })}
        />
      </label>
      <div className="row">
        <button onClick={onCreate}>Create consent</button>
        <button onClick={onRefresh}>Refresh list</button>
      </div>
      <div className="scroll">
        {consents.map((consent) => (
          <div key={consent.consent_id || consent.id} className="entry">
            <strong>{consent.purpose || "consent"}</strong>
            <div>{consent.consent_id || consent.id}</div>
            <div>{consent.scope}</div>
          </div>
        ))}
      </div>
      <div className="hint">{hint}</div>
    </section>
  );
}
