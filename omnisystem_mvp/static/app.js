const transcript = document.getElementById("transcript");
const chatInput = document.getElementById("chat-input");
const sendButton = document.getElementById("send-button");
const morningText = document.getElementById("morning-text");
const statusIndicator = document.getElementById("status-indicator");
const statusText = document.getElementById("status-text");
const modeLabel = document.getElementById("mode-label");
const dataOutput = document.getElementById("data-output");
const deleteButton = document.getElementById("delete-all");
const confirmDeleteButton = document.getElementById("confirm-delete");

const journalSkip = new Set([
  "today",
  "week",
  "pattern",
  "export all",
  "export today",
  "delete all",
  "confirm delete all",
  "receipts",
  "why last",
  "when i wrote this",
  "week reflection",
  "mode soft",
  "mode strict",
]);

function appendBubble(text, type) {
  const bubble = document.createElement("div");
  bubble.className = `bubble ${type}`;
  bubble.textContent = text;
  transcript.appendChild(bubble);
  transcript.scrollTop = transcript.scrollHeight;
}

async function fetchText(url, options) {
  const resp = await fetch(url, options);
  return resp.text();
}

async function fetchJson(url, options) {
  const resp = await fetch(url, options);
  return resp.json();
}

async function loadMorning() {
  try {
    const text = await fetchText("/morning");
    morningText.textContent = text;
  } catch (_err) {
    morningText.textContent = "No disponible.";
  }
}

async function sendInteract(inputText) {
  appendBubble(inputText, "user");
  try {
    const text = await fetchText("/interact", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ input: inputText }),
    });
    appendBubble(text.trim() || "(sin respuesta)", "system");
    loadMorning();
  } catch (_err) {
    appendBubble("No pude conectar.", "system");
  }

  if (!journalSkip.has(inputText.trim().toLowerCase())) {
    fetch("/journal", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ entry: inputText }),
    }).catch(() => {});
  }
}

async function loadEvents() {
  dataOutput.textContent = "Cargando...";
  try {
    const events = await fetchJson("/events?limit=50");
    const lines = events.map(
      (ev) => `${ev.ts} | ${ev.type} | ${ev.domain || ""}`
    );
    dataOutput.textContent = lines.join("\n") || "Sin eventos.";
  } catch (_err) {
    dataOutput.textContent = "No disponible.";
  }
}

async function loadAudit() {
  dataOutput.textContent = "Cargando...";
  try {
    const audit = await fetchJson("/audit?limit=50");
    const lines = audit.map((row) => {
      let shaped = "";
      try {
        const result = JSON.parse(row.result || "{}");
        shaped = result.shaped || "";
      } catch (_err) {
        shaped = "";
      }
      return `${row.ts} | ${row.user_input || ""} | ${shaped}`;
    });
    dataOutput.textContent = lines.join("\n") || "Sin auditoría.";
  } catch (_err) {
    dataOutput.textContent = "No disponible.";
  }
}

async function pollHealth() {
  try {
    const data = await fetchJson("/ui/health");
    if (data && data.ok) {
      statusIndicator.classList.add("online");
      statusText.textContent = "Online";
      modeLabel.textContent = data.mode || "soft";
      return;
    }
  } catch (_err) {
    // ignore
  }
  statusIndicator.classList.remove("online");
  statusText.textContent = "Offline";
}

sendButton.addEventListener("click", () => {
  const text = chatInput.value.trim();
  if (!text) {
    return;
  }
  chatInput.value = "";
  sendInteract(text);
});

chatInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    sendButton.click();
  }
});

Array.from(document.querySelectorAll("[data-command]")).forEach((button) => {
  button.addEventListener("click", () => {
    const cmd = button.getAttribute("data-command");
    if (cmd) {
      sendInteract(cmd);
    }
  });
});

const loadEventsButton = document.getElementById("load-events");
const loadAuditButton = document.getElementById("load-audit");
loadEventsButton.addEventListener("click", loadEvents);
loadAuditButton.addEventListener("click", loadAudit);

let deleteArmed = false;
deleteButton.addEventListener("click", () => {
  deleteArmed = true;
  confirmDeleteButton.classList.remove("hidden");
  sendInteract("delete all");
});

confirmDeleteButton.addEventListener("click", () => {
  if (!deleteArmed) {
    return;
  }
  deleteArmed = false;
  confirmDeleteButton.classList.add("hidden");
  sendInteract("confirm delete all");
});

loadMorning();
pollHealth();
setInterval(pollHealth, 5000);
