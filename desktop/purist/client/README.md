# JarvOS Purist Client

The purist client now uses the shared UI in `desktop/ui`.

## Run the UI

```bash
cd desktop/ui
npm install
npm run dev
```

Edit `desktop/ui/public/config.json` to point at the daemon API URL, for example:

```json
{
  "apiUrl": "https://127.0.0.1:7811"
}
```

This keeps the systemd service and installer intact while using the shared UI.
