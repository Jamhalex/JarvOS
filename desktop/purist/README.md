# JarvOS Desktop - Purist (daemon + thin client)

This option runs the API server as a user systemd service and uses a thin web UI
that connects to an existing API URL.

## Daemon install (user service)

```bash
./desktop/purist/daemon/install_daemon.sh
systemctl --user status jarvos-api.service
```

Logs:

```bash
journalctl --user -u jarvos-api.service -f
```

Stop/start:

```bash
systemctl --user stop jarvos-api.service
systemctl --user start jarvos-api.service
```

Edit config in `~/.config/jarvos/daemon.env` and restart the service.

## Client UI

```bash
cd desktop/purist/client
npm install
npm run dev
```

The client reads:

- `public/config.json` at runtime
- `VITE_OMNISYSTEM_API_URL` at build time
- `localStorage` overrides from the Settings panel

## Notes

- API must be reachable on localhost with TLS.
- Use the Settings panel to update API URL if running on a non-default port.
