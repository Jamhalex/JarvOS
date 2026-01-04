const ACTIVE_TAB_KEY = "activeTabTracking";
const OMNI_URL = "http://127.0.0.1:7331/event";
const OMNI_DECIDE_URL = "http://127.0.0.1:7331/decide";
const CORE_CHECK_INTERVAL_MS = 30000;
const IDLE_DETECTION_INTERVAL_SEC = 60;
const MAX_EVENTS_PER_MINUTE = 45;
let coreOnline = false;
let lastCoreCheck = 0;
let eventMinute = 0;
let eventCount = 0;
let attentionCount = 0;
let idleMsThisMinute = 0;
let idleStateActive = false;
let lastIdleStateChange = Date.now();
let droppedThisMinute = false;

const activeState = {
  tabId: null,
  domain: null,
  startedAt: null,
  sessionId: null,
  windowFocused: true,
  userIdle: false,
  idleStartedAt: null,
  revisitCount: 0,
  pageType: null,
  pathCategory: null,
  navigationType: null,
};
// Self-test: browse a site, then check /event rows when core is running.

chrome.idle.setDetectionInterval(IDLE_DETECTION_INTERVAL_SEC);
chrome.idle.queryState(IDLE_DETECTION_INTERVAL_SEC, (state) => {
  const now = Date.now();
  if (state === "idle" || state === "locked") {
    activeState.userIdle = true;
    setIdleState(true, now);
  }
});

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

function postToOmniSystem(eventObj) {
  const now = Date.now();
  rollMinute(now);
  // Hard cap to prevent event spam and keep CPU usage low.
  if (eventCount >= MAX_EVENTS_PER_MINUTE) {
    if (!droppedThisMinute) {
      console.log("[Guardian] Event cap reached, dropping events.");
      droppedThisMinute = true;
    }
    return null;
  }
  eventCount += 1;
  if (eventObj && eventObj.type === "ATTENTION_PATTERN_DETECTED") {
    attentionCount += 1;
  }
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

function makeSessionId() {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

function rollMinute(now) {
  const minute = Math.floor(now / 60000);
  if (!eventMinute) {
    eventMinute = minute;
    lastIdleStateChange = now;
    return;
  }
  if (minute === eventMinute) {
    return;
  }
  if (idleStateActive) {
    const boundary = (eventMinute + 1) * 60000;
    idleMsThisMinute += Math.max(0, boundary - lastIdleStateChange);
    lastIdleStateChange = boundary;
  }
  const idleRatio = Math.min(idleMsThisMinute / 60000, 1).toFixed(2);
  console.log("[Guardian] events_per_minute", eventCount);
  console.log("[Guardian] attention_detections_per_minute", attentionCount);
  console.log("[Guardian] idle_time_ratio", idleRatio);
  eventMinute = minute;
  eventCount = 0;
  attentionCount = 0;
  idleMsThisMinute = 0;
  droppedThisMinute = false;
  if (!idleStateActive) {
    lastIdleStateChange = now;
  }
}

function setIdleState(isIdle, now) {
  // Track idle time ratio for debug counters without polling.
  rollMinute(now);
  if (idleStateActive === isIdle) {
    return;
  }
  if (idleStateActive) {
    idleMsThisMinute += Math.max(0, now - lastIdleStateChange);
  }
  idleStateActive = isIdle;
  lastIdleStateChange = now;
}

function shouldTrackTime() {
  return (
    activeState.tabId !== null &&
    activeState.domain &&
    activeState.windowFocused &&
    !activeState.userIdle
  );
}

function addTimeToDomain(domain, ms, meta) {
  if (!domain || !ms || ms <= 0) {
    return;
  }
  chrome.storage.local.get({ usageStats: {} }, (data) => {
    const usageStats = data.usageStats || {};
    usageStats[domain] = (usageStats[domain] || 0) + ms;
    chrome.storage.local.set({ usageStats });
    postToOmniSystem({
      source: "extension",
      type: "TIME_UPDATE",
      domain,
      payload: JSON.stringify({
        delta_ms: ms,
        session_id: meta && meta.sessionId ? meta.sessionId : null,
        tabId: meta && meta.tabId ? meta.tabId : null,
        revisit_count: meta && meta.revisitCount ? meta.revisitCount : 0,
        page_type: meta && meta.pageType ? meta.pageType : null,
        path_category: meta && meta.pathCategory ? meta.pathCategory : null,
        navigation_type: meta && meta.navigationType ? meta.navigationType : null,
        ts: new Date().toISOString(),
      }),
    });
  });
}

function updateRevisitCount(domain, callback) {
  // Lightweight daily revisit counter to enrich signals without URLs.
  const today = new Date().toISOString().slice(0, 10);
  chrome.storage.local.get({ dailyRevisits: {} }, (data) => {
    const dailyRevisits = data.dailyRevisits || {};
    const dayMap = dailyRevisits[today] || {};
    const count = (dayMap[domain] || 0) + 1;
    dayMap[domain] = count;
    dailyRevisits[today] = dayMap;
    chrome.storage.local.set({ dailyRevisits }, () => callback(count));
  });
}

function updateActiveTracking(fields) {
  Object.assign(activeState, fields);
  chrome.storage.local.set({
    [ACTIVE_TAB_KEY]: {
      tabId: activeState.tabId,
      domain: activeState.domain,
      startedAt: activeState.startedAt,
      sessionId: activeState.sessionId,
    },
  });
}

function stopActiveTracking(now) {
  // Time is only counted when tab is active, window focused, and user not idle.
  if (activeState.domain && activeState.startedAt) {
    const elapsed = now - activeState.startedAt;
    addTimeToDomain(activeState.domain, elapsed, {
      tabId: activeState.tabId,
      sessionId: activeState.sessionId,
      revisitCount: activeState.revisitCount,
      pageType: activeState.pageType,
      pathCategory: activeState.pathCategory,
      navigationType: activeState.navigationType,
    });
  }
  updateActiveTracking({ startedAt: null });
}

function startActiveTracking(now) {
  if (!shouldTrackTime()) {
    updateActiveTracking({ startedAt: null });
    return;
  }
  updateActiveTracking({ startedAt: now });
}

function handleTabChange(newTabId, newDomain) {
  const now = Date.now();
  stopActiveTracking(now);
  const newSessionId = makeSessionId();
  updateRevisitCount(newDomain, (count) => {
    updateActiveTracking({
      tabId: newTabId,
      domain: newDomain,
      sessionId: newSessionId,
      revisitCount: count,
    });
    startActiveTracking(now);
    postToOmniSystem({
      source: "extension",
      type: "TAB_CHANGE",
      domain: newDomain,
      payload: JSON.stringify({
        tabId: newTabId,
        session_id: newSessionId,
        revisit_count: count,
        ts: new Date().toISOString(),
      }),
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
  if (domain !== activeState.domain || tabId !== activeState.tabId) {
    handleTabChange(tabId, domain);
  }
});

chrome.windows.onFocusChanged.addListener((windowId) => {
  const now = Date.now();
  if (windowId === chrome.windows.WINDOW_ID_NONE) {
    activeState.windowFocused = false;
    stopActiveTracking(now);
    return;
  }
  activeState.windowFocused = true;
  if (!activeState.userIdle && activeState.tabId && activeState.domain) {
    startActiveTracking(now);
  }
});

chrome.idle.onStateChanged.addListener((state) => {
  const now = Date.now();
  if (state === "active") {
    setIdleState(false, now);
    activeState.userIdle = false;
    activeState.idleStartedAt = null;
    if (activeState.tabId && activeState.domain) {
      const newSessionId = makeSessionId();
      updateActiveTracking({ sessionId: newSessionId });
      postToOmniSystem({
        source: "extension",
        type: "USER_IDLE_END",
        domain: activeState.domain,
        payload: JSON.stringify({
          session_id: newSessionId,
          ts: new Date().toISOString(),
        }),
      });
      startActiveTracking(now);
    }
    return;
  }
  if (state === "idle" || state === "locked") {
    setIdleState(true, now);
    activeState.userIdle = true;
    activeState.idleStartedAt = now;
    stopActiveTracking(now);
    if (activeState.domain) {
      postToOmniSystem({
        source: "extension",
        type: "USER_IDLE_START",
        domain: activeState.domain,
        payload: JSON.stringify({
          session_id: activeState.sessionId,
          ts: new Date().toISOString(),
        }),
      });
    }
  }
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
    const tabId = _sender && _sender.tab ? _sender.tab.id : null;
    if (tabId && tabId === activeState.tabId) {
      updateActiveTracking({
        pageType: details.page_type || activeState.pageType,
        pathCategory: details.path_category || activeState.pathCategory,
        navigationType: details.navigation_type || activeState.navigationType,
      });
    }

    postToOmniSystem({
      source: "extension",
      type: "SIGNAL_TICK",
      domain: hostname,
      payload: JSON.stringify({
        ...details,
        session_id: tabId === activeState.tabId ? activeState.sessionId : null,
        revisit_count: tabId === activeState.tabId ? activeState.revisitCount : 0,
        ts: new Date().toISOString(),
      }),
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
      postToOmniSystem({
        source: "extension",
        type: "UI_ACTION",
        domain: hostname,
        payload: JSON.stringify({
          action,
          session_id: activeState.sessionId,
          ts: new Date().toISOString(),
        }),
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
      postToOmniSystem({
        source: "extension",
        type: "ACTION_EXECUTED",
        domain: hostname,
        payload: JSON.stringify({
          action,
          session_id: activeState.sessionId,
          ts: new Date().toISOString(),
        }),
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
  const signalType = details.signal_type;
  const confidence = details.confidence;
  const reason = details.reason;

  if (!hostname || !signalType) {
    sendResponse({ ok: false, error: "Missing hostname" });
    return;
  }

  chrome.storage.local.get({ riskStats: {} }, (data) => {
    const riskStats = data.riskStats || {};
    riskStats[hostname] = (riskStats[hostname] || 0) + 1;
    chrome.storage.local.set({ riskStats }, () => {
      postToOmniSystem({
        source: "extension",
        type: "ATTENTION_PATTERN_DETECTED",
        domain: hostname,
        payload: JSON.stringify({
          signal_type: signalType,
          confidence,
          reason,
          session_id: activeState.sessionId,
          revisit_count: activeState.revisitCount,
          page_type: activeState.pageType,
          path_category: activeState.pathCategory,
          navigation_type: activeState.navigationType,
          ts: new Date().toISOString(),
        }),
      });
      console.log("[Guardian] Attention pattern detected", hostname, signalType);
      sendResponse({ ok: true });
    });
  });

  return true;
});
