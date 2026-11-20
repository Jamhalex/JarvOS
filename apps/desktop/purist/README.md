# JarvOS Desktop - Purist (daemon + thin client)

> Historical desktop prototype, outside the v0.1.0 release profile. See the [release boundary](../../../docs/architecture/RELEASE_BOUNDARY.md).

This option runs the API server as a user systemd service and uses a thin web UI
that connects to an existing API URL.

## Daemon install (user service)

```bash
./apps/desktop/purist/daemon/install_daemon.sh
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

The shared UI lives in `apps/desktop/ui`.

```bash
cd apps/desktop/ui
npm install
npm run dev
```

Edit `apps/desktop/ui/public/config.json` to point at the daemon API URL.

## Notes

- API must be reachable on localhost with TLS.
- Use the Settings panel to update API URL if running on a non-default port.
