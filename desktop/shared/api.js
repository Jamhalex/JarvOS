const DEFAULT_TIMEOUT_MS = 15000;
const FALLBACK_API_URL = "http://127.0.0.1:8000";
let loggedBaseUrl = null;

function getEnvApiUrl() {
  if (typeof import.meta !== "undefined" && import.meta.env) {
    return import.meta.env.VITE_OMNISYSTEM_API_URL || "";
  }
  if (typeof process !== "undefined" && process.env) {
    return process.env.VITE_OMNISYSTEM_API_URL || "";
  }
  return "";
}

export function isValidApiBaseUrl(value) {
  if (!value) return false;
  try {
    const url = new URL(value);
    return url.protocol === "http:" || url.protocol === "https:";
  } catch (err) {
    return false;
  }
}

function normalizeBaseUrl(baseUrl) {
  if (!baseUrl) return "";
  return baseUrl.replace(/\/+$/, "");
}

function buildUrl(baseUrl, path) {
  const safeBase = normalizeBaseUrl(baseUrl);
  const safePath = path.startsWith("/") ? path : `/${path}`;
  return `${safeBase}${safePath}`;
}

async function fetchJson(url, options = {}) {
  const controller = new AbortController();
  const timeout = setTimeout(
    () => controller.abort(),
    options.timeoutMs || DEFAULT_TIMEOUT_MS
  );
  try {
    const response = await fetch(url, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
      signal: controller.signal,
    });
    const text = await response.text();
    let payload = {};
    try {
      payload = text ? JSON.parse(text) : {};
    } catch (err) {
      payload = { error: "Invalid JSON response", raw: text };
    }
    if (!response.ok && !payload?.error) {
      payload = { ...payload, error: response.statusText || `HTTP ${response.status}` };
    }
    return { ok: response.ok, status: response.status, data: payload };
  } catch (err) {
    if (err?.name === "AbortError") {
      return { ok: false, status: 0, data: { error: "timeout" } };
    }
    return { ok: false, status: 0, data: { error: String(err) } };
  } finally {
    clearTimeout(timeout);
  }
}

export function createApiClient(baseUrl) {
  const urlFor = (path) => buildUrl(baseUrl, path);
  return {
    get: (path) => fetchJson(urlFor(path), { method: "GET" }),
    post: (path, body) =>
      fetchJson(urlFor(path), { method: "POST", body: JSON.stringify(body || {}) }),
    del: (path) => fetchJson(urlFor(path), { method: "DELETE" }),
  };
}

export function createReadOnlyApiClient(baseUrl) {
  const urlFor = (path) => buildUrl(baseUrl, path);
  return {
    get: (path) => fetchJson(urlFor(path), { method: "GET" }),
  };
}

export function getApiBaseUrl() {
  const envUrl = getEnvApiUrl();
  if (isValidApiBaseUrl(envUrl)) {
    return normalizeBaseUrl(envUrl);
  }
  return FALLBACK_API_URL;
}

export function resolveConnectionState({
  forceDemo = false,
  healthOk = false,
  fetchOk = true,
} = {}) {
  if (forceDemo) return "demo";
  if (!healthOk || fetchOk === false) return "error";
  return "connected";
}

export function resolveApiBaseUrl({
  preferredUrl = "",
} = {}) {
  if (preferredUrl && isValidApiBaseUrl(preferredUrl)) {
    return { baseUrl: normalizeBaseUrl(preferredUrl), source: "override" };
  }
  const envUrl = getEnvApiUrl();
  if (isValidApiBaseUrl(envUrl)) {
    return { baseUrl: normalizeBaseUrl(envUrl), source: "env" };
  }
  return { baseUrl: FALLBACK_API_URL, source: "fallback" };
}

export function resolveApiUrl(preferredUrl = "", options = {}) {
  return resolveApiBaseUrl({ preferredUrl, ...options }).baseUrl;
}

export function logApiBaseUrl(baseUrl) {
  const label = baseUrl || "(unset)";
  if (loggedBaseUrl === label) return;
  loggedBaseUrl = label;
  console.info(`[JarvOS UI] API base URL = ${label}`);
}
