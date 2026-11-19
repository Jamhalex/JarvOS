"""Action registry for the JarvOS heartbeat runtime."""

from typing import Callable, Dict, List, Optional


ActionHandler = Callable[[dict, dict], dict]


class ActionRegistry:
    """Minimal action registry for mapping action names to callables."""

    def __init__(self) -> None:
        self._actions: Dict[str, ActionHandler] = {}
        self._descriptions: Dict[str, str] = {}

    def register(self, name: str, handler: ActionHandler, description: str = "") -> None:
        """Register an action handler by name."""
        key = name.upper()
        self._actions[key] = handler
        if description:
            self._descriptions[key] = description

    def get(self, name: str) -> Optional[ActionHandler]:
        """Return a handler for the action name if present."""
        return self._actions.get(name.upper())

    def list_actions(self) -> List[str]:
        """List registered action names."""
        return sorted(self._actions.keys())

    def list_action_info(self) -> List[Dict[str, str]]:
        """List registered action names with descriptions."""
        info: List[Dict[str, str]] = []
        for name in self.list_actions():
            info.append({"name": name, "description": self._descriptions.get(name, "")})
        return info

    def execute(self, name: str, intent: dict, context: dict) -> dict:
        """Execute a registered action or return a refusal payload."""
        handler = self.get(name)
        if handler is None:
            return {"ok": False, "reason": "Unknown action"}
        return handler(intent, context)


def build_help_action(registry: "ActionRegistry") -> ActionHandler:
    """Build a help action that lists registry tools and descriptions."""

    def _help(_: dict, __: dict) -> dict:
        info = registry.list_action_info()
        lines = []
        for entry in info:
            name = entry["name"]
            description = entry["description"]
            if description:
                lines.append(f"{name}: {description}")
            else:
                lines.append(f"{name}:")
        return {"ok": True, "output": "\n".join(lines), "output_json": info}

    return _help
