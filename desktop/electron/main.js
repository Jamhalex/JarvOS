const { app, BrowserWindow, ipcMain } = require("electron");
const path = require("path");
const fs = require("fs");
const { spawn } = require("child_process");
const https = require("https");

const SETTINGS_FILE = "settings.json";

function defaultSettings() {
  const repoRoot = path.resolve(__dirname, "..", "..");
  const runtimeDir =
    process.env.OMNISYSTEM_RUNTIME_DIR || path.join(repoRoot, ".runtime");
  const port = Number(process.env.OMNISYSTEM_PORT || 7788);
  return {
    runtimeDir,
    port,
    apiUrl: `https://127.0.0.1:${port}`,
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
      ["-m", "omnisystem.packages.data_core.api.http"],
      {
        cwd: path.resolve(__dirname, "..", ".."),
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
  backend.start(settings);
  await waitForHealth(settings.apiUrl, settings.insecureTls);

  mainWindow = new BrowserWindow({
    width: 1280,
    height: 820,
    webPreferences: {
      contextIsolation: true,
      preload: path.join(__dirname, "preload.js"),
    },
  });
  await mainWindow.loadFile(path.join(__dirname, "renderer", "index.html"));
}

app.whenReady().then(createWindow);

app.on("window-all-closed", () => {
  backend.stop();
  if (process.platform !== "darwin") {
    app.quit();
  }
});

ipcMain.handle("settings:get", () => readSettings());

ipcMain.handle("settings:set", (_event, next) => {
  const merged = { ...readSettings(), ...next };
  writeSettings(merged);
  return merged;
});

ipcMain.handle("backend:restart", async () => {
  const settings = readSettings();
  backend.stop();
  backend.start(settings);
  const ok = await waitForHealth(settings.apiUrl, settings.insecureTls);
  return { ok };
});
