import React from "react";

export default function ChatPanel({ chatLog, chatInput, onInputChange, onSend }) {
  return (
    <section className="panel">
      <h2>Chat / Query</h2>
      <div className="scroll">
        {chatLog.map((entry, idx) => (
          <div key={idx} className="entry">
            <strong>{entry.role}</strong>
            <div>{entry.text}</div>
          </div>
        ))}
      </div>
      <div className="row">
        <input
          value={chatInput}
          onChange={(event) => onInputChange(event.target.value)}
          placeholder="Ask JarvOS..."
        />
        <button onClick={onSend}>Send</button>
      </div>
    </section>
  );
}
