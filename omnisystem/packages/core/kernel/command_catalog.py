from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from omnisystem.packages.core.kernel.names import CORE, INGESTOR, STORAGE


@dataclass(frozen=True)
class CommandDef:
    id: str
    name: str
    component: str
    description: str
    args_schema: Dict[str, Dict[str, Any]]
    safety: Dict[str, Any]
    maps_to: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "component": self.component,
            "description": self.description,
            "args_schema": self.args_schema,
            "safety": self.safety,
            "maps_to": self.maps_to,
        }


def _command_defs() -> List[CommandDef]:
    return [
        CommandDef(
            id="jarvos.wake",
            name="JarvOS: Wake",
            component=CORE,
            description="Set JarvOS to active mode.",
            args_schema={},
            safety={"requires_confirmation": False, "irreversible": False, "dry_run_supported": True},
            maps_to={"method": "POST", "path": "/api/modes", "handler": "jarvos_wake"},
        ),
        CommandDef(
            id="jarvos.sleep",
            name="JarvOS: Sleep",
            component=CORE,
            description="Set JarvOS to standby mode.",
            args_schema={},
            safety={"requires_confirmation": False, "irreversible": False, "dry_run_supported": True},
            maps_to={"method": "POST", "path": "/api/modes", "handler": "jarvos_sleep"},
        ),
        CommandDef(
            id="jarvos.pause",
            name="JarvOS: Pause",
            component=CORE,
            description="Pause the system safely (kill switch).",
            args_schema={},
            safety={"requires_confirmation": True, "irreversible": False, "dry_run_supported": True},
            maps_to={"method": "POST", "path": "/api/kill", "handler": "jarvos_pause"},
        ),
        CommandDef(
            id="jarvos.status",
            name="JarvOS: Status",
            component=CORE,
            description="Fetch current system status snapshot.",
            args_schema={},
            safety={"requires_confirmation": False, "irreversible": False, "dry_run_supported": True},
            maps_to={"method": "GET", "path": "/api/status", "handler": "jarvos_status"},
        ),
        CommandDef(
            id="jarvos.intent",
            name="JarvOS: Intent",
            component=CORE,
            description="Generate a safe intent proposal (no irreversible actions).",
            args_schema={
                "intent": {"type": "string", "default": "", "required": True},
                "route": {"type": "string", "default": ""},
                "model": {"type": "string", "default": ""},
            },
            safety={"requires_confirmation": False, "irreversible": False, "dry_run_supported": True},
            maps_to={"method": "POST", "path": "/api/intent", "handler": "jarvos_intent"},
        ),
        CommandDef(
            id="datacore.timeline",
            name="DataCore: Timeline",
            component=STORAGE,
            description="Query timeline events.",
            args_schema={"limit": {"type": "number", "default": 50}},
            safety={"requires_confirmation": False, "irreversible": False, "dry_run_supported": True},
            maps_to={"method": "GET", "path": "/api/timeline", "handler": "datacore_timeline"},
        ),
        CommandDef(
            id="datacore.search",
            name="DataCore: Search",
            component=STORAGE,
            description="Search timeline entries.",
            args_schema={
                "q": {"type": "string", "default": "", "required": True},
                "limit": {"type": "number", "default": 50},
            },
            safety={"requires_confirmation": False, "irreversible": False, "dry_run_supported": True},
            maps_to={"method": "GET", "path": "/api/search", "handler": "datacore_search"},
        ),
        CommandDef(
            id="datacore.moment",
            name="DataCore: Moment",
            component=STORAGE,
            description="Fetch a timeline moment snapshot.",
            args_schema={"ts": {"type": "string", "default": "", "required": True}},
            safety={"requires_confirmation": False, "irreversible": False, "dry_run_supported": True},
            maps_to={"method": "GET", "path": "/api/moment", "handler": "datacore_moment"},
        ),
        CommandDef(
            id="datacore.jump_view",
            name="DataCore: Jump View",
            component=STORAGE,
            description="Jump timeline view to a timestamp (read-only).",
            args_schema={"ts": {"type": "string", "default": ""}},
            safety={"requires_confirmation": False, "irreversible": False, "dry_run_supported": True},
            maps_to={"method": "POST", "path": "/api/jump", "handler": "datacore_jump"},
        ),
        CommandDef(
            id="datacore.clear_memory",
            name="DataCore: Clear Memory",
            component=STORAGE,
            description="Request a soft memory clear (confirmation required).",
            args_schema={},
            safety={"requires_confirmation": True, "irreversible": False, "dry_run_supported": True},
            maps_to={"method": "POST", "path": "/api/memory/clear", "handler": "datacore_clear_memory"},
        ),
        CommandDef(
            id="agentsmith.ingest_sim",
            name="AgentSmith: Ingest Simulation",
            component=INGESTOR,
            description="Simulate ingest events into the timeline.",
            args_schema={
                "category": {"type": "string", "default": "navigation"},
                "count": {"type": "number", "default": 1},
            },
            safety={"requires_confirmation": False, "irreversible": False, "dry_run_supported": True},
            maps_to={"method": "POST", "path": "/api/agent/ingest", "handler": "agentsmith_ingest"},
        ),
        CommandDef(
            id="agentsmith.sensors_sim",
            name="AgentSmith: Sensors Simulation",
            component=INGESTOR,
            description="Simulate sensor events (camera/audio/etc).",
            args_schema={
                "category": {"type": "string", "default": "camera"},
                "count": {"type": "number", "default": 1},
            },
            safety={"requires_confirmation": False, "irreversible": False, "dry_run_supported": True},
            maps_to={"method": "POST", "path": "/api/sensors/simulate", "handler": "agentsmith_sensors"},
        ),
        CommandDef(
            id="omnisystem.kill_on",
            name="OmniSystem: Kill On",
            component=CORE,
            description="Engage the kill switch.",
            args_schema={},
            safety={"requires_confirmation": True, "irreversible": False, "dry_run_supported": True},
            maps_to={"method": "POST", "path": "/api/kill", "handler": "omnisystem_kill_on"},
        ),
        CommandDef(
            id="omnisystem.kill_off",
            name="OmniSystem: Kill Off",
            component=CORE,
            description="Disengage the kill switch.",
            args_schema={},
            safety={"requires_confirmation": True, "irreversible": False, "dry_run_supported": True},
            maps_to={"method": "POST", "path": "/api/kill", "handler": "omnisystem_kill_off"},
        ),
        CommandDef(
            id="omnisystem.stress",
            name="OmniSystem: Stress",
            component=CORE,
            description="Run a bounded stress burst in the lab harness.",
            args_schema={
                "mode": {"type": "string", "default": "sequential"},
                "count": {"type": "number", "default": 12},
                "concurrency": {"type": "number", "default": 4},
            },
            safety={"requires_confirmation": False, "irreversible": False, "dry_run_supported": True},
            maps_to={"method": "POST", "path": "/api/stress", "handler": "omnisystem_stress"},
        ),
        CommandDef(
            id="omnisystem.llm_status",
            name="OmniSystem: LLM Status",
            component=CORE,
            description="Fetch LLM routing status.",
            args_schema={},
            safety={"requires_confirmation": False, "irreversible": False, "dry_run_supported": True},
            maps_to={"method": "GET", "path": "/api/llm/status", "handler": "omnisystem_llm_status"},
        ),
    ]


def list_commands() -> List[Dict[str, Any]]:
    return [command.to_dict() for command in _command_defs()]


def resolve_command(command_id: str) -> Optional[CommandDef]:
    for command in _command_defs():
        if command.id == command_id:
            return command
    return None


def _normalize_args(args_schema: Dict[str, Dict[str, Any]], args: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    payload = args if isinstance(args, dict) else {}
    normalized: Dict[str, Any] = {}
    for key, schema in args_schema.items():
        if key in payload:
            normalized[key] = payload[key]
        elif "default" in schema:
            normalized[key] = schema["default"]
    return normalized


def _missing_required(args_schema: Dict[str, Dict[str, Any]], args: Dict[str, Any]) -> List[str]:
    missing = []
    for key, schema in args_schema.items():
        if schema.get("required") and key not in args:
            missing.append(key)
    return missing


def execute_command(
    command_id: str,
    args: Optional[Dict[str, Any]],
    dry_run: bool,
    context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    command = resolve_command(command_id)
    if not command:
        return {"ok": False, "outcome": "error", "error": "Unknown command"}
    normalized_args = _normalize_args(command.args_schema, args)
    missing = _missing_required(command.args_schema, normalized_args)
    if missing:
        return {
            "ok": False,
            "outcome": "error",
            "error": f"Missing required args: {', '.join(missing)}",
        }
    handlers = (context or {}).get("handlers") or {}
    handler_name = command.maps_to.get("handler")
    handler = handlers.get(handler_name)
    if not handler:
        return {"ok": False, "outcome": "error", "error": "Handler not available"}
    result = handler(normalized_args, dry_run, context or {})
    if not isinstance(result, dict):
        result = {"result": result}
    if "ok" not in result:
        result["ok"] = True
    if "outcome" not in result:
        result["outcome"] = "ok" if result.get("ok") else "error"
    result.setdefault("result", {})
    result.setdefault("args", normalized_args)
    return result
