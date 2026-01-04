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

## Como correr backend + frontend
Backend:

```bash
OMNISYSTEM_EXPERIMENT=frankenstein .venv/bin/python -m omnisystem.tools.lab_server
```

Frontend:

```bash
cd desktop/ui && VITE_OMNISYSTEM_API_URL=http://127.0.0.1:8000 npm run dev
```
