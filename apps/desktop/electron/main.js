const { app, BrowserWindow, ipcMain, shell } = require("electron");
const path = require("path");
const fs = require("fs");
const { spawn } = require("child_process");
const https = require("https");

const SETTINGS_FILE = "settings.json";

function defaultSettings() {
  const repoRoot = path.resolve(__dirname, "..", "..", "..");
  const runtimeDir =
    process.env.OMNISYSTEM_RUNTIME_DIR || path.join(repoRoot, ".runtime");
  const port = Number(process.env.OMNISYSTEM_PORT || 7788);
  const apiUrl =
    process.env.OMNISYSTEM_API_URL || `https://127.0.0.1:${port}`;
  return {
    runtimeDir,
    port,
    apiUrl,
    insecureTls: false,
    pythonCommand: process.env.OMNISYSTEM_PYTHON || "python",
  };
}

function readSettings() {
  try {
    const settingsPath = path.join(app.getPath("userData"), SETTINGS_FILE);
    if (!fs.existsSync(settingsPath)) {
      return defaultSettings();
    }
    const raw = fs.readFileSync(settingsPath, "utf-8");
    return { ...defaultSettings(), ...JSON.parse(raw) };
  } catch (err) {
    return defaultSettings();
  }
}

function writeSettings(next) {
  const settingsPath = path.join(app.getPath("userData"), SETTINGS_FILE);
  fs.mkdirSync(path.dirname(settingsPath), { recursive: true });
  fs.writeFileSync(settingsPath, JSON.stringify(next, null, 2));
}

function waitForHealth(apiUrl, insecureTls) {
  const url = new URL("/health", apiUrl);
  const agent = new https.Agent({ rejectUnauthorized: !insecureTls });
  const maxAttempts = 40;
  let attempts = 0;
  return new Promise((resolve) => {
    const tick = () => {
      attempts += 1;
      const req = https.request(
        {
          method: "GET",
          hostname: url.hostname,
          port: url.port,
          path: url.pathname,
          agent,
        },
        (res) => {
          if (res.statusCode === 200) {
            resolve(true);
            return;
          }
          if (attempts >= maxAttempts) {
            resolve(false);
            return;
          }
          setTimeout(tick, 500);
        }
      );
      req.on("error", () => {
        if (attempts >= maxAttempts) {
          resolve(false);
          return;
        }
        setTimeout(tick, 500);
      });
      req.end();
    };
    tick();
  });
}

class BackendManager {
  constructor() {
    this.process = null;
  }

  start(settings) {
    if (this.process) {
      return;
    }
    const env = {
      ...process.env,
      OMNISYSTEM_RUNTIME_DIR: settings.runtimeDir,
      OMNISYSTEM_PORT: String(settings.port),
    };
    this.process = spawn(
      settings.pythonCommand,
      ["-m", "jarvos.interfaces.api.dashboard"],
      {
        cwd: path.resolve(__dirname, "..", "..", ".."),
        env,
        stdio: "ignore",
      }
    );
  }

  stop() {
    if (this.process) {
      this.process.kill();
      this.process = null;
    }
  }
}

let mainWindow = null;
const backend = new BackendManager();

async function createWindow() {
  const settings = readSettings();
  if (settings.insecureTls) {
    app.commandLine.appendSwitch("ignore-certificate-errors");
  }
  const manageBackend = process.env.JARVOS_ELECTRON_MANAGED_BACKEND !== "0";
  if (manageBackend) {
    backend.start(settings);
  }
  await waitForHealth(settings.apiUrl, settings.insecureTls);

  const devServerUrl =
    process.env.JARVOS_UI_DEV_URL || process.env.VITE_DEV_SERVER_URL || "http://localhost:5173";

  mainWindow = new BrowserWindow({
    width: 1280,
    height: 820,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      enableRemoteModule: false,
      preload: path.join(__dirname, "preload.js"),
    },
  });
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("http://") || url.startsWith("https://")) {
      shell.openExternal(url);
    }
    return { action: "deny" };
  });
  mainWindow.webContents.on("will-navigate", (event, url) => {
    const isFile = url.startsWith("file://");
    const isDev = url.startsWith(devServerUrl);
    if (!isFile && !isDev) {
      event.preventDefault();
      if (url.startsWith("http://") || url.startsWith("https://")) {
        shell.openExternal(url);
      }
    }
  });
  if (app.isPackaged) {
    await mainWindow.loadFile(path.resolve(__dirname, "..", "ui", "dist", "index.html"));
  } else {
    await mainWindow.loadURL(devServerUrl);
  }
}

app.whenReady().then(createWindow);

app.on("window-all-closed", () => {
  backend.stop();
  if (process.platform !== "darwin") {
    app.quit();
  }
});

ipcMain.handle("api-url:get", () => readSettings().apiUrl);

ipcMain.handle("api-url:set", (_event, nextUrl) => {
  if (typeof nextUrl !== "string") {
    return { ok: false, error: "API URL must be a string." };
  }
  let parsed = null;
  try {
    parsed = new URL(nextUrl);
  } catch (err) {
    return { ok: false, error: "Invalid API URL." };
  }
  if (!["http:", "https:"].includes(parsed.protocol)) {
    return { ok: false, error: "API URL must use http or https." };
  }
  const merged = { ...readSettings(), apiUrl: nextUrl };
  writeSettings(merged);
  return { ok: true, apiUrl: nextUrl };
});
