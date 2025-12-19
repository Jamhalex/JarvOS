const ACTIVE_TAB_KEY = "activeTabTracking";
const OMNI_URL = "http://127.0.0.1:7331/event";
const OMNI_DECIDE_URL = "http://127.0.0.1:7331/decide";
const CORE_CHECK_INTERVAL_MS = 30000;
let coreOnline = false;
let lastCoreCheck = 0;
// Self-test: browse a site, then check /event rows when core is running.

function shouldAttemptCore() {
  return Date.now() - lastCoreCheck > CORE_CHECK_INTERVAL_MS || coreOnline;
}

async function postJson(url, body) {
  if (!shouldAttemptCore()) {
    return null;
  }

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 600);

  try {
    const resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: controller.signal,
    });
    clearTimeout(timeoutId);
    coreOnline = resp.ok;
    lastCoreCheck = Date.now();
    if (!resp.ok) {
      return null;
    }
    const data = await resp.json().catch(() => null);
    return data;
  } catch (_err) {
    clearTimeout(timeoutId);
    coreOnline = false;
    lastCoreCheck = Date.now();
    return null;
  }
}

function postToOmnisystem(eventObj) {
  return postJson(OMNI_URL, eventObj);
}

function requestDecision(body) {
  return postJson(OMNI_DECIDE_URL, body);
}

function getDomainFromUrl(url) {
  try {
    const parsed = new URL(url);
    return parsed.hostname || null;
  } catch (_err) {
    return null;
  }
}

function addTimeToDomain(domain, ms, meta) {
  if (!domain || !ms || ms <= 0) {
    return;
  }
  chrome.storage.local.get({ usageStats: {} }, (data) => {
    const usageStats = data.usageStats || {};
    usageStats[domain] = (usageStats[domain] || 0) + ms;
    chrome.storage.local.set({ usageStats });
    postToOmnisystem({
      source: "extension",
      type: "TIME_UPDATE",
      domain,
      payload: JSON.stringify({
        delta_ms: ms,
        tabId: meta && meta.tabId ? meta.tabId : null,
        url: meta && meta.url ? meta.url : null,
        ts: new Date().toISOString(),
      }),
    });
  });
}

function handleTabChange(newTabId, newDomain, newUrl) {
  const now = Date.now();
  chrome.storage.local.get({ [ACTIVE_TAB_KEY]: null }, (data) => {
    const prev = data[ACTIVE_TAB_KEY];
    if (prev && prev.domain && prev.startedAt) {
      const elapsed = now - prev.startedAt;
      addTimeToDomain(prev.domain, elapsed, { tabId: prev.tabId, url: prev.url });
    }

    chrome.storage.local.set({
      [ACTIVE_TAB_KEY]: {
        tabId: newTabId,
        domain: newDomain,
        url: newUrl || null,
        startedAt: now,
      },
    });
    postToOmnisystem({
      source: "extension",
      type: "TAB_CHANGE",
      domain: newDomain,
      payload: { tabId: newTabId },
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
    handleTabChange(activeInfo.tabId, domain, tab.url);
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
  handleTabChange(tabId, domain, tab.url);
});

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (!message) {
    return;
  }

  if (message.type === "DS_SIGNAL_TICK") {
    const details = message.details || {};
    const hostname = details.hostname;
    if (!hostname) {
      sendResponse({ ok: false, coreOnline: false, error: "Missing hostname" });
      return;
    }

    postToOmnisystem({
      source: "extension",
      type: "SIGNAL_TICK",
      domain: hostname,
      payload: JSON.stringify(details),
    });

    chrome.storage.local.get(
      { omniMode: "soft", policyAllow: [], policyBlock: [] },
      (data) => {
        if (!shouldAttemptCore()) {
          sendResponse({ ok: true, coreOnline: false });
          return;
        }

        const payload = {
          domain: hostname,
          signals: details,
          mode: data.omniMode || "soft",
          policy: {
            allow: data.policyAllow || [],
            block: data.policyBlock || [],
          },
        };

        requestDecision(payload).then((resp) => {
          if (!resp || !resp.ok || !resp.decision) {
            sendResponse({ ok: true, coreOnline: coreOnline });
            return;
          }

          const decision = resp.decision;
          if (decision.action && decision.action !== "NONE") {
            const tabId = _sender && _sender.tab ? _sender.tab.id : null;
            if (tabId) {
              chrome.tabs.sendMessage(tabId, {
                type: "DS_ACTION",
                action: decision.action,
                reason: decision.reasoning_summary,
                evidence: decision.evidence,
                confidence: decision.confidence,
              });
            }
          }

          sendResponse({ ok: true, coreOnline: true, decision });
        });
      }
    );

    return true;
  }

  if (message.type === "DS_UI_ACTION") {
    const details = message.details || {};
    const hostname = details.hostname;
    const action = details.action;
    if (hostname && action) {
      postToOmnisystem({
        source: "extension",
        type: "UI_ACTION",
        domain: hostname,
        payload: { action },
      });
    }
    sendResponse({ ok: true });
    return;
  }

  if (message.type === "DS_ACTION_EXECUTED") {
    const details = message.details || {};
    const hostname = details.hostname;
    const action = details.action;
    if (hostname && action) {
      postToOmnisystem({
        source: "extension",
        type: "ACTION_EXECUTED",
        domain: hostname,
        payload: { action },
      });
    }
    sendResponse({ ok: true });
    return;
  }

  if (message.type !== "ATTENTION_PATTERN_DETECTED") {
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
      postToOmnisystem({
        source: "extension",
        type: "ATTENTION_PATTERN_DETECTED",
        domain: hostname,
        payload: JSON.stringify({
          adLikeCount,
          ts: new Date().toISOString(),
        }),
      });
      console.log("[Guardian] Attention pattern detected", hostname, adLikeCount);
      sendResponse({ ok: true });
    });
  });

  return true;
});
