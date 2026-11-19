"""Compose action decisions with the existing local runtime readers."""

from functools import partial

from jarvos.governance import allowlist
from jarvos.governance.kernel import action_gate
from jarvos.infrastructure.storage.allowlist import load_allowlist
from jarvos.infrastructure.storage.mode_state import get_mode
from jarvos.infrastructure.storage.policy_packs import load_active_pack
from jarvos.infrastructure.storage.reputation import get_site, upsert_site


def is_allowed(method: str, url: str) -> bool:
    return allowlist.is_allowed(method, url, load_allowlist())


def _create_site(domain: str) -> dict:
    return upsert_site(domain, {})


inputs = action_gate.ActionGateInputs(
    get_mode=get_mode,
    get_site=get_site,
    create_site=_create_site,
    load_active_pack=load_active_pack,
    is_allowed=is_allowed,
)
evaluate_action = partial(action_gate.evaluate_action, inputs=inputs)
evaluate_airlock_action = partial(action_gate.evaluate_airlock_action, inputs=inputs)
