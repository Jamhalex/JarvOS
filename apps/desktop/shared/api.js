const DEFAULT_TIMEOUT_MS = 15000;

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
    return { ok: response.ok, status: response.status, data: payload };
  } catch (err) {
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

export function resolveApiUrl(configUrl = "") {
  if (typeof window !== "undefined" && window.__OMNISYSTEM_API_URL__) {
    return window.__OMNISYSTEM_API_URL__;
  }
  if (configUrl) {
    return configUrl;
  }
  const envUrl =
    typeof import.meta !== "undefined" && import.meta.env
      ? import.meta.env.VITE_OMNISYSTEM_API_URL
      : "";
  return envUrl || "http://127.0.0.1:8000";
}
