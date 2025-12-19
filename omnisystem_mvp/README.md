# Omnisystem MVP

Local MVP with SQLite, Flask API, and a calm CLI.

## Run
```
python3 app.py
```

## OmniShell
```
python3 omnishell.py
```

## Validate extension → core
1. Start server: `python3 app.py`
2. Load the extension in the browser.
3. Browse YouTube for 30–60 seconds.
4. In another terminal, run:
```
curl -sS -X POST http://127.0.0.1:7331/interact \
  -H 'Content-Type: application/json' \
  -d '{"input":"today"}'
```
5. Confirm time-based domains and attention alerts show up.

## Troubleshooting
- If the extension cannot reach `http://127.0.0.1:7331`, confirm the server is running.
- Ensure the extension has host permissions for `127.0.0.1`.
- Some browsers restrict localhost fetch for extensions; if so, re-check permissions and reload.
- Fallback still works: the extension continues with local storage when core is offline.

## Endpoints
- POST `/event` stores events
- POST `/journal` stores free text
- POST `/interact` returns a calm response from JarvOS mock and logs audit
- GET `/morning` returns a short summary

## Notes
- Uses local SQLite at `data/omnisystem.db`
- Flask is required for `app.py`
