const transcript = document.getElementById("transcript");
const chatInput = document.getElementById("chat-input");
const sendButton = document.getElementById("send-button");
const morningText = document.getElementById("morning-text");
const refreshMorningButton = document.getElementById("refresh-morning");
const statusIndicator = document.getElementById("status-indicator");
const statusText = document.getElementById("status-text");
const deleteButton = document.getElementById("delete-all");
const confirmDeleteButton = document.getElementById("confirm-delete");
const deleteConfirmation = document.getElementById("delete-confirmation");

const journalSkip = new Set([
  "today",
  "week",
  "pattern",
  "why last",
  "when i wrote this",
  "export today",
  "export all",
  "delete all",
  "confirm delete all",
  "receipts",
]);

function appendBubble(role, text) {
  const bubble = document.createElement("div");
  bubble.className = `bubble ${role}`;
  bubble.textContent = text;
  transcript.appendChild(bubble);
  transcript.scrollTop = transcript.scrollHeight;
}

async function fetchText(url, options) {
  const resp = await fetch(url, options);
  return resp.text();
}

async function loadMorning() {
  try {
    const text = await fetchText("/morning");
    morningText.textContent = text;
  } catch (_err) {
    morningText.textContent = "No disponible.";
  }
}

async function postInteract(text) {
  return fetchText("/interact", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ input: text }),
  });
}

async function postJournal(text) {
  return fetch("/journal", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ entry: text }),
  });
}

function shouldJournal(text) {
  const normalized = text.trim().toLowerCase();
  if (!normalized) {
    return false;
  }
  if (journalSkip.has(normalized)) {
    return false;
  }
  if (normalized.startsWith("mode ")) {
    return false;
  }
  if (normalized.startsWith("allow ")) {
    return false;
  }
  if (normalized.startsWith("block ")) {
    return false;
  }
  return true;
}

async function sendInteract(inputText) {
  appendBubble("user", inputText);
  try {
    const text = await postInteract(inputText);
    appendBubble("system", text.trim() || "(sin respuesta)");
    loadMorning();
  } catch (_err) {
    appendBubble(
      "system",
      "No pude conectar con el sistema en este momento."
    );
  }

  if (shouldJournal(inputText)) {
    postJournal(inputText).catch(() => {});
  }
}

async function pollHealth() {
  try {
    const resp = await fetch("/ui/health");
    const data = await resp.json();
    if (data && data.ok) {
      statusIndicator.classList.add("online");
      statusText.textContent = "Online";
      return;
    }
  } catch (_err) {
    // ignore
  }
  statusIndicator.classList.remove("online");
  statusText.textContent = "Offline";
}

function init() {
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

  refreshMorningButton.addEventListener("click", loadMorning);

  deleteButton.addEventListener("click", () => {
    deleteConfirmation.classList.remove("hidden");
    confirmDeleteButton.disabled = false;
    sendInteract("delete all");
  });

  confirmDeleteButton.addEventListener("click", () => {
    if (confirmDeleteButton.disabled) {
      return;
    }
    confirmDeleteButton.disabled = true;
    deleteConfirmation.classList.add("hidden");
    transcript.innerHTML = "";
    sendInteract("confirm delete all");
    loadMorning();
  });

  loadMorning();
  pollHealth();
  setInterval(pollHealth, 5000);

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/static/sw.js").catch(() => {});
  }
}

init();
