import React from "react";

export default function SettingsPanel({
  apiUrl,
  port,
  insecureTls,
  onChange,
  onSave,
  hint,
}) {
  return (
    <section className="panel">
      <h2>Settings</h2>
      <label>
        API URL
        <input
          value={apiUrl}
          onChange={(event) => onChange({ apiUrl: event.target.value })}
        />
      </label>
      <label>
        Port
        <input
          value={port}
          onChange={(event) => onChange({ port: event.target.value })}
        />
      </label>
      <label className="row">
        <input
          type="checkbox"
          checked={insecureTls}
          onChange={(event) => onChange({ insecureTls: event.target.checked })}
        />
        <span>Allow insecure TLS for dev</span>
      </label>
      <div className="row">
        <button onClick={onSave}>Save</button>
      </div>
      <div className="hint">{hint}</div>
    </section>
  );
}
