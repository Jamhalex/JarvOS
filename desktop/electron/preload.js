const { contextBridge, ipcRenderer } = require("electron");

function isValidUrl(value) {
  try {
    const parsed = new URL(value);
    return ["http:", "https:"].includes(parsed.protocol);
  } catch (err) {
    return false;
  }
}

let cachedApiUrl = "";

async function loadApiUrl() {
  if (cachedApiUrl) {
    return cachedApiUrl;
  }
  const res = await ipcRenderer.invoke("api-url:get");
  cachedApiUrl = typeof res === "string" ? res : "";
  return cachedApiUrl;
}

loadApiUrl().then((url) => {
  contextBridge.exposeInMainWorld("__OMNISYSTEM_API_URL__", url || "");
});

contextBridge.exposeInMainWorld("jarvosDesktop", {
  getApiUrl: () => loadApiUrl(),
  setApiUrl: async (nextUrl) => {
    if (!isValidUrl(nextUrl)) {
      return { ok: false, error: "Invalid API URL." };
    }
    const res = await ipcRenderer.invoke("api-url:set", nextUrl);
    if (res?.ok) {
      cachedApiUrl = res.apiUrl || nextUrl;
    }
    return res;
  },
});
