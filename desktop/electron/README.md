# JarvOS Desktop - Electron MVP

This is the fastest ship option. Electron launches the local JarvOS API server
and renders a desktop UI that talks only to the HTTP API.

## Run

```bash
npm install
npm run dev
```

## Build

```bash
npm run build
```

## Settings

The Settings panel saves to Electron user data:

- API URL (defaults to `https://127.0.0.1:7788`)
- Runtime dir (`OMNISYSTEM_RUNTIME_DIR`)
- Port (`OMNISYSTEM_PORT`)
- Insecure TLS toggle (dev only)

Changing port/runtime dir requires a backend restart from the Settings panel.

## Environment variables

- `OMNISYSTEM_RUNTIME_DIR`: runtime directory (keys, logs).
- `OMNISYSTEM_PORT`: API port.
- `OMNISYSTEM_PYTHON`: python executable (default: `python`).
- `OMNISYSTEM_OLLAMA_COMMAND`: Ollama command path (default: `ollama`).

## Troubleshooting

- If `/health` never becomes ready, ensure TLS certs exist under
  `<runtime dir>/keys/omnisystem_tls.crt` and `.key`.
- For self-signed TLS in dev, enable "Allow insecure TLS for dev" in Settings.
- If Ollama controls fail, check `OMNISYSTEM_OLLAMA_COMMAND` or install Ollama.
