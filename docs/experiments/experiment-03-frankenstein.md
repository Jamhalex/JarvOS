# experiment-03-frankenstein

## Proposito
Explorar los limites del sistema en modo laboratorio, activando herramientas CLI y LLMs locales,
provocando fallos controlados, midiendo latencia, fallos y concurrencia, sin tocar release/mvp-openhouse.

## Que se habilita
- Frankenstein Mode: `OMNISYSTEM_EXPERIMENT=frankenstein`.
- CLI directa: `python -m omnisystem.tools.frankenstein`.
- Propuestas LLM locales (solo si Ollama esta disponible).
- Instrumentacion ligera de eventos y fallos en `sandbox/frankenstein_metrics.jsonl`.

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
- Revisar `sandbox/frankenstein_metrics.jsonl` para fallos y latencias.
- Documentar cualquier ruptura con contexto (evento, latencia, motivo).
