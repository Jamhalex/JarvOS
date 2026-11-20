"""Connect heartbeat orchestration to the local runtime state file."""

from functools import partial

from tests.helpers.legacy.heartbeat import run_heartbeat as run_once
from jarvos.infrastructure.storage.heartbeat_state import load_state, persist_state


run_heartbeat = partial(run_once, load_state=load_state, persist_state=persist_state)
