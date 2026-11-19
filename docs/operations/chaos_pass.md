# Chaos Pass (Minimal)

This repo includes deterministic unit tests that simulate common failure modes for the state machine:

- Event replay with the same `event_id` multiple times.
- Crash after staging pending effects but before commit.
- Replay after `ERROR_SAFE`.
- Replay after `PAUSED`.

These tests assert no duplicate transitions, no duplicate side-effects, and no misleading audit records.
