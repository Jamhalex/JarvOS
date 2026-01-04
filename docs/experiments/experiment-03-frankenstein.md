# experiment-03-frankenstein

> Nota: este experimento se migro a `docs/lab/RUNTIME.md` como base permanente
> del branch `laboratory`. Este documento se mantiene solo como historial.

## Proposito
Explorar los limites del sistema en modo laboratorio, activando herramientas CLI y LLMs locales,
provocando fallos controlados, midiendo latencia, fallos y concurrencia, sin tocar release/mvp-openhouse.

## Que se habilita
- Frankenstein Mode: `OMNISYSTEM_EXPERIMENT=frankenstein`.
- CLI directa: `python -m omnisystem.tools.frankenstein`.
- Propuestas LLM locales (solo si Ollama esta disponible).
- Instrumentacion ligera de eventos y fallos en `sandbox/logs/frankenstein.jsonl`.
- Frankenstein DataCore: JSONL auditado en `sandbox/data_core/`.

## Que se considera "romper" y como medirlo
- Errores de transicion o eventos invalidos: medidos en la tasa de fallos.
- Latencia por evento: `latency_ms` por comando o evento de caos.
- Concurrencia: `in_flight` y `concurrency` en eventos de caos.
- Estado inconsistente o bloqueado: detectar via `status` y auditoria.
- Outbox creciendo sin ejecutar: `outbox_size`.
- Rollbacks/compensaciones: `rollbacks`.

## Kill switches
- `OMNISYSTEM_KILL_SWITCH=1` fuerza `PAUSED`, bloquea ejecucion y detiene runners.
- La CLI y el core registran el kill switch en auditoria.

## Checklist de seguridad minima
- Verificar `OMNISYSTEM_EXPERIMENT=frankenstein` antes de generar propuestas LLM.
- No ejecutar acciones irreversibles sin `--confirm`.
- Mantener la auditoria activa (audit.jsonl).
- Revisar `sandbox/logs/frankenstein.jsonl` para fallos y latencias.
- Documentar cualquier ruptura con contexto (evento, latencia, motivo).

## Overload Cards (capas activas)
### A) AgentSmith (recolector)
- Captura simulada de navegacion/archivos/media.
- Ingesta normalizada: `source`, `type`, `confidence`, `payload_min`, `ts`.
- Endpoint: `POST /api/agent/ingest`.

### B) Sensores multimodales (stubs)
- Audio: enviar transcript simulado.
- Camera: frame stub con `face_id` local por sesion (sin biometria real).
- Guardado de archivos/fotos: stubs en `sandbox/data/`.

### C) UI JarvOS Alive (Cockpit)
- Orb animada con estados: idle/listening/thinking/speaking/error_safe.
- Controles: Pause, Kill Switch, Clear Memory, Timeline Jump, Search, Nani, Streak.
- Panel para no tecnicos con estado y eventos recientes.

### Command Console
- Catalogo oficial de comandos (JarvOS/DataCore/AgentSmith/OmniSystem).
- Default seguro: `dry_run=true` desde UI.
- Live requiere toggle + confirmacion modal; comandos con `requires_confirmation` se bloquean sin confirmacion.
- Kill switch bloquea ejecucion (solo status permitido).

### Cinematic Mode (Jarvis-style)
- ORB grande con presencia emocional simple (idle/listening/thinking/stressed/locked/error_safe).
- Lineas cortas estilo JarvOS (no logs tecnicos).
- Input dominante: "JarvOS, ..." -> `POST /api/say`.
- Default seguro: `dry_run=true`, no acciones irreversibles.

### D) Timeline / "volver en el tiempo"
- DataCore registra `state_snapshot`, `audit_log`, `agent_events`.
- Solo vista: `POST /api/jump` fija modo lectura.

### E) LLM Orchestration (local-first)
- Routing simple: `fast` vs `deep`.
- Seleccion de modelo: `ollama/<model>` si disponible, fallback si no.
- Endpoint: `GET /api/llm/status`.

### F) Modos especiales
- Nani Mode: explicativo y cauteloso ante ambiguedad.
- Streak Mode: contador diario simulado en DataCore.

## Como probar manualmente
- Todo en uno (recomendado):
  `./run-jarvos.sh`
- Backend (manual):
  `OMNISYSTEM_EXPERIMENT=frankenstein .venv/bin/python -m omnisystem.tools.lab_server`
- Frontend (manual):
  `cd desktop/ui && npm install && npm run dev`
- Vite env:
  `desktop/ui/.env.development` ya apunta a `http://127.0.0.1:8000`.
  Usa `desktop/ui/.env.development.local` si necesitas otro puerto.
- Curl:
  `curl -s http://127.0.0.1:8000/health`
  `curl -s -X POST http://127.0.0.1:8000/api/intent -H 'Content-Type: application/json' -d '{"intent":"diagnostica estado y propone pasos seguros"}'`

## Endpoints (Frankenstein Lab Server)
- `GET /health`
- `GET /api/status`
- `GET /api/audit`
- `GET /api/effects`
- `POST /api/intent`
- `GET /api/presence`
- `POST /api/say`
- `GET /api/commands`
- `POST /api/command`
- `POST /api/agent/ingest`
- `POST /api/sensors/simulate`
- `GET /api/timeline?from=&to=&limit=`
- `GET /api/moment?ts=`
- `POST /api/jump`
- `GET /api/search?q=&limit=`
- `GET/POST /api/modes`
- `GET /api/llm/status`
- `POST /api/kill`
- `POST /api/memory/clear`
- `POST /api/stress`

## Curl ejemplos (nuevos)
- Catalogo de comandos:
  `curl -s http://127.0.0.1:8000/api/commands`
- Ejecutar comando (dry-run):
  `curl -s -X POST http://127.0.0.1:8000/api/command -H 'Content-Type: application/json' -d '{"command_id":"jarvos.status","args":{},"dry_run":true}'`
- Presence:
  `curl -s http://127.0.0.1:8000/api/presence`
- JarvOS Say (dry-run por defecto):
  `curl -s -X POST http://127.0.0.1:8000/api/say -H 'Content-Type: application/json' -d '{"text":"JarvOS, despierta","dry_run":true}'`
- Ingesta AgentSmith:
  `curl -s -X POST http://127.0.0.1:8000/api/agent/ingest -H 'Content-Type: application/json' -d '{"simulate":true,"category":"navigation","count":1}'`
- Timeline:
  `curl -s "http://127.0.0.1:8000/api/timeline?limit=5"`
- Momento:
  `curl -s "http://127.0.0.1:8000/api/moment?ts=2024-01-01T00:00:00+00:00"`
- Jump (solo vista):
  `curl -s -X POST http://127.0.0.1:8000/api/jump -H 'Content-Type: application/json' -d '{"ts":"2024-01-01T00:00:00+00:00"}'`
- Search:
  `curl -s "http://127.0.0.1:8000/api/search?q=agent_smith&limit=5"`
- Modes:
  `curl -s http://127.0.0.1:8000/api/modes`
  `curl -s -X POST http://127.0.0.1:8000/api/modes -H 'Content-Type: application/json' -d '{"nani_mode":true}'`
- LLM status:
  `curl -s http://127.0.0.1:8000/api/llm/status`
- Kill switch:
  `curl -s -X POST http://127.0.0.1:8000/api/kill -H 'Content-Type: application/json' -d '{"enabled":true}'`
- Clear Memory (simulado):
  `curl -s -X POST http://127.0.0.1:8000/api/memory/clear -H 'Content-Type: application/json' -d '{}'`
- Stress burst:
- Stress burst (sequential):
  `curl -s -X POST http://127.0.0.1:8000/api/stress -H 'Content-Type: application/json' -d '{"mode":"sequential","count":18}'`
- Stress burst (concurrent):
  `curl -s -X POST http://127.0.0.1:8000/api/stress -H 'Content-Type: application/json' -d '{"mode":"concurrent","count":30,"concurrency":6}'`

## Stress overload policy
- Umbral: `OMNISYSTEM_STRESS_THRESHOLD` (default 6).
- Si `queue_depth` >= umbral:
  - `outcome=degraded`
  - `llm_used=fallback`
  - `detail.degrade_reason="overload"`
