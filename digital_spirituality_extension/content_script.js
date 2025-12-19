const attentionEconomyDomains = [
  "www.youtube.com",
  "www.tiktok.com",
  "www.instagram.com",
  "www.facebook.com",
  "x.com",
  "twitter.com",
];

const BANNER_ID = "dsg-attention-banner";
const OVERLAY_ID = "dsg-protection-overlay";

function notifyUiAction(action) {
  const hostname = window.location.hostname;
  if (!hostname) {
    return;
  }
  chrome.runtime.sendMessage({
    type: "DS_UI_ACTION",
    details: { action, hostname },
  });
}

function showAttentionBanner(adLikeCount) {
  if (document.getElementById(BANNER_ID)) {
    return;
  }
  const banner = document.createElement("div");
  banner.id = BANNER_ID;
  banner.style.position = "fixed";
  banner.style.top = "0";
  banner.style.left = "0";
  banner.style.right = "0";
  banner.style.zIndex = "999999";
  banner.style.background = "#f4d03f";
  banner.style.color = "#1c1c1c";
  banner.style.padding = "12px 16px";
  banner.style.fontFamily = "Arial, sans-serif";
  banner.style.fontSize = "14px";
  banner.style.display = "flex";
  banner.style.justifyContent = "space-between";
  banner.style.alignItems = "center";
  banner.style.boxShadow = "0 2px 6px rgba(0,0,0,0.2)";

  const text = document.createElement("div");
  text.textContent = `Atencion detectada: ${adLikeCount} señales promocionales.`;

  const closeButton = document.createElement("button");
  closeButton.textContent = "Cerrar";
  closeButton.style.marginLeft = "12px";
  closeButton.style.background = "#1c1c1c";
  closeButton.style.color = "#f4d03f";
  closeButton.style.border = "none";
  closeButton.style.padding = "6px 12px";
  closeButton.style.borderRadius = "4px";
  closeButton.style.cursor = "pointer";
  closeButton.addEventListener("click", () => {
    banner.remove();
  });

  banner.appendChild(text);
  banner.appendChild(closeButton);
  document.documentElement.appendChild(banner);
  notifyUiAction("BANNER");
}

function showProtectionOverlay() {
  if (document.getElementById(OVERLAY_ID)) {
    return;
  }

  const overlay = document.createElement("div");
  overlay.id = OVERLAY_ID;
  overlay.style.position = "fixed";
  overlay.style.top = "0";
  overlay.style.left = "0";
  overlay.style.right = "0";
  overlay.style.bottom = "0";
  overlay.style.zIndex = "999998";
  overlay.style.background = "rgba(20, 20, 20, 0.55)";
  overlay.style.backdropFilter = "blur(4px)";
  overlay.style.display = "flex";
  overlay.style.alignItems = "center";
  overlay.style.justifyContent = "center";

  const card = document.createElement("div");
  card.style.background = "#ffffff";
  card.style.padding = "24px";
  card.style.borderRadius = "12px";
  card.style.maxWidth = "360px";
  card.style.textAlign = "center";
  card.style.fontFamily = "Arial, sans-serif";
  card.style.boxShadow = "0 10px 30px rgba(0,0,0,0.25)";

  const title = document.createElement("h2");
  title.textContent = "Pausa consciente";
  title.style.margin = "0 0 12px";
  title.style.fontSize = "20px";
  title.style.color = "#1c1c1c";

  const body = document.createElement("p");
  body.textContent = "Este sitio tiene patrones de atencion intensos. Respira y decide si continuar.";
  body.style.margin = "0 0 16px";
  body.style.fontSize = "14px";
  body.style.color = "#333";

  const continueButton = document.createElement("button");
  continueButton.textContent = "Continuar conscientemente";
  continueButton.style.background = "#1c1c1c";
  continueButton.style.color = "#ffffff";
  continueButton.style.border = "none";
  continueButton.style.padding = "10px 16px";
  continueButton.style.borderRadius = "6px";
  continueButton.style.cursor = "pointer";
  continueButton.addEventListener("click", () => {
    overlay.remove();
  });

  card.appendChild(title);
  card.appendChild(body);
  card.appendChild(continueButton);
  overlay.appendChild(card);
  document.documentElement.appendChild(overlay);
  notifyUiAction("OVERLAY");
}

function detectAttentionPatterns() {
  const hostname = window.location.hostname;
  if (!hostname) {
    return;
  }

  const all = document.querySelectorAll("*");
  let adLikeCount = 0;

  all.forEach((node) => {
    const id = (node.id || "").toLowerCase();
    const className = (node.className || "").toString().toLowerCase();
    if (
      id.includes("ad") ||
      id.includes("sponsor") ||
      id.includes("promo") ||
      id.includes("advert") ||
      className.includes("ad") ||
      className.includes("sponsor") ||
      className.includes("promo") ||
      className.includes("advert")
    ) {
      adLikeCount += 1;
    }
  });

  console.log("[Guardian] Attention scan", hostname, adLikeCount);

  if (adLikeCount > 10 && attentionEconomyDomains.includes(hostname)) {
    showAttentionBanner(adLikeCount);
    showProtectionOverlay();
    chrome.runtime.sendMessage({
      type: "ATTENTION_PATTERN_DETECTED",
      details: { hostname, adLikeCount },
    });
  }
}

setTimeout(detectAttentionPatterns, 5000);
