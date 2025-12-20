# Omnisystem MVP

Local MVP with SQLite, Flask API, and a calm CLI.

## Run
```
python3 app.py
```

## Open the app
Visit: `http://127.0.0.1:7331`

## Phone on LAN (Android)
1. Ensure the phone and computer are on the same Wi-Fi.
2. Open `http://<LAN_IP>:7331` from the phone browser.
3. Use browser menu -> "Add to Home screen" to install the PWA.

## OmniShell
```
python3 omnishell.py
```

## Validate Agent Smith -> Data Core
1. Start server: `python3 app.py`
2. Load Agent Smith in the browser.
3. Browse YouTube for 30-60 seconds.
4. In another terminal, run:
```
curl -sS -X POST http://127.0.0.1:7331/interact \
  -H 'Content-Type: application/json' \
  -d '{"input":"today"}'
```
5. Confirm time-based domains and attention alerts show up.

## Quick UI test
1. Start server: `python3 app.py`
2. Open the UI: `http://127.0.0.1:7331`
3. Confirm morning text appears.
4. Type a journal line and confirm a response appears.
5. Press Semana / Patrones / Por que.
6. Press Borrar todo, then Confirmar (Irreversible), then check Recibos.

## Troubleshooting
- If Agent Smith cannot reach `http://127.0.0.1:7331`, confirm the server is running.
- Ensure Agent Smith has host permissions for `127.0.0.1`.
- Some browsers restrict localhost fetch for Agent Smith; if so, re-check permissions and reload.
- Fallback still works: Agent Smith continues with local storage when core is offline.
- Delete-all receipts are written to `receipts.log` in this folder.
- If no time-based data appears, verify TIME_UPDATE events are arriving in the DB (try `/events?limit=50`).

## Endpoints
- POST `/event` stores events
- POST `/journal` stores free text
- POST `/interact` returns a calm response from JarvOS Reasoning v1 and logs audit
- GET `/morning` returns a short summary

## JarvOS Reasoning v1
- Reasons only from local events, time windows, repetition, explicit rules, and explicit user commands.
- Produces structured reasoning objects first; language rendering happens only at the final step.
- Never predicts, motivates, moralizes, or infers psychology.
- No global learning or external data: all reasoning is local and deterministic.

## Notes
- Uses local SQLite at `data/omnisystem.db`
- Flask is required for `app.py`
