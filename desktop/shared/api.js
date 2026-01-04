const DEFAULT_TIMEOUT_MS = 15000;
const FALLBACK_API_URL = "http://127.0.0.1:8000";
let loggedBaseUrl = null;

function getEnvApiUrl() {
  if (typeof import.meta === "undefined" || !import.meta.env) return "";
  return import.meta.env.VITE_OMNISYSTEM_API_URL || "";
}

function isDevOrExperiment() {
  if (typeof import.meta === "undefined" || !import.meta.env) return false;
  return Boolean(
    import.meta.env.DEV ||
      import.meta.env.MODE === "experiment" ||
      import.meta.env.VITE_EXPERIMENT === "1"
  );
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

export function resolveApiBaseUrl({
  preferredUrl = "",
  hostUrl = "",
  configUrl = "",
} = {}) {
  const envUrl = getEnvApiUrl();
  if (preferredUrl) {
    return { baseUrl: preferredUrl, source: "override" };
  }
  if (envUrl) {
    return { baseUrl: envUrl, source: "env" };
  }
  if (hostUrl) {
    return { baseUrl: hostUrl, source: "host" };
  }
  if (configUrl) {
    return { baseUrl: configUrl, source: "config" };
  }
  if (isDevOrExperiment()) {
    return { baseUrl: FALLBACK_API_URL, source: "fallback" };
  }
  return { baseUrl: "", source: "none" };
}

export function resolveApiUrl(configUrl = "", options = {}) {
  return resolveApiBaseUrl({ configUrl, ...options }).baseUrl;
}

export function logApiBaseUrl(baseUrl) {
  const label = baseUrl || "(unset)";
  if (loggedBaseUrl === label) return;
  loggedBaseUrl = label;
  console.info(`[JarvOS UI] API base URL = ${label}`);
}
