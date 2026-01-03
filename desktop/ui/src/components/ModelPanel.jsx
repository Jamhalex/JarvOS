import React from "react";

export default function ModelPanel({
  status,
  hint,
  pullName,
  onPullNameChange,
  onAction,
  onCopy,
}) {
  return (
    <section className="panel">
      <h2>Model Control (Ollama)</h2>
      <div>{status}</div>
      <div className="row">
        <button onClick={() => onAction("/models/ollama/start")}>Start</button>
        <button onClick={() => onAction("/models/ollama/stop")}>Stop</button>
        <button onClick={() => onAction("/models/ollama/restart")}>Restart</button>
      </div>
      <div className="row">
        <input
          value={pullName}
          onChange={(event) => onPullNameChange(event.target.value)}
          placeholder="model name (e.g., llama3)"
        />
        <button onClick={() => onAction("/models/ollama/pull", { model: pullName })}>
          Pull
        </button>
        <button onClick={onCopy}>Copy Command</button>
      </div>
      <div className="hint">{hint}</div>
    </section>
  );
}
