# JarvOS State Machine Contract

## Processing an event
- An event is processed only via `StateMachine.apply_event(...)` or `StateMachine.apply_proposed_event(...)`.
- Processing includes: validation, guard checks, transition, effect staging, audit record, and snapshot persistence.
- `event_id` is mandatory for all external actors (user, agent). System-internal events may be assigned an id.

## Idempotency and duplicates
- The state machine keeps a persistent `event_dedup_index` in the snapshot.
- If an `event_id` was already processed, the cached result snapshot is returned.
- Duplicate events do not create additional transitions, audit records, or side-effects.

## Terminal states
- `REVOKED` and `ERROR_SAFE` are terminal. No forward operational transitions occur from these states.

## Replay semantics
- Replay is permitted only for the same `event_id` and returns the cached snapshot.
- Replay does not re-run side effects.

## Hard invariants
- No state transition without a validated event and passing guards.
- No state entry without consent receipt, scope, purpose, and retention.
- `REVOKED` blocks all actions except `audit_read`.
- `PAUSED` requires explicit human action to resume.
- `ERROR_SAFE` blocks operational actions until rollback or human intervention.
- No side-effect commit without consent and policy gate passing.

## Actor authority
- `actor_type=user`: human authority required for `pause_system`, `resume_system`, `revoke_consent`.
- `actor_type=agent`: event proposer only, never a direct executor.
- `actor_type=system`: internal safety and recovery events only.
