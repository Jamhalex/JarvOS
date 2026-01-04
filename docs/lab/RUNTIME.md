# JarvOS Lab Runtime (Frankenstein)

Frankenstein es el perfil de runtime de laboratorio para JarvOS. Es la base
permanente del branch `laboratory` y el punto de partida para nuevos
experimentos.

## Definiciones
- OmniSystem: el sistema completo y su ecosistema de componentes.
- JarvOS: el runtime central (orquestacion, PolicyGate, kill switch, routing).
- DataCore: almacenamiento y timeline JSONL, snapshot y bus de estado.
- AgentSmith: capa de ingesta y simulacion de sensores.
- Frankenstein: el modo laboratorio de JarvOS (Lab Runtime), con stress harness,
  auditoria activa y controles de seguridad.

## Endpoints del Lab Runtime
- `GET /health`: salud basica del runtime.
- `GET /api/status`: estado operativo, kill switch, llm_status, timeline y modos.
- `GET /api/commands`: catalogo de comandos disponibles.
- `POST /api/command`: ejecuta un comando con PolicyGate.
- `POST /api/stress`: stress harness controlado.
- `GET /api/timeline`: timeline reciente (DataCore).
- `GET /api/search`: busqueda en timeline (DataCore).
- `POST /api/agent/ingest`: ingesta simulada (AgentSmith).
- `GET /api/modes`: modos activos y streaks.
- `POST /api/modes`: actualiza modos/streaks.
- `POST /api/kill`: kill switch on/off (con policy).
- `GET /api/llm/status`: estado de ruteo LLM.

## Presence (JarvOS Voice + Orb)
`GET /api/status` incluye `presence` con un snapshot determinista de estado.

```json
{
  "presence": {
    "orb_state": "idle | active | thinking | listening | error_safe | locked | stressed",
    "voice": {
      "line": "Modo seguro activo. Operando con cautela.",
      "tone": "calm | alert | neutral | focused",
      "should_speak": true
    },
    "tags": ["limits_ok"]
  }
}
```

Reglas:
- La orb se deriva solo de `status.presence.orb_state`.
- La voz se deriva de `status.presence.voice` y es auditable.

## Verificación

### Backend tests

- `.venv/bin/python -m pytest -q omnisystem/tests/unit/test_presence_contract.py`
- `.venv/bin/python -m pytest -q`

### Frontend smoke check

- `cd desktop/ui && npm install && npm run dev`
- Checklist: se ve la línea de voz, cambia al refrescar `status`, orb refleja `status.presence.orb_state`.

## Como correr backend + frontend
Backend:

```bash
OMNISYSTEM_EXPERIMENT=frankenstein .venv/bin/python -m omnisystem.tools.lab_server
```

Frontend:

```bash
cd desktop/ui && VITE_OMNISYSTEM_API_URL=http://127.0.0.1:8000 npm run dev
```
