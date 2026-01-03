# JarvOS Desktop - Tauri 2 MVP

Tauri app that launches the Python API backend as a sidecar process and waits
for `/health` before showing the window.

## Run (dev)

```bash
npm install
npm run dev
```

This starts the Vite dev server from `desktop/ui` and loads the UI from
`http://localhost:5173` (never `file://`). If you see a Vite 403 allowlist error,
restart the dev server and ensure the UI is served over HTTP.

## Build

```bash
npm run build
```

## Build notes (Ubuntu 22.04+)

Required packages:

- `build-essential`
- `pkg-config`
- `libwebkit2gtk-4.1-dev`
- `libssl-dev`
- `libgtk-3-dev`
- `libayatana-appindicator3-dev`
- `librsvg2-dev`

## Environment variables

- `OMNISYSTEM_RUNTIME_DIR`: runtime directory (keys, logs).
- `OMNISYSTEM_PORT`: API port.
- `OMNISYSTEM_API_URL`: override API URL (default: `https://127.0.0.1:7788`).
- `OMNISYSTEM_INSECURE_TLS=1`: allow the health check to ignore invalid certs.
- `OMNISYSTEM_PYTHON`: python executable (default: `python`).
- `OMNISYSTEM_OLLAMA_COMMAND`: Ollama command path (default: `ollama`).

## Notes

- This host uses the shared UI in `desktop/ui`.
- The UI connects only to the local HTTP API.
- For self-signed TLS, consider trusting the cert or set `OMNISYSTEM_INSECURE_TLS=1`
  for the health check. The UI itself still relies on OS/webview TLS policy.
