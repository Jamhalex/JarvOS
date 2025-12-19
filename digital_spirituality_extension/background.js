const ACTIVE_TAB_KEY = "activeTabTracking";

function getDomainFromUrl(url) {
  try {
    const parsed = new URL(url);
    return parsed.hostname || null;
  } catch (_err) {
    return null;
  }
}

function addTimeToDomain(domain, ms) {
  if (!domain || !ms || ms <= 0) {
    return;
  }
  chrome.storage.local.get({ usageStats: {} }, (data) => {
    const usageStats = data.usageStats || {};
    usageStats[domain] = (usageStats[domain] || 0) + ms;
    chrome.storage.local.set({ usageStats });
  });
}

function handleTabChange(newTabId, newDomain) {
  const now = Date.now();
  chrome.storage.local.get({ [ACTIVE_TAB_KEY]: null }, (data) => {
    const prev = data[ACTIVE_TAB_KEY];
    if (prev && prev.domain && prev.startedAt) {
      const elapsed = now - prev.startedAt;
      addTimeToDomain(prev.domain, elapsed);
    }

    chrome.storage.local.set({
      [ACTIVE_TAB_KEY]: {
        tabId: newTabId,
        domain: newDomain,
        startedAt: now,
      },
    });
  });
}

chrome.tabs.onActivated.addListener((activeInfo) => {
  chrome.tabs.get(activeInfo.tabId, (tab) => {
    if (!tab || !tab.url) {
      return;
    }
    const domain = getDomainFromUrl(tab.url);
    if (!domain) {
      return;
    }
    handleTabChange(activeInfo.tabId, domain);
  });
});

chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (changeInfo.status !== "complete" || !tab || !tab.active) {
    return;
  }
  const domain = getDomainFromUrl(tab.url);
  if (!domain) {
    return;
  }
  handleTabChange(tabId, domain);
});

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (!message || message.type !== "ATTENTION_PATTERN_DETECTED") {
    return;
  }

  const details = message.details || {};
  const hostname = details.hostname;
  const adLikeCount = details.adLikeCount || 0;

  if (!hostname) {
    sendResponse({ ok: false, error: "Missing hostname" });
    return;
  }

  chrome.storage.local.get({ riskStats: {} }, (data) => {
    const riskStats = data.riskStats || {};
    riskStats[hostname] = (riskStats[hostname] || 0) + 1;
    chrome.storage.local.set({ riskStats }, () => {
      console.log("[Guardian] Attention pattern detected", hostname, adLikeCount);
      sendResponse({ ok: true });
    });
  });

  return true;
});
