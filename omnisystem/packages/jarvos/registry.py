"""Action registry for the JarvOS heartbeat runtime."""

from typing import Callable, Dict, List, Optional


ActionHandler = Callable[[dict, dict], dict]


class ActionRegistry:
    """Minimal action registry for mapping action names to callables."""

    def __init__(self) -> None:
        self._actions: Dict[str, ActionHandler] = {}

    def register(self, name: str, handler: ActionHandler) -> None:
        """Register an action handler by name."""
        self._actions[name.upper()] = handler

    def get(self, name: str) -> Optional[ActionHandler]:
        """Return a handler for the action name if present."""
        return self._actions.get(name.upper())

    def list_actions(self) -> List[str]:
        """List registered action names."""
        return sorted(self._actions.keys())

    def execute(self, name: str, intent: dict, context: dict) -> dict:
        """Execute a registered action or return a refusal payload."""
        handler = self.get(name)
        if handler is None:
            return {"ok": False, "reason": "Unknown action"}
        return handler(intent, context)
