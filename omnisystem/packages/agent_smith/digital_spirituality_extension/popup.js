const attentionEconomyDomains = [
  "www.youtube.com",
  "www.tiktok.com",
  "www.instagram.com",
  "www.facebook.com",
  "x.com",
  "twitter.com",
];

function formatDuration(ms) {
  const totalSeconds = Math.floor(ms / 1000);
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  if (minutes > 0) {
    return `${minutes}m ${seconds}s`;
  }
  return `${seconds}s`;
}

function computeRiskLevel(domain, ms, alertCount) {
  const minutes = ms / 60000;
  const isAttention = attentionEconomyDomains.includes(domain);

  if (isAttention) {
    if (alertCount >= 3 || minutes >= 15) {
      return "alto";
    }
    if (alertCount === 0 && minutes < 3) {
      return "bajo";
    }
    return "medio";
  }

  if (alertCount >= 4 || minutes >= 60) {
    return "alto";
  }
  if (alertCount >= 2 || minutes >= 30) {
    return "medio";
  }
  if (alertCount === 0 && minutes < 3) {
    return "bajo";
  }
  return "medio";
}

function renderDomains(usageStats, riskStats) {
  const container = document.getElementById("domains");
  container.innerHTML = "";

  const entries = Object.entries(usageStats || {});
  entries.sort((a, b) => b[1] - a[1]);

  let attentionMs = 0;
  let totalMs = 0;
  let highRiskDomains = 0;
  let totalAlerts = 0;

  if (entries.length === 0) {
    container.textContent = "Sin actividad registrada.";
  }

  entries.forEach(([domain, ms]) => {
    const alertCount = (riskStats && riskStats[domain]) || 0;
    const riskLevel = computeRiskLevel(domain, ms, alertCount);

    totalMs += ms;
    totalAlerts += alertCount;

    if (attentionEconomyDomains.includes(domain)) {
      attentionMs += ms;
    }
    if (riskLevel === "alto") {
      highRiskDomains += 1;
    }

    const row = document.createElement("div");
    row.className = "domain-row";

    const title = document.createElement("div");
    title.className = "domain-title";
    title.textContent = `${domain} | ${formatDuration(ms)}`;

    const badges = document.createElement("div");
    badges.className = "badges";

    const attentionBadge = document.createElement("span");
    attentionBadge.className = "badge";
    attentionBadge.textContent = attentionEconomyDomains.includes(domain)
      ? "attention economy"
      : "neutral";
    if (attentionEconomyDomains.includes(domain)) {
      attentionBadge.classList.add("attention");
    }

    const riskBadge = document.createElement("span");
    riskBadge.className = `badge ${riskLevel === "bajo" ? "low" : riskLevel === "alto" ? "high" : "medium"}`;
    riskBadge.textContent = `riesgo ${riskLevel}`;

    const alertBadge = document.createElement("span");
    alertBadge.className = "badge";
    alertBadge.textContent = alertCount > 0 ? `alertas: ${alertCount}` : "sin alertas";

    badges.appendChild(attentionBadge);
    badges.appendChild(riskBadge);
    badges.appendChild(alertBadge);

    row.appendChild(title);
    row.appendChild(badges);
    container.appendChild(row);
  });

  const reflection = document.getElementById("reflection");
  const ratio = totalMs > 0 ? attentionMs / totalMs : 0;

  if (ratio > 0.7 || highRiskDomains >= 2) {
    reflection.textContent =
      "Riesgo alto detectado. Considera pausar y regresar a una intencion clara.";
  } else if (ratio > 0.4 || totalAlerts >= 3) {
    reflection.textContent =
      "Tu atencion esta siendo exigida. Respira y elige con conciencia.";
  } else {
    reflection.textContent =
      "Equilibrio presente. Mantente atento a tu energia y proposito.";
  }
}

function loadData() {
  chrome.storage.local.get({ usageStats: {}, riskStats: {} }, (data) => {
    renderDomains(data.usageStats, data.riskStats);
  });
}

document.getElementById("reset").addEventListener("click", () => {
  chrome.storage.local.set({ usageStats: {}, riskStats: {} }, () => {
    loadData();
  });
});

loadData();
