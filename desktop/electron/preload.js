const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("jarvosDesktop", {
  getSettings: () => ipcRenderer.invoke("settings:get"),
  setSettings: (settings) => ipcRenderer.invoke("settings:set", settings),
  restartBackend: () => ipcRenderer.invoke("backend:restart"),
});
