# JarvOS Desktop UI

This is the shared Vite + React UI used by Electron, Tauri 2, and the purist client.

## Run in browser

```bash
cd desktop/ui
npm install
npm run dev
```

## Dev hosting (Vite + Tauri)

If you see `403 Restricted – request url is outside of Vite serving allow list`,
it usually means the UI is being loaded from `file://` or the Vite allowlist is
too narrow. In dev, the UI must be served from `http://localhost:5173` (or the
active Vite port), and Vite is configured to only allow the UI, desktop, and
shared directories.

For Tauri dev, use:

```bash
cd desktop/tauri2
npm run dev
```

By default the UI uses:

1) `VITE_OMNISYSTEM_API_URL` (Vite env)
2) `http://127.0.0.1:8000` fallback (lab server default)

For local dev, `desktop/ui/.env.development` already sets the default URL.
Override with `desktop/ui/.env.development.local` if needed.

## Host integration notes

- The shared API helper lives at `desktop/shared/api.js` and is imported by this UI.
- In experiments, the UI reads only the Vite env + fallback; host overrides are not applied automatically.

## Helper script

`scripts/desktop_dev.sh` starts the API server, the UI dev server, and the Electron host together.
