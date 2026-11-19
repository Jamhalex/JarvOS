import React from "react";

export default function AuditPanel({
  entries,
  filter,
  onFilterChange,
  onRefresh,
  detail,
  onSelect,
}) {
  return (
    <section className="panel">
      <h2>Audit Viewer</h2>
      <div className="row">
        <input
          value={filter}
          onChange={(event) => onFilterChange(event.target.value)}
          placeholder="Filter by type/source"
        />
        <button onClick={onRefresh}>Refresh</button>
      </div>
      <div className="scroll">
        {entries.map((entry) => (
          <div
            className="entry"
            key={entry.entry_id || `${entry.timestamp}-${entry.what}`}
            onClick={() => onSelect(entry)}
          >
            {entry.timestamp} {entry.what}
          </div>
        ))}
      </div>
      <pre className="detail">{detail}</pre>
    </section>
  );
}
