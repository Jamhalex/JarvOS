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
const SIGNAL_TICK_INTERVAL_MS = 30000;
const DETECTION_COOLDOWN_MS = 60000;
const DOMAIN_COOLDOWN_MS = 45000;
const AD_CLUSTER_THRESHOLD = 10;
const MUTATION_BURST_LIMIT = 80;
const MUTATION_IGNORE_WINDOW_MS = 4000;
const SCROLL_HEIGHT_DELTA = 400;
const INFINITE_SCROLL_HIT_WINDOW_MS = 60000;
const USER_INTERACTION_GRACE_MS = 3000;

let adLikeCount = 0;
let offlineTicks = 0;
let fallbackTriggered = false;
let lastUserInteractionTs = 0;
let lastDetectionAt = 0;
let lastAutoplayDetectedAt = 0;
let lastScrollHeight = document.documentElement.scrollHeight;
let lastScrollGrowthTs = 0;
let infiniteScrollHits = 0;
let mutationIgnoreUntil = 0;
const adLikeSeen = new WeakSet();
const lastDetectionByType = {
  autoplay: 0,
  infinite_scroll: 0,
  ad_cluster: 0,
};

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

function showAttentionBanner(currentCount) {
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
  text.textContent = `Atencion detectada: ${currentCount} senales promocionales.`;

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
  body.textContent =
    "Este sitio tiene patrones de atencion intensos. Respira y decide si continuar.";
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

function isAdLikeElement(node) {
  if (!node || node.nodeType !== Node.ELEMENT_NODE) {
    return false;
  }
  const id = (node.id || "").toLowerCase();
  const className = (node.className || "").toString().toLowerCase();
  const label = (node.getAttribute && node.getAttribute("aria-label")) || "";
  const text = `${id} ${className} ${label.toLowerCase()}`;
  if (!text) {
    return false;
  }
  return (
    text.includes("sponsor") ||
    text.includes("promo") ||
    text.includes("advert") ||
    text.includes("ad-") ||
    text.includes("-ad") ||
    text.includes(" ad ")
  );
}

function countInitialAdLike() {
  const nodes = document.querySelectorAll(
    '[id*="ad"],[class*="ad"],[id*="sponsor"],[class*="sponsor"],[id*="promo"],[class*="promo"],[id*="advert"],[class*="advert"]'
  );
  nodes.forEach((node) => adLikeSeen.add(node));
  return nodes.length;
}

function shouldAllowDetection(signalType) {
  const now = Date.now();
  // Throttle per-domain and per-signal to avoid noisy detections.
  if (now - lastDetectionAt < DOMAIN_COOLDOWN_MS) {
    return false;
  }
  if (now - (lastDetectionByType[signalType] || 0) < DETECTION_COOLDOWN_MS) {
    return false;
  }
  return true;
}

function sendAttentionSignal(signalType, confidence, reason) {
  if (!shouldAllowDetection(signalType)) {
    return;
  }
  const hostname = window.location.hostname;
  if (!hostname) {
    return;
  }
  const now = Date.now();
  lastDetectionAt = now;
  lastDetectionByType[signalType] = now;
  chrome.runtime.sendMessage(
    {
      type: "ATTENTION_PATTERN_DETECTED",
      details: {
        hostname,
        signal_type: signalType,
        confidence,
        reason,
      },
    },
    () => {}
  );
}

function detectAutoplay(event) {
  const video = event && event.target instanceof HTMLVideoElement ? event.target : null;
  if (!video) {
    return;
  }
  if (document.visibilityState !== "visible") {
    return;
  }
  const now = Date.now();
  const recentInteraction = now - lastUserInteractionTs < USER_INTERACTION_GRACE_MS;
  if (recentInteraction) {
    return;
  }
  // Autoplay is inferred when playback begins without recent interaction.
  const confidence = video.muted || video.autoplay ? "high" : "medium";
  lastAutoplayDetectedAt = now;
  sendAttentionSignal(
    "autoplay",
    confidence,
    "Video empezo sin interaccion reciente."
  );
}

function detectInfiniteScroll() {
  const now = Date.now();
  const height = document.documentElement.scrollHeight;
  // Track repeated scroll height growth as a lightweight infinite-scroll signal.
  if (height > lastScrollHeight + SCROLL_HEIGHT_DELTA) {
    if (now - lastScrollGrowthTs < INFINITE_SCROLL_HIT_WINDOW_MS) {
      infiniteScrollHits += 1;
    } else {
      infiniteScrollHits = 1;
    }
    lastScrollGrowthTs = now;
    if (infiniteScrollHits >= 2) {
      sendAttentionSignal(
        "infinite_scroll",
        "medium",
        "La pagina siguio extendiendose al desplazarte."
      );
      infiniteScrollHits = 0;
    }
  }
  lastScrollHeight = height;
}

function detectAdCluster() {
  if (adLikeCount < AD_CLUSTER_THRESHOLD) {
    return;
  }
  const confidence = adLikeCount >= AD_CLUSTER_THRESHOLD * 2 ? "high" : "medium";
  sendAttentionSignal(
    "ad_cluster",
    confidence,
    "Se detectaron varios contenedores promocionales."
  );
}

function getPageType() {
  const path = window.location.pathname || "";
  const hasVideo = Boolean(document.querySelector("video"));
  const hasSearch =
    Boolean(document.querySelector('input[type="search"]')) ||
    new URLSearchParams(window.location.search || "").has("q");
  if (hasVideo && (path.includes("watch") || path.includes("video") || path.includes("shorts"))) {
    return "video";
  }
  if (hasSearch) {
    return "search";
  }
  if (document.querySelectorAll("article").length >= 3) {
    return "feed";
  }
  if (document.querySelector("article")) {
    return "article";
  }
  return "other";
}

function getPathCategory() {
  const path = window.location.pathname || "/";
  if (path === "/") {
    return "root";
  }
  const segment = path.split("/").filter(Boolean)[0] || "root";
  return segment.slice(0, 24);
}

function getNavigationType() {
  const entry = performance.getEntriesByType("navigation")[0];
  return entry && entry.type ? entry.type : null;
}

function sendSignalTick() {
  const hostname = window.location.hostname;
  if (!hostname || document.visibilityState !== "visible") {
    return;
  }

  const details = {
    hostname,
    page_type: getPageType(),
    path_category: getPathCategory(),
    navigation_type: getNavigationType(),
    ad_like_count: adLikeCount,
    autoplay_hint: Date.now() - lastAutoplayDetectedAt < SIGNAL_TICK_INTERVAL_MS,
    visibility: document.visibilityState === "hidden" ? "hidden" : "visible",
  };

  chrome.runtime.sendMessage({ type: "DS_SIGNAL_TICK", details }, (resp) => {
    const offline = !resp || resp.coreOnline !== true;
    if (offline) {
      offlineTicks += 1;
      if (!fallbackTriggered && offlineTicks >= 2) {
        if (
          attentionEconomyDomains.includes(hostname) &&
          (adLikeCount >= AD_CLUSTER_THRESHOLD || details.autoplay_hint)
        ) {
          showAttentionBanner(adLikeCount);
          showProtectionOverlay();
          chrome.runtime.sendMessage({
            type: "ATTENTION_PATTERN_DETECTED",
            details: {
              hostname,
              signal_type: adLikeCount >= AD_CLUSTER_THRESHOLD ? "ad_cluster" : "autoplay",
              confidence: "high",
              reason: "Se detecto un patron intenso en modo local.",
            },
          });
          fallbackTriggered = true;
        }
      }
    } else {
      offlineTicks = 0;
    }
  });
}

function startSensors() {
  adLikeCount = countInitialAdLike();
  console.log("[Guardian] Attention scan", window.location.hostname, adLikeCount);
  detectAdCluster();

  document.addEventListener(
    "click",
    () => {
      lastUserInteractionTs = Date.now();
    },
    { passive: true, capture: true }
  );
  document.addEventListener(
    "keydown",
    () => {
      lastUserInteractionTs = Date.now();
    },
    { passive: true, capture: true }
  );
  document.addEventListener(
    "touchstart",
    () => {
      lastUserInteractionTs = Date.now();
    },
    { passive: true, capture: true }
  );

  document.addEventListener("play", detectAutoplay, true);

  window.addEventListener(
    "scroll",
    () => {
      detectInfiniteScroll();
    },
    { passive: true }
  );

  const observer = new MutationObserver((mutations) => {
    const now = Date.now();
    // Ignore mutation bursts to keep CPU usage predictable.
    if (now < mutationIgnoreUntil) {
      return;
    }
    if (mutations.length > MUTATION_BURST_LIMIT) {
      mutationIgnoreUntil = now + MUTATION_IGNORE_WINDOW_MS;
      return;
    }

    let budget = 50;
    mutations.forEach((mutation) => {
      if (!mutation.addedNodes || budget <= 0) {
        return;
      }
      mutation.addedNodes.forEach((node) => {
        if (budget <= 0 || !node) {
          return;
        }
        if (node.nodeType === Node.ELEMENT_NODE) {
          const el = node;
          if (!adLikeSeen.has(el) && isAdLikeElement(el)) {
            adLikeSeen.add(el);
            adLikeCount += 1;
            budget -= 1;
          }
          if (el.querySelectorAll && budget > 0) {
            const hits = el.querySelectorAll(
              '[id*="ad"],[class*="ad"],[id*="sponsor"],[class*="sponsor"],[id*="promo"],[class*="promo"],[id*="advert"],[class*="advert"]'
            );
            hits.forEach((hit) => {
              if (budget <= 0) {
                return;
              }
              if (!adLikeSeen.has(hit)) {
                adLikeSeen.add(hit);
                if (isAdLikeElement(hit)) {
                  adLikeCount += 1;
                }
                budget -= 1;
              }
            });
          }
        }
      });
    });

    if (adLikeCount !== 0) {
      detectAdCluster();
    }
  });

  if (document.body) {
    observer.observe(document.body, { childList: true, subtree: true });
  }

  setInterval(sendSignalTick, SIGNAL_TICK_INTERVAL_MS);
}

chrome.runtime.onMessage.addListener((msg) => {
  if (!msg || msg.type !== "DS_ACTION") {
    return;
  }
  if (msg.action === "BANNER") {
    showAttentionBanner(adLikeCount);
  }
  if (msg.action === "OVERLAY") {
    showProtectionOverlay();
  }
  chrome.runtime.sendMessage({
    type: "DS_ACTION_EXECUTED",
    details: { hostname: window.location.hostname, action: msg.action },
  });
});

startSensors();
