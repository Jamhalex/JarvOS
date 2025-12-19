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

## Endpoints
- POST `/event` stores events
- POST `/journal` stores free text
- POST `/interact` returns a calm response from JarvOS mock and logs audit
- GET `/morning` returns a short summary

## Notes
- Uses local SQLite at `data/omnisystem.db`
- Flask is required for `app.py`
