# JarvOS Desktop - Electron MVP

> Historical desktop prototype, outside the v0.1.0 release profile. See the [release boundary](../../../docs/architecture/RELEASE_BOUNDARY.md).

This is the fastest ship option. Electron launches the local JarvOS API server
and renders the shared desktop UI (`apps/desktop/ui`) that talks only to the HTTP API.

## Run

```bash
cd apps/desktop/ui
npm install
npm run dev
```

In another terminal:

```bash
cd apps/desktop/electron
npm install
npm run dev
```

## Build

```bash
npm run build
```

## Settings

The Settings panel stores local UI state, and `setApiUrl()` updates Electron's
stored API URL:

- API URL (defaults to `https://127.0.0.1:7788`)
- Runtime dir (`OMNISYSTEM_RUNTIME_DIR`)
- Port (`OMNISYSTEM_PORT`)
- Insecure TLS toggle (dev only)

## Environment variables

- `OMNISYSTEM_RUNTIME_DIR`: runtime directory (keys, logs).
- `OMNISYSTEM_PORT`: API port.
- `OMNISYSTEM_PYTHON`: python executable (default: `python`).
- `OMNISYSTEM_OLLAMA_COMMAND`: Ollama command path (default: `ollama`).
- `JARVOS_ELECTRON_MANAGED_BACKEND=0`: connect to an already-running API.

## Security posture

- `contextIsolation: true`, `nodeIntegration: false`, `sandbox: true`.
- `enableRemoteModule: false`.
- Navigation/new-window requests are blocked; external URLs are opened via `shell.openExternal`.
- The preload only exposes `getApiUrl()` and `setApiUrl()` plus a preload-set
  `window.__OMNISYSTEM_API_URL__`.

## Troubleshooting

- If `/health` never becomes ready, ensure TLS certs exist under
  `<runtime dir>/keys/omnisystem_tls.crt` and `.key`.
- For self-signed TLS in dev, enable "Allow insecure TLS for dev" in Settings.
- If Ollama controls fail, check `OMNISYSTEM_OLLAMA_COMMAND` or install Ollama.
