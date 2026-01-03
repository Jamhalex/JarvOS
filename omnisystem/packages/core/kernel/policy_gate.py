from typing import Dict, Iterable, Optional


class PolicyGate:
    def __init__(self, state_definitions: Dict[str, dict]):
        self.state_definitions = state_definitions

    def enforce_action(self, state: str, action: str) -> None:
        definition = self._definition(state)
        self._enforce(
            item=action,
            allowed=definition.get("allowed_actions"),
            denied=definition.get("denied_actions"),
            kind="action",
            state=state,
        )

    def enforce_read(self, state: str, data_type: str) -> None:
        definition = self._definition(state)
        self._enforce(
            item=data_type,
            allowed=definition.get("allowed_reads"),
            denied=definition.get("denied_reads"),
            kind="read",
            state=state,
        )

    def _definition(self, state: str) -> dict:
        if state not in self.state_definitions:
            raise PermissionError(f"Unknown state '{state}' for policy enforcement")
        return self.state_definitions[state]

    def _enforce(
        self,
        item: str,
        allowed: Optional[Iterable[str]],
        denied: Optional[Iterable[str]],
        kind: str,
        state: str,
    ) -> None:
        denied_set = set(denied or [])
        if item in denied_set:
            raise PermissionError(f"{kind} '{item}' denied in state '{state}'")
        allowed_set = set(allowed or [])
        if allowed_set and item not in allowed_set:
            raise PermissionError(f"{kind} '{item}' not allowed in state '{state}'")
