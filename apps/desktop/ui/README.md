# JarvOS Desktop UI

This is the shared Vite + React UI used by Electron, Tauri 2, and the purist client.

## Run in browser

```bash
cd apps/desktop/ui
npm install
npm run dev
```

By default the UI will look for an API URL in this order:

1) `window.__OMNISYSTEM_API_URL__` (set by Electron/Tauri hosts)
2) `public/config.json` (purist client)
3) `http://127.0.0.1:7811` in dev only

## Host integration notes

- Electron/Tauri should set `window.__OMNISYSTEM_API_URL__` via their preload/initialization hooks.
- The purist client should edit `public/config.json` (or provide its own) to point at the daemon.
- The shared API helper lives at `apps/desktop/shared/api.js` and is imported by this UI.

## Helper script

`scripts/desktop_dev.sh` starts the API server, the UI dev server, and the Electron host together.
