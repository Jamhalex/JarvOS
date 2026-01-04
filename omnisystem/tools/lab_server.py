import json
import os
import re
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List
from urllib.parse import parse_qs, urlparse

from omnisystem.packages.core.experiments.frankenstein import kill_switch_engaged
from omnisystem.packages.core.experiments.frankenstein_data_core import (
    append_event,
    get_moment,
    load_modes,
    load_streaks,
    query_timeline,
    record_streak_activity,
    search_timeline,
    update_modes,
    write_snapshot,
)
from omnisystem.packages.core.kernel.command_catalog import (
    execute_command,
    list_commands,
    resolve_command,
)
from omnisystem.packages.core.kernel.names import (
    CORE,
    INGESTOR,
    PRODUCT,
    add_system_component,
    canonical_component,
)
from omnisystem.packages.core.kernel.presence import compute_presence
from omnisystem.packages.core.kernel.policy_gate import PolicyGate
from omnisystem.packages.jarvos.frankenstein_llm import build_llm_status
from omnisystem.tools.frankenstein import run_intent

HOST = os.environ.get("OMNISYSTEM_LAB_HOST", "127.0.0.1")
try:
    PORT = int(os.environ.get("OMNISYSTEM_LAB_PORT", "8000"))
except ValueError:
    PORT = 8000
MAX_INTENT_CHARS = 2000
SESSION_SEED = uuid.uuid4().hex[:8]
LAST_LLM: Dict[str, str] = {"provider": "fallback", "model": "fallback", "route": ""}
VIEW_MODE: Dict[str, str] = {"ts": "", "mode": "live"}
POWER_MODE: Dict[str, str] = {"mode": "active", "updated_at": ""}
LAST_OUTCOME: Dict[str, str] = {"value": "ok"}
IN_FLIGHT_LOCK = threading.Lock()
IN_FLIGHT = 0
OVERLOAD_THRESHOLD = int(os.environ.get("OMNISYSTEM_STRESS_THRESHOLD", "6"))
LAB_RUNTIME_NAME = "Frankenstein"

FRANKENSTEIN_STATE_DEFINITIONS = {
    "OPERATIONAL": {
        "allowed_actions": {
            "intent_request",
            "ingest_event",
            "jump_timeline",
            "toggle_mode",
            "toggle_kill_switch",
            "clear_memory",
            "stress_burst",
            "command_invoke",
        },
        "denied_actions": {"execute_action"},
        "allowed_reads": {
            "status",
            "audit_log",
            "agent_events",
            "state_snapshot",
            "timeline",
            "modes",
            "llm_status",
            "search",
        },
        "denied_reads": set(),
    },
    "ERROR_SAFE": {
        "allowed_actions": {
            "intent_request",
            "ingest_event",
            "jump_timeline",
            "toggle_mode",
            "stress_burst",
            "command_invoke",
        },
        "denied_actions": {"execute_action", "clear_memory"},
        "allowed_reads": {
            "status",
            "audit_log",
            "agent_events",
            "state_snapshot",
            "timeline",
            "modes",
            "llm_status",
            "search",
        },
        "denied_reads": set(),
    },
    "PAUSED": {
        "allowed_actions": {"toggle_kill_switch", "jump_timeline", "toggle_mode", "command_invoke"},
        "denied_actions": {"intent_request", "ingest_event", "clear_memory"},
        "allowed_reads": {"status", "audit_log", "timeline", "modes", "llm_status"},
        "denied_reads": {"agent_events"},
    },
}

POLICY_GATE = PolicyGate(FRANKENSTEIN_STATE_DEFINITIONS)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_frankenstein() -> bool:
    return os.environ.get("OMNISYSTEM_EXPERIMENT") == "frankenstein"


def _lab_runtime_fields() -> Dict[str, object]:
    return {"lab_runtime": LAB_RUNTIME_NAME}


def _policy_state() -> str:
    if kill_switch_engaged():
        return "PAUSED"
    if _is_frankenstein():
        return "ERROR_SAFE"
    return "OPERATIONAL"


def _audit_event(event: str, decision: str, actor: str, reason: str, data: object) -> Dict[str, object]:
    return append_event(
        {
            "event": event,
            "decision": decision,
            "actor": actor,
            "reason": reason,
            "payload": data,
        },
        kind="audit_log",
    )


def _ensure_policy(action: str = "", data_type: str = "") -> str:
    state = _policy_state()
    try:
        if action:
            POLICY_GATE.enforce_action(state, action)
        if data_type:
            POLICY_GATE.enforce_read(state, data_type)
    except PermissionError as exc:
        return str(exc)
    return ""


def _mark_request_start() -> int:
    global IN_FLIGHT
    with IN_FLIGHT_LOCK:
        IN_FLIGHT += 1
        return IN_FLIGHT


def _mark_request_end() -> None:
    global IN_FLIGHT
    with IN_FLIGHT_LOCK:
        IN_FLIGHT = max(0, IN_FLIGHT - 1)


def _current_in_flight() -> int:
    with IN_FLIGHT_LOCK:
        return IN_FLIGHT

def build_status_payload() -> Dict[str, object]:
    frankenstein = _is_frankenstein()
    if not POWER_MODE.get("updated_at"):
        POWER_MODE["updated_at"] = _now_iso()
    if frankenstein:
        state = "ERROR_SAFE"
        message = "Chaos mode active; safety envelope tightened."
        safety = "ATTENTION"
        doing = "Chaos sampling + edge stress tests"
        not_doing = ["Executing irreversible actions"]
        cannot_do = ["Bypassing safety gates", "Mutating core state"]
        pending_effects_count = 3
    else:
        state = "OPERATIONAL"
        message = "System idle; awaiting commands."
        safety = "SAFE"
        doing = "Monitoring status and capturing audit trail"
        not_doing = ["Executing effects"]
        cannot_do = ["Modifying core state"]
        pending_effects_count = 0
    if kill_switch_engaged():
        state = "PAUSED"
        message = "Kill switch active; system paused."
        safety = "PAUSED"
        doing = "Holding position; no effects."
        not_doing = ["Executing effects", "Ingesting new events"]
        cannot_do = ["Mutating core state"]
        pending_effects_count = 0
    modes = load_modes()
    streaks = load_streaks()
    llm_status = build_llm_status()
    recent = query_timeline(limit=5)

    payload = {
        "state": state,
        "message": message,
        "safety": safety,
        "doing": doing,
        "not_doing": not_doing,
        "cannot_do": cannot_do,
        "pending_effects_count": pending_effects_count,
        "pending_effects": build_effects_payload(3),
        "frankenstein_mode": frankenstein,
        "kill_switch": kill_switch_engaged(),
        "policy_state": _policy_state(),
        "llm_active": LAST_LLM.get("provider", "fallback"),
        "llm_model": LAST_LLM.get("model", "fallback"),
        "llm_route": LAST_LLM.get("route", ""),
        "llm_status": llm_status,
        "modes": modes,
        "streaks": streaks,
        "recent_events": recent,
        "view_mode": VIEW_MODE,
        "power_mode": POWER_MODE,
        "timestamp": _now_iso(),
        **_lab_runtime_fields(),
    }
    payload["presence"] = _build_presence_snapshot(
        {
            "state": state,
            "doing": doing,
            "pending_effects_count": pending_effects_count,
            "llm_route": LAST_LLM.get("route", ""),
            "llm_model": LAST_LLM.get("model", ""),
        }
    )
    return add_system_component(payload, CORE)


def build_audit_payload(limit: int = 20) -> List[Dict[str, object]]:
    frankenstein = _is_frankenstein()
    count = max(0, int(limit))
    now = datetime.now(timezone.utc)
    events = []
    for idx in range(count):
        stamp = (now - timedelta(minutes=idx * 3)).isoformat()
        if frankenstein:
            event = "CHAOS_PROBE"
            decision = "DEGRADE" if idx % 2 else "ALLOW"
            actor_id = "Frankenstein"
            reason = "Injecting turbulence to validate safeguards."
        else:
            event = "STATUS_CHECK"
            decision = "ALLOW"
            actor_id = CORE
            reason = "Routine monitoring pass."
        component = canonical_component(actor_id) or CORE
        events.append(
            add_system_component(
                {
                "ts": stamp,
                "event": event,
                "decision": decision,
                "actor": actor_id,
                "reason": reason,
                },
                component,
            )
        )
    return events


def build_effects_payload(limit: int = 20) -> List[Dict[str, object]]:
    frankenstein = _is_frankenstein()
    count = max(0, int(limit))
    if frankenstein:
        seed = [
            {"effect_id": "fx-chaos-01", "effect": "Reroute telemetry"},
            {"effect_id": "fx-chaos-02", "effect": "Throttle external IO"},
            {"effect_id": "fx-chaos-03", "effect": "Snapshot buffers"},
        ]
        return seed[:count]
    return []


def build_commands_payload() -> Dict[str, object]:
    return {"ok": True, "system": PRODUCT, "commands": list_commands()}


def build_presence_payload() -> Dict[str, object]:
    snapshot = _status_snapshot_minimal()
    presence = _build_presence_snapshot(snapshot)
    return {
        "ok": True,
        "system": PRODUCT,
        "component": CORE,
        "presence": presence,
        "status_snapshot": snapshot,
    }


def _status_snapshot_minimal() -> Dict[str, object]:
    state = _policy_state()
    doing = "Holding position; no effects." if kill_switch_engaged() else "Monitoring status."
    if state == "ERROR_SAFE":
        doing = "Chaos sampling + edge stress tests"
    return {
        "state": state,
        "doing": doing,
        "pending_effects_count": 3 if _is_frankenstein() else 0,
        "llm_route": LAST_LLM.get("route", ""),
        "llm_model": LAST_LLM.get("model", ""),
    }


def _build_presence_snapshot(
    snapshot: Dict[str, object],
    last_outcome: str = "",
    intent_in_progress: bool = False,
) -> Dict[str, object]:
    if intent_in_progress:
        snapshot = dict(snapshot)
        snapshot["intent_in_progress"] = True
    presence = compute_presence(
        snapshot=snapshot,
        in_flight=_current_in_flight(),
        overload=_current_in_flight() >= OVERLOAD_THRESHOLD,
        kill_switch=kill_switch_engaged(),
        last_outcome=last_outcome or LAST_OUTCOME.get("value", "ok"),
    )
    return presence


def _apply_presence(
    response: Dict[str, object],
    component: str,
    last_outcome: str,
    intent_in_progress: bool = False,
) -> Dict[str, object]:
    snapshot = _status_snapshot_minimal()
    presence = _build_presence_snapshot(
        snapshot,
        last_outcome=last_outcome,
        intent_in_progress=intent_in_progress,
    )
    response["presence"] = presence
    response["voice"] = presence["voice"]
    response["orb_state"] = presence["orb_state"]
    response["system"] = PRODUCT
    response["component"] = component
    LAST_OUTCOME["value"] = last_outcome
    return response

def _ensure_data_dir() -> str:
    base = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "sandbox", "data"))
    os.makedirs(base, exist_ok=True)
    return base


def _random_face_id() -> str:
    return f"face_{SESSION_SEED}_{uuid.uuid4().hex[:6]}"


def _write_stub_file(filename: str, content: str) -> str:
    base = _ensure_data_dir()
    safe_name = filename.replace("/", "_").replace("\\", "_") or f"stub_{uuid.uuid4().hex[:6]}.txt"
    path = os.path.join(base, safe_name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return path


def _mock_agent_event(category: str) -> Dict[str, object]:
    stamp = _now_iso()
    if category == "navigation":
        return add_system_component(
            {
            "source": "agent_smith",
            "type": "navigation",
            "confidence": 0.62,
            "payload_min": {
                "title": "Simulated research tab",
                "url": "https://example.com/frankenstein",
                "summary": "Landing page with experiment notes.",
            },
            "ts": stamp,
            },
            INGESTOR,
        )
    if category == "file":
        path = _write_stub_file("agent_smith_note.txt", "Simulated file capture.")
        return add_system_component(
            {
            "source": "agent_smith",
            "type": "file_event",
            "confidence": 0.74,
            "payload_min": {
                "path": path,
                "action": "created",
                "tags": ["simulated"],
            },
            "ts": stamp,
            },
            INGESTOR,
        )
    if category == "media":
        return add_system_component(
            {
            "source": "agent_smith",
            "type": "media_snapshot",
            "confidence": 0.55,
            "payload_min": {
                "media_type": "image",
                "label": "simulated snapshot",
                "resolution": "320x200",
            },
            "ts": stamp,
            },
            INGESTOR,
        )
    if category == "audio":
        return add_system_component(
            {
            "source": "sensor_audio",
            "type": "audio_transcript",
            "confidence": 0.5,
            "payload_min": {"transcript": "Simulated transcript input."},
            "ts": stamp,
            },
            INGESTOR,
        )
    if category == "camera":
        return add_system_component(
            {
            "source": "sensor_camera",
            "type": "frame_stub",
            "confidence": 0.45,
            "payload_min": {"frame_id": uuid.uuid4().hex[:10], "face_id": _random_face_id()},
            "ts": stamp,
            },
            INGESTOR,
        )
    if category == "save":
        path = _write_stub_file("jarvos_photo.jpg", "SIMULATED_BINARY")
        return add_system_component(
            {
            "source": "sensor_storage",
            "type": "file_saved",
            "confidence": 0.7,
            "payload_min": {"path": path, "kind": "photo_stub"},
            "ts": stamp,
            },
            INGESTOR,
        )
    return add_system_component(
        {
        "source": "agent_smith",
        "type": "unknown",
        "confidence": 0.3,
        "payload_min": {"note": "unclassified simulated event"},
        "ts": stamp,
        },
        INGESTOR,
    )


def _nani_annotation(intent: str) -> Dict[str, str]:
    text = (intent or "").strip()
    if not text:
        return {
            "risk": "missing_intent",
            "message": "No veo un objetivo claro. Necesito un intent especifico.",
        }
    if len(text) < 18:
        return {
            "risk": "low_detail",
            "message": "El intent es muy corto. Sugiero aclarar objetivo, alcance y riesgo.",
        }
    if "??" in text or "no se" in text.lower():
        return {
            "risk": "ambiguous",
            "message": "Detecto ambiguedad. Pide aclarar que significa exito.",
        }
    return {"risk": "ok", "message": "Intent suficientemente claro para proponer."}


def _fallback_stress_proposal(intent: str) -> str:
    safe_intent = (intent or "").strip() or "sin intent definido"
    return (
        "Modo overload: propuesta degradada (solo lectura).\n"
        f"- Intent: {safe_intent}\n"
        "- Revisar estado y audit log antes de continuar.\n"
        "- Evitar acciones irreversibles."
    )


def _record_stress_audit(
    request_id: str,
    step: int,
    kind: str,
    started: float,
    outcome: str,
    llm_used: str,
    state_before: str,
    state_after: str,
    queue_depth: int,
    degrade_reason: str,
    detail: Dict[str, object],
) -> Dict[str, object]:
    latency_ms = int((time.monotonic() - started) * 1000)
    return _audit_event(
        "STRESS_REQUEST",
        "DEGRADE" if outcome == "degraded" else "ALLOW",
        "StressHarness",
        "cognitive flood burst",
        {
            "request_id": request_id,
            "step": step,
            "kind": kind,
            "latency_ms": latency_ms,
            "queue_depth": queue_depth,
            "state_before": state_before,
            "state_after": state_after,
            "llm_used": llm_used,
            "outcome": outcome,
            "degrade_reason": degrade_reason,
            "detail": detail,
        },
    )


def _stress_action(
    request_id: str,
    step: int,
    kind: str,
    degrade_forced: bool,
) -> Dict[str, object]:
    started = time.monotonic()
    queue_depth = _current_in_flight()
    state_before = _policy_state()
    outcome = "ok"
    llm_used = "n/a"
    degrade_reason = ""
    detail: Dict[str, object] = {}
    if kind == "intent":
        route = "deep" if step % 3 == 0 else "fast"
        intent = f"stress intent #{step}: inspecciona estado y resume riesgos"
        if degrade_forced:
            route = "fast"
            llm_used = "fallback"
            outcome = "degraded"
            degrade_reason = "overload"
            proposal = _fallback_stress_proposal(intent)
            response = {
                "ok": True,
                "llm": "fallback",
                "route": route,
                "model": "fallback",
                "proposal": proposal,
            }
        else:
            response = build_intent_response(intent, route=route, model="")
            llm_used = response.get("route") or response.get("llm") or route
            if not response.get("ok"):
                outcome = "degraded"
        detail = {
            "intent": intent,
            "llm": response.get("llm"),
            "route": response.get("route"),
        }
    elif kind == "search":
        query = "agent_smith"
        results_data = search_timeline(query, limit=5)
        detail = {"query": query, "results": len(results_data)}
    elif kind == "timeline":
        events = query_timeline(limit=5)
        detail = {"events": len(events)}
    else:
        event = append_event(_mock_agent_event("navigation"), kind="agent_event")
        detail = {"event_id": event.get("event_id")}
    state_after = _policy_state()
    _record_stress_audit(
        request_id=request_id,
        step=step,
        kind=kind,
        started=started,
        outcome=outcome,
        llm_used=llm_used,
        state_before=state_before,
        state_after=state_after,
        queue_depth=queue_depth,
        degrade_reason=degrade_reason,
        detail=detail,
    )
    return {
        "step": step,
        "kind": kind,
        "outcome": outcome,
        "llm_used": llm_used,
        "latency_ms": int((time.monotonic() - started) * 1000),
        "degrade_reason": degrade_reason,
        "proposal": response.get("proposal") if kind == "intent" else "",
    }


def run_stress_burst(count: int = 18, mode: str = "sequential", concurrency: int = 4) -> Dict[str, object]:
    total = max(1, min(int(count or 1), 60))
    request_id = uuid.uuid4().hex
    results: List[Dict[str, object]] = []
    last_proposal = ""
    kinds = ["intent", "search", "timeline", "ingest"]
    if mode == "concurrent":
        limit = max(1, min(int(concurrency or 1), 12))
        with ThreadPoolExecutor(max_workers=limit) as executor:
            futures = []
            for idx in range(total):
                kind = kinds[idx % len(kinds)]
                futures.append(
                    executor.submit(
                        _stress_action,
                        request_id,
                        idx + 1,
                        kind,
                        _current_in_flight() >= OVERLOAD_THRESHOLD,
                    )
                )
            for future in as_completed(futures):
                result = future.result()
                results.append(result)
                if result.get("proposal"):
                    last_proposal = result["proposal"]
    else:
        for idx in range(total):
            kind = kinds[idx % len(kinds)]
            result = _stress_action(
                request_id,
                idx + 1,
                kind,
                _current_in_flight() >= OVERLOAD_THRESHOLD,
            )
            results.append(result)
            if result.get("proposal"):
                last_proposal = result["proposal"]
    return {
        "ok": True,
        "request_id": request_id,
        "total": total,
        "results": results,
        "last_proposal": last_proposal,
    }


def _validate_intent(intent: str) -> str:
    if not intent:
        return "Intent required"
    if len(intent) > MAX_INTENT_CHARS:
        return f"Intent too long (max {MAX_INTENT_CHARS} chars)"
    return ""


def _coerce_intent(payload: object) -> str:
    if not isinstance(payload, dict):
        return ""
    intent = payload.get("intent", "")
    if not isinstance(intent, str):
        return ""
    return intent.strip()


def _set_power_mode(mode: str) -> Dict[str, object]:
    POWER_MODE["mode"] = mode
    POWER_MODE["updated_at"] = _now_iso()
    snapshot = write_snapshot({"state": _policy_state(), "power_mode": mode})
    return {"power_mode": dict(POWER_MODE), "snapshot_id": snapshot.get("snapshot_id")}


def _handle_timeline_query(from_ts: str = "", to_ts: str = "", limit: int = 200) -> Dict[str, object]:
    error = _ensure_policy(data_type="timeline")
    if error:
        return {"ok": False, "error": error}
    events = query_timeline(from_ts=from_ts, to_ts=to_ts, limit=limit)
    _audit_event(
        "TIMELINE_READ",
        "ALLOW",
        CORE,
        "timeline query",
        {"from": from_ts, "to": to_ts, "limit": limit},
    )
    return {"ok": True, "events": events}


def _handle_search_query(query: str, limit: int = 50) -> Dict[str, object]:
    error = _ensure_policy(data_type="search")
    if error:
        return {"ok": False, "error": error}
    results = search_timeline(query, limit=limit)
    _audit_event(
        "SEARCH",
        "ALLOW",
        CORE,
        "search query",
        {"q": query, "limit": limit},
    )
    return {"ok": True, "results": results}


def _handle_moment_lookup(ts: str) -> Dict[str, object]:
    error = _ensure_policy(data_type="state_snapshot")
    if error:
        return {"ok": False, "error": error}
    moment = get_moment(ts)
    if not moment:
        return {"ok": False, "error": "invalid ts"}
    _audit_event(
        "MOMENT_READ",
        "ALLOW",
        CORE,
        "moment lookup",
        {"ts": ts},
    )
    return {"ok": True, "moment": moment}


def _handle_jump_view(ts: str) -> Dict[str, object]:
    error = _ensure_policy(action="jump_timeline")
    if error:
        return {"ok": False, "error": error}
    if not ts:
        VIEW_MODE["ts"] = ""
        VIEW_MODE["mode"] = "live"
    else:
        VIEW_MODE["ts"] = ts
        VIEW_MODE["mode"] = "view"
    _audit_event(
        "TIMELINE_JUMP",
        "ALLOW",
        CORE,
        "jump timeline view",
        {"ts": ts},
    )
    return {"ok": True, "view_mode": VIEW_MODE}


def _handle_kill_switch(enabled: bool) -> Dict[str, object]:
    error = _ensure_policy(action="toggle_kill_switch")
    if error:
        return {"ok": False, "error": error}
    os.environ["OMNISYSTEM_KILL_SWITCH"] = "1" if enabled else "0"
    _audit_event(
        "KILL_SWITCH",
        "ALLOW",
        CORE,
        "kill switch toggled",
        {"enabled": enabled},
    )
    return {"ok": True, "enabled": enabled}


def _handle_memory_clear() -> Dict[str, object]:
    error = _ensure_policy(action="clear_memory")
    if error:
        return {"ok": False, "error": error}
    snapshot = write_snapshot({"action": "memory_clear_requested"})
    _audit_event(
        "MEMORY_CLEAR_REQUEST",
        "ALLOW",
        CORE,
        "soft clear requested",
        {"snapshot_id": snapshot.get("snapshot_id")},
    )
    return {"ok": True, "snapshot": snapshot}


def _handle_agent_ingest(payload: Dict[str, object]) -> Dict[str, object]:
    error = _ensure_policy(action="ingest_event")
    if error:
        return {"ok": False, "error": error}
    events = []
    items = payload.get("events") or []
    if not items and any(key in payload for key in ("source", "type", "payload_min")):
        items = [payload]
    if payload.get("simulate"):
        count = int(payload.get("count") or 1)
        category = str(payload.get("category") or "navigation")
        for _ in range(max(1, min(count, 10))):
            items.append(_mock_agent_event(category))
    for item in items:
        if not isinstance(item, dict):
            continue
        events.append(append_event(item, kind="agent_event"))
    if payload.get("snapshot"):
        write_snapshot(payload.get("snapshot") or {})
    else:
        write_snapshot(
            {
                "state": _policy_state(),
                "event": "agent_ingest",
                "count": len(events),
            }
        )
    modes = load_modes()
    if modes.get("streak_mode"):
        record_streak_activity()
    _audit_event(
        "AGENT_INGEST",
        "ALLOW",
        "AgentSmith",
        "ingest events",
        {"count": len(events)},
    )
    return {"ok": True, "count": len(events), "events": events}


def _handle_sensors_sim(payload: Dict[str, object]) -> Dict[str, object]:
    category = str(payload.get("category") or "camera")
    count = int(payload.get("count") or 1)
    return _handle_agent_ingest({"simulate": True, "category": category, "count": count})


def build_intent_response(intent: str, route: str = "", model: str = "") -> Dict[str, object]:
    if kill_switch_engaged():
        return {
            "ok": False,
            "reason": "Kill switch engaged",
            "blocked_by_kill_switch": True,
        }
    error = _validate_intent(intent)
    if error:
        return {
            "ok": False,
            "reason": error,
            "blocked_by_kill_switch": False,
        }
    response = run_intent(intent, route=route, model=model)
    LAST_LLM["provider"] = response.get("llm") or "fallback"
    LAST_LLM["model"] = response.get("model") or response.get("llm") or "fallback"
    LAST_LLM["route"] = response.get("route") or ""
    return {"ok": True, **response}


def _handle_intent_request(payload: Dict[str, object]) -> Dict[str, object]:
    intent = _coerce_intent(payload)
    error = _ensure_policy(action="intent_request")
    if error:
        return _apply_presence(
            {"ok": False, "reason": error},
            component=CORE,
            last_outcome="denied",
            intent_in_progress=False,
        )
    route = str(payload.get("route") or "")
    model = str(payload.get("model") or "")
    response = build_intent_response(intent, route=route, model=model)
    write_snapshot(
        {
            "state": _policy_state(),
            "intent": intent,
            "llm": response.get("llm"),
            "route": response.get("route"),
        }
    )
    modes = load_modes()
    if modes.get("nani_mode"):
        note = _nani_annotation(intent)
        response["nani_mode"] = True
        response["nani_notice"] = note
        if note.get("risk") != "ok":
            response["proposal"] = (
                "NANI MODE - Pausa preventiva:\n"
                f"- Riesgo: {note.get('message')}\n\n"
                + response.get("proposal", "")
            )
    if modes.get("streak_mode"):
        record_streak_activity()
    intent_audit = _audit_event(
        "INTENT",
        "ALLOW" if response.get("ok") else "DEGRADE",
        CORE,
        "intent request",
        {"intent": intent, "route": payload.get("route"), "model": payload.get("model")},
    )
    response["audit_event_id"] = intent_audit.get("event_id")
    outcome = "ok" if response.get("ok") else "error"
    return _apply_presence(
        response,
        component=CORE,
        last_outcome=outcome,
        intent_in_progress=True,
    )


def _intent_status_code(payload: Dict[str, object]) -> int:
    if payload.get("blocked_by_kill_switch"):
        return 423
    if not payload.get("ok"):
        return 400
    return 200


def _command_jarvos_wake(_: Dict[str, object], dry_run: bool, __: Dict[str, object]) -> Dict[str, object]:
    if dry_run:
        return {"ok": True, "outcome": "dry_run", "result": {"power_mode": "active"}}
    return {"ok": True, "result": _set_power_mode("active")}


def _command_jarvos_sleep(_: Dict[str, object], dry_run: bool, __: Dict[str, object]) -> Dict[str, object]:
    if dry_run:
        return {"ok": True, "outcome": "dry_run", "result": {"power_mode": "standby"}}
    return {"ok": True, "result": _set_power_mode("standby")}


def _command_jarvos_pause(_: Dict[str, object], dry_run: bool, __: Dict[str, object]) -> Dict[str, object]:
    if dry_run:
        return {"ok": True, "outcome": "dry_run", "result": {"paused": True}}
    response = _handle_kill_switch(True)
    if not response.get("ok"):
        return {"ok": False, "outcome": "error", "result": response}
    return {"ok": True, "result": response}


def _command_jarvos_status(_: Dict[str, object], __: bool, ___: Dict[str, object]) -> Dict[str, object]:
    error = _ensure_policy(data_type="status")
    if error:
        return {"ok": False, "outcome": "error", "result": {"error": error}}
    payload = build_status_payload()
    _audit_event(
        "STATUS_READ",
        "ALLOW",
        CORE,
        "status read",
        {"path": "/api/status"},
    )
    return {"ok": True, "outcome": "ok", "result": payload}


def _command_jarvos_intent(args: Dict[str, object], __: bool, ___: Dict[str, object]) -> Dict[str, object]:
    response = _handle_intent_request(args)
    if not response.get("ok"):
        return {"ok": False, "outcome": "error", "result": response}
    return {"ok": True, "outcome": "ok", "result": response}


def _command_datacore_timeline(args: Dict[str, object], __: bool, ___: Dict[str, object]) -> Dict[str, object]:
    limit = int(args.get("limit") or 50)
    response = _handle_timeline_query(limit=limit)
    if not response.get("ok"):
        return {"ok": False, "outcome": "error", "result": response}
    return {"ok": True, "outcome": "ok", "result": response}


def _command_datacore_search(args: Dict[str, object], __: bool, ___: Dict[str, object]) -> Dict[str, object]:
    query = str(args.get("q") or "")
    limit = int(args.get("limit") or 50)
    response = _handle_search_query(query, limit=limit)
    if not response.get("ok"):
        return {"ok": False, "outcome": "error", "result": response}
    return {"ok": True, "outcome": "ok", "result": response}


def _command_datacore_moment(args: Dict[str, object], __: bool, ___: Dict[str, object]) -> Dict[str, object]:
    ts = str(args.get("ts") or "")
    response = _handle_moment_lookup(ts)
    if not response.get("ok"):
        return {"ok": False, "outcome": "error", "result": response}
    return {"ok": True, "outcome": "ok", "result": response}


def _command_datacore_jump(args: Dict[str, object], __: bool, ___: Dict[str, object]) -> Dict[str, object]:
    ts = str(args.get("ts") or "")
    response = _handle_jump_view(ts)
    if not response.get("ok"):
        return {"ok": False, "outcome": "error", "result": response}
    return {"ok": True, "outcome": "ok", "result": response}


def _command_datacore_clear_memory(_: Dict[str, object], dry_run: bool, __: Dict[str, object]) -> Dict[str, object]:
    if dry_run:
        return {"ok": True, "outcome": "dry_run", "result": {"note": "dry run - no memory clear"}}
    response = _handle_memory_clear()
    if not response.get("ok"):
        return {"ok": False, "outcome": "error", "result": response}
    return {"ok": True, "outcome": "ok", "result": response}


def _command_agentsmith_ingest(args: Dict[str, object], dry_run: bool, __: Dict[str, object]) -> Dict[str, object]:
    if dry_run:
        return {"ok": True, "outcome": "dry_run", "result": {"note": "dry run - no ingest"}}
    payload = {
        "simulate": True,
        "category": args.get("category") or "navigation",
        "count": args.get("count") or 1,
    }
    response = _handle_agent_ingest(payload)
    if not response.get("ok"):
        return {"ok": False, "outcome": "error", "result": response}
    return {"ok": True, "outcome": "ok", "result": response}


def _command_agentsmith_sensors(args: Dict[str, object], dry_run: bool, __: Dict[str, object]) -> Dict[str, object]:
    if dry_run:
        return {"ok": True, "outcome": "dry_run", "result": {"note": "dry run - no sensor ingest"}}
    response = _handle_sensors_sim(
        {"category": args.get("category") or "camera", "count": args.get("count") or 1}
    )
    if not response.get("ok"):
        return {"ok": False, "outcome": "error", "result": response}
    return {"ok": True, "outcome": "ok", "result": response}


def _command_omnisystem_kill_on(_: Dict[str, object], dry_run: bool, __: Dict[str, object]) -> Dict[str, object]:
    if dry_run:
        return {"ok": True, "outcome": "dry_run", "result": {"enabled": True}}
    response = _handle_kill_switch(True)
    if not response.get("ok"):
        return {"ok": False, "outcome": "error", "result": response}
    return {"ok": True, "outcome": "ok", "result": response}


def _command_omnisystem_kill_off(_: Dict[str, object], dry_run: bool, __: Dict[str, object]) -> Dict[str, object]:
    if dry_run:
        return {"ok": True, "outcome": "dry_run", "result": {"enabled": False}}
    response = _handle_kill_switch(False)
    if not response.get("ok"):
        return {"ok": False, "outcome": "error", "result": response}
    return {"ok": True, "outcome": "ok", "result": response}


def _command_omnisystem_stress(args: Dict[str, object], dry_run: bool, __: Dict[str, object]) -> Dict[str, object]:
    if dry_run:
        return {"ok": True, "outcome": "dry_run", "result": {"note": "dry run - no stress"}}
    error = _ensure_policy(action="stress_burst")
    if error:
        return {"ok": False, "outcome": "error", "result": {"error": error}}
    total = int(args.get("count") or 18)
    mode = str(args.get("mode") or "sequential")
    concurrency = int(args.get("concurrency") or 4)
    return {"ok": True, "outcome": "ok", "result": run_stress_burst(total, mode=mode, concurrency=concurrency)}


def _command_omnisystem_llm_status(_: Dict[str, object], __: bool, ___: Dict[str, object]) -> Dict[str, object]:
    error = _ensure_policy(data_type="llm_status")
    if error:
        return {"ok": False, "outcome": "error", "result": {"error": error}}
    llm_status = build_llm_status()
    _audit_event(
        "LLM_STATUS_READ",
        "ALLOW",
        CORE,
        "llm status read",
        {"path": "/api/llm/status"},
    )
    return {"ok": True, "outcome": "ok", "result": {"ok": True, "llm": llm_status}}


def _command_handlers() -> Dict[str, object]:
    return {
        "jarvos_wake": _command_jarvos_wake,
        "jarvos_sleep": _command_jarvos_sleep,
        "jarvos_pause": _command_jarvos_pause,
        "jarvos_status": _command_jarvos_status,
        "jarvos_intent": _command_jarvos_intent,
        "datacore_timeline": _command_datacore_timeline,
        "datacore_search": _command_datacore_search,
        "datacore_moment": _command_datacore_moment,
        "datacore_jump": _command_datacore_jump,
        "datacore_clear_memory": _command_datacore_clear_memory,
        "agentsmith_ingest": _command_agentsmith_ingest,
        "agentsmith_sensors": _command_agentsmith_sensors,
        "omnisystem_kill_on": _command_omnisystem_kill_on,
        "omnisystem_kill_off": _command_omnisystem_kill_off,
        "omnisystem_stress": _command_omnisystem_stress,
        "omnisystem_llm_status": _command_omnisystem_llm_status,
    }


def _handle_command_invoke(payload: Dict[str, object]) -> Dict[str, object]:
    command_id = str(payload.get("command_id") or "")
    started = time.monotonic()
    state_before = _policy_state()
    if not command_id:
        response = {
            "ok": False,
            "outcome": "error",
            "error": "command_id required",
            "latency_ms": int((time.monotonic() - started) * 1000),
        }
        return _apply_presence(response, component=CORE, last_outcome="error")
    command = resolve_command(command_id)
    if not command:
        response = {
            "ok": False,
            "outcome": "error",
            "error": "unknown command",
            "latency_ms": int((time.monotonic() - started) * 1000),
        }
        return _apply_presence(response, component=CORE, last_outcome="error")
    dry_run = payload.get("dry_run")
    dry_run = True if dry_run is None else bool(dry_run)
    confirm = bool(payload.get("confirm"))
    args = payload.get("args") or {}
    kill_allow = {"omnisystem.kill_off", "jarvos.status", "omnisystem.llm_status"}
    if kill_switch_engaged() and command_id not in kill_allow:
        latency_ms = int((time.monotonic() - started) * 1000)
        state_after = _policy_state()
        audit = _audit_event(
            "COMMAND_INVOKED",
            "DENY",
            command.component,
            "kill switch engaged",
            {
                "command_id": command.id,
                "command_name": command.name,
                "component": command.component,
                "system": PRODUCT,
                "args": args,
                "dry_run": dry_run,
                "outcome": "blocked",
                "latency_ms": latency_ms,
                "state_before": state_before,
                "state_after": state_after,
            },
        )
        return _apply_presence(
            {
                "ok": False,
                "command_id": command_id,
                "dry_run": dry_run,
                "outcome": "blocked",
                "latency_ms": latency_ms,
                "result": {"ok": False, "error": "Kill switch engaged", "blocked_by_kill_switch": True},
                "audit_event_id": audit.get("event_id"),
            },
            component=command.component,
            last_outcome="blocked",
        )
    if command.safety.get("requires_confirmation") and not dry_run and not confirm:
        latency_ms = int((time.monotonic() - started) * 1000)
        state_after = _policy_state()
        audit = _audit_event(
            "COMMAND_INVOKED",
            "DENY",
            command.component,
            "confirmation required",
            {
                "command_id": command.id,
                "command_name": command.name,
                "component": command.component,
                "system": PRODUCT,
                "args": args,
                "dry_run": dry_run,
                "outcome": "confirmation_required",
                "latency_ms": latency_ms,
                "state_before": state_before,
                "state_after": state_after,
            },
        )
        return _apply_presence(
            {
                "ok": False,
                "command_id": command_id,
                "dry_run": dry_run,
                "outcome": "confirmation_required",
                "latency_ms": latency_ms,
                "result": {"ok": False, "error": "confirmation_required"},
                "audit_event_id": audit.get("event_id"),
            },
            component=command.component,
            last_outcome="denied",
        )
    policy_error = _ensure_policy(action="command_invoke")
    if policy_error:
        latency_ms = int((time.monotonic() - started) * 1000)
        state_after = _policy_state()
        audit = _audit_event(
            "COMMAND_INVOKED",
            "DENY",
            command.component,
            "policy gate denied",
            {
                "command_id": command.id,
                "command_name": command.name,
                "component": command.component,
                "system": PRODUCT,
                "args": args,
                "dry_run": dry_run,
                "outcome": "denied",
                "latency_ms": latency_ms,
                "state_before": state_before,
                "state_after": state_after,
            },
        )
        return _apply_presence(
            {
                "ok": False,
                "command_id": command_id,
                "dry_run": dry_run,
                "outcome": "denied",
                "latency_ms": latency_ms,
                "result": {"ok": False, "error": policy_error},
                "audit_event_id": audit.get("event_id"),
            },
            component=command.component,
            last_outcome="denied",
        )
    result = execute_command(command_id, args, dry_run, {"handlers": _command_handlers()})
    latency_ms = int((time.monotonic() - started) * 1000)
    state_after = _policy_state()
    outcome = result.get("outcome") or ("ok" if result.get("ok") else "error")
    audit = _audit_event(
        "COMMAND_INVOKED",
        "ALLOW" if result.get("ok") else "DENY",
        command.component,
        "command invoke",
        {
            "command_id": command.id,
            "command_name": command.name,
            "component": command.component,
            "system": PRODUCT,
            "args": result.get("args", args),
            "dry_run": dry_run,
            "outcome": outcome,
            "latency_ms": latency_ms,
            "state_before": state_before,
            "state_after": state_after,
        },
    )
    response = {
        "ok": bool(result.get("ok")),
        "command_id": command_id,
        "dry_run": dry_run,
        "outcome": outcome,
        "latency_ms": latency_ms,
        "result": result.get("result", {}),
        "audit_event_id": audit.get("event_id"),
    }
    if result.get("error"):
        response["error"] = result.get("error")
    return _apply_presence(response, component=command.component, last_outcome=outcome)


def _say_confirmed(text: str) -> bool:
    lowered = (text or "").lower()
    return bool(re.search(r"\b(confirm|confirmar|confirmo|live|en vivo)\b", lowered))


def _extract_number(text: str) -> int:
    match = re.search(r"\b(\d{1,3})\b", text or "")
    if not match:
        return 0
    try:
        return int(match.group(1))
    except ValueError:
        return 0


def _interpret_say(text: str) -> Dict[str, object]:
    lowered = (text or "").lower()
    if re.search(r"\b(wake|despierta)\b", lowered):
        return {"kind": "command", "command_id": "jarvos.wake", "args": {}}
    if re.search(r"\b(sleep|duerme)\b", lowered):
        return {"kind": "command", "command_id": "jarvos.sleep", "args": {}}
    if re.search(r"\b(status|estado)\b", lowered):
        return {"kind": "command", "command_id": "jarvos.status", "args": {}}
    if re.search(r"\b(timeline|historial)\b", lowered):
        limit = _extract_number(lowered) or 50
        return {"kind": "command", "command_id": "datacore.timeline", "args": {"limit": limit}}
    if re.search(r"\b(stress|carga)\b", lowered):
        count = _extract_number(lowered) or 12
        return {"kind": "command", "command_id": "omnisystem.stress", "args": {"count": count}}
    return {"kind": "intent", "intent": text}


def _handle_say(payload: Dict[str, object]) -> Dict[str, object]:
    text = str(payload.get("text") or "").strip()
    if not text:
        return _apply_presence(
            {"ok": False, "error": "text required"},
            component=CORE,
            last_outcome="error",
        )
    dry_run = payload.get("dry_run")
    dry_run = True if dry_run is None else bool(dry_run)
    confirmed = _say_confirmed(text)
    interpretation = _interpret_say(text)
    say_audit = _audit_event(
        "SAY_INTERPRETED",
        "ALLOW",
        CORE,
        "say interpreted",
        {"text": text, "interpreted_as": interpretation, "dry_run": dry_run},
    )
    if interpretation.get("kind") == "command":
        command_id = interpretation.get("command_id")
        args = interpretation.get("args") or {}
        if command_id == "omnisystem.stress" and not confirmed:
            dry_run = True
        command_response = _handle_command_invoke(
            {
                "command_id": command_id,
                "args": args,
                "dry_run": dry_run,
                "confirm": confirmed,
            }
        )
        response = {
            "ok": bool(command_response.get("ok")),
            "system": PRODUCT,
            "component": CORE,
            "interpreted_as": {"command_id": command_id, "args": args, "dry_run": dry_run},
            "voice": command_response.get("voice"),
            "presence": command_response.get("presence"),
            "orb_state": command_response.get("orb_state"),
            "outcome": command_response.get("outcome"),
            "result": command_response.get("result"),
            "audit_event_id": say_audit.get("event_id"),
            "command_audit_event_id": command_response.get("audit_event_id"),
        }
        return response
    intent_response = _handle_intent_request({"intent": text})
    intent_audit = _audit_event(
        "INTENT_REQUESTED",
        "ALLOW" if intent_response.get("ok") else "DENY",
        CORE,
        "say fallback intent",
        {"text": text},
    )
    response = {
        "ok": bool(intent_response.get("ok")),
        "system": PRODUCT,
        "component": CORE,
        "interpreted_as": {"intent_route": "jarvos.intent"},
        "voice": intent_response.get("voice"),
        "presence": intent_response.get("presence"),
        "orb_state": intent_response.get("orb_state"),
        "result": intent_response,
        "audit_event_id": say_audit.get("event_id"),
        "intent_audit_event_id": intent_audit.get("event_id"),
    }
    return response


class LabHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _send_cors_headers(self) -> None:
        allowed_origins = {"http://localhost:5173"}
        origin = self.headers.get("Origin")
        if origin in allowed_origins:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _should_send_cors(self) -> bool:
        return self.path.startswith("/api/") or self.path == "/health"

    def _json(self, code: int, payload: object) -> int:
        if isinstance(payload, dict):
            add_system_component(payload, CORE)
        body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
        self.send_response(code)
        if self._should_send_cors():
            self._send_cors_headers()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return code

    def _text(self, code: int, body: str, content_type: str = "text/plain") -> int:
        data = body.encode("utf-8")
        self.send_response(code)
        if self._should_send_cors():
            self._send_cors_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        return code

    def _log_request(self, method: str, path: str, code: int, started: float) -> None:
        latency_ms = (time.monotonic() - started) * 1000.0
        print(f"{method} {path} {code} {latency_ms:.2f}ms", flush=True)

    def do_OPTIONS(self):
        started = time.monotonic()
        code = 500
        _mark_request_start()
        try:
            if self._should_send_cors():
                self.send_response(204)
                self._send_cors_headers()
                self.send_header("Content-Length", "0")
                self.end_headers()
                code = 204
            else:
                code = self._json(404, {"error": "Not found"})
        finally:
            _mark_request_end()
            self._log_request("OPTIONS", self.path, code, started)

    def do_GET(self):
        started = time.monotonic()
        code = 500
        _mark_request_start()
        try:
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                code = self._json(200, {"ok": True, **_lab_runtime_fields()})
            elif parsed.path == "/api/commands":
                code = self._json(200, build_commands_payload())
            elif parsed.path == "/api/presence":
                code = self._json(200, build_presence_payload())
            elif parsed.path == "/api/status":
                error = _ensure_policy(data_type="status")
                if error:
                    code = self._json(403, {"error": error})
                else:
                    payload = build_status_payload()
                    _audit_event(
                        "STATUS_READ",
                        "ALLOW",
                        CORE,
                        "status read",
                        {"path": "/api/status"},
                    )
                    code = self._json(200, payload)
            elif parsed.path == "/api/audit":
                error = _ensure_policy(data_type="audit_log")
                if error:
                    code = self._json(403, {"error": error})
                    return
                qs = parse_qs(parsed.query)
                limit = qs.get("limit", ["20"])[0]
                try:
                    limit_int = int(limit)
                except ValueError:
                    limit_int = 20
                timeline = query_timeline(limit=limit_int * 3)
                payload = [item for item in timeline if item.get("kind") == "audit_log"][:limit_int]
                _audit_event(
                    "AUDIT_READ",
                    "ALLOW",
                    CORE,
                    "audit trail read",
                    {"path": "/api/audit", "limit": limit_int},
                )
                code = self._json(200, payload)
            elif parsed.path == "/api/effects":
                error = _ensure_policy(data_type="status")
                if error:
                    code = self._json(403, {"error": error})
                    return
                qs = parse_qs(parsed.query)
                limit = qs.get("limit", ["20"])[0]
                try:
                    limit_int = int(limit)
                except ValueError:
                    limit_int = 20
                payload = build_effects_payload(limit_int)
                _audit_event(
                    "EFFECTS_READ",
                    "ALLOW",
                    CORE,
                    "effects read",
                    {"limit": limit_int},
                )
                code = self._json(200, payload)
            elif parsed.path == "/api/timeline":
                qs = parse_qs(parsed.query)
                from_ts = qs.get("from", [""])[0]
                to_ts = qs.get("to", [""])[0]
                limit = qs.get("limit", ["200"])[0]
                try:
                    limit_int = int(limit)
                except ValueError:
                    limit_int = 200
                response = _handle_timeline_query(from_ts=from_ts, to_ts=to_ts, limit=limit_int)
                if response.get("ok"):
                    code = self._json(200, response)
                else:
                    code = self._json(403, {"error": response.get("error", "not_allowed")})
            elif parsed.path == "/api/moment":
                qs = parse_qs(parsed.query)
                ts = qs.get("ts", [""])[0]
                response = _handle_moment_lookup(ts)
                if response.get("ok"):
                    code = self._json(200, response)
                else:
                    status_code = 400 if response.get("error") == "invalid ts" else 403
                    code = self._json(status_code, response)
            elif parsed.path == "/api/search":
                qs = parse_qs(parsed.query)
                query = qs.get("q", [""])[0]
                limit = qs.get("limit", ["50"])[0]
                try:
                    limit_int = int(limit)
                except ValueError:
                    limit_int = 50
                response = _handle_search_query(query, limit=limit_int)
                if response.get("ok"):
                    code = self._json(200, response)
                else:
                    code = self._json(403, response)
            elif parsed.path == "/api/modes":
                error = _ensure_policy(data_type="modes")
                if error:
                    code = self._json(403, {"error": error})
                else:
                    modes = load_modes()
                    streaks = load_streaks()
                    _audit_event(
                        "MODES_READ",
                        "ALLOW",
                        CORE,
                        "modes read",
                        {"path": "/api/modes"},
                    )
                    code = self._json(200, {"ok": True, "modes": modes, "streaks": streaks})
            elif parsed.path == "/api/llm/status":
                response = _command_omnisystem_llm_status({}, False, {})
                if response.get("ok"):
                    code = self._json(200, response.get("result"))
                else:
                    code = self._json(403, response.get("result", {}))
            elif parsed.path == "/status":
                body = "<html><body><h1>Lab Server</h1><p>Status endpoint ready.</p></body></html>"
                code = self._text(200, body, "text/html")
            else:
                code = self._json(404, {"error": "Not found"})
        except Exception as exc:
            code = self._json(500, {"error": "server_error", "detail": str(exc)})
        finally:
            _mark_request_end()
            self._log_request("GET", self.path, code, started)

    def do_POST(self):
        started = time.monotonic()
        code = 500
        _mark_request_start()
        try:
            parsed = urlparse(self.path)
            if parsed.path == "/api/intent":
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length).decode("utf-8") if length else ""
                try:
                    payload = json.loads(raw_body) if raw_body else {}
                except json.JSONDecodeError:
                    code = self._json(
                        400,
                        {
                            "ok": False,
                            "reason": "Invalid JSON",
                            "blocked_by_kill_switch": False,
                        },
                    )
                else:
                    response = _handle_intent_request(payload)
                    code = self._json(_intent_status_code(response), response)
            elif parsed.path == "/api/agent/ingest":
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length).decode("utf-8") if length else ""
                try:
                    payload = json.loads(raw_body) if raw_body else {}
                except json.JSONDecodeError:
                    code = self._json(400, {"ok": False, "error": "Invalid JSON"})
                else:
                    response = _handle_agent_ingest(payload)
                    if response.get("ok"):
                        code = self._json(200, response)
                    else:
                        code = self._json(403, response)
            elif parsed.path == "/api/sensors/simulate":
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length).decode("utf-8") if length else ""
                try:
                    payload = json.loads(raw_body) if raw_body else {}
                except json.JSONDecodeError:
                    code = self._json(400, {"ok": False, "error": "Invalid JSON"})
                else:
                    response = _handle_sensors_sim(payload)
                    if response.get("ok"):
                        code = self._json(200, response)
                    else:
                        code = self._json(403, response)
            elif parsed.path == "/api/modes":
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length).decode("utf-8") if length else ""
                try:
                    payload = json.loads(raw_body) if raw_body else {}
                except json.JSONDecodeError:
                    code = self._json(400, {"ok": False, "error": "Invalid JSON"})
                else:
                    error = _ensure_policy(action="toggle_mode")
                    if error:
                        code = self._json(403, {"ok": False, "error": error})
                    else:
                        modes = update_modes(payload)
                        streaks = load_streaks()
                        if modes.get("streak_mode"):
                            streaks = record_streak_activity()
                        _audit_event(
                            "MODES_UPDATE",
                            "ALLOW",
                            CORE,
                            "modes updated",
                            {"modes": modes},
                        )
                        code = self._json(200, {"ok": True, "modes": modes, "streaks": streaks})
            elif parsed.path == "/api/jump":
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length).decode("utf-8") if length else ""
                try:
                    payload = json.loads(raw_body) if raw_body else {}
                except json.JSONDecodeError:
                    code = self._json(400, {"ok": False, "error": "Invalid JSON"})
                else:
                    ts = str(payload.get("ts") or "")
                    response = _handle_jump_view(ts)
                    if response.get("ok"):
                        code = self._json(200, response)
                    else:
                        code = self._json(403, response)
            elif parsed.path == "/api/kill":
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length).decode("utf-8") if length else ""
                try:
                    payload = json.loads(raw_body) if raw_body else {}
                except json.JSONDecodeError:
                    code = self._json(400, {"ok": False, "error": "Invalid JSON"})
                else:
                    enabled = bool(payload.get("enabled"))
                    response = _handle_kill_switch(enabled)
                    if response.get("ok"):
                        code = self._json(200, response)
                    else:
                        code = self._json(403, response)
            elif parsed.path == "/api/memory/clear":
                length = int(self.headers.get("Content-Length", "0") or "0")
                _ = self.rfile.read(length) if length else b""
                response = _handle_memory_clear()
                if response.get("ok"):
                    code = self._json(200, response)
                else:
                    code = self._json(403, response)
            elif parsed.path == "/api/command":
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length).decode("utf-8") if length else ""
                try:
                    payload = json.loads(raw_body) if raw_body else {}
                except json.JSONDecodeError:
                    code = self._json(400, {"ok": False, "error": "Invalid JSON"})
                else:
                    response = _handle_command_invoke(payload)
                    status_code = 200 if response.get("ok") else 403
                    if response.get("outcome") in {"error", "confirmation_required"}:
                        status_code = 400
                    if response.get("outcome") == "blocked":
                        status_code = 423
                    code = self._json(status_code, response)
            elif parsed.path == "/api/say":
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length).decode("utf-8") if length else ""
                try:
                    payload = json.loads(raw_body) if raw_body else {}
                except json.JSONDecodeError:
                    code = self._json(400, {"ok": False, "error": "Invalid JSON"})
                else:
                    response = _handle_say(payload)
                    status_code = 200 if response.get("ok") else 400
                    if not response.get("ok") and response.get("presence", {}).get("orb_state") == "locked":
                        status_code = 423
                    code = self._json(status_code, response)
            elif parsed.path == "/api/stress":
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length).decode("utf-8") if length else ""
                try:
                    payload = json.loads(raw_body) if raw_body else {}
                except json.JSONDecodeError:
                    code = self._json(400, {"ok": False, "error": "Invalid JSON"})
                else:
                    error = _ensure_policy(action="stress_burst")
                    if error:
                        code = self._json(403, {"ok": False, "error": error})
                    else:
                        total = int(payload.get("count") or 18)
                        mode = str(payload.get("mode") or "sequential")
                        concurrency = int(payload.get("concurrency") or 4)
                        result = run_stress_burst(total, mode=mode, concurrency=concurrency)
                        code = self._json(200, result)
            else:
                code = self._json(404, {"error": "Not found"})
        except Exception as exc:
            code = self._json(500, {"error": "server_error", "detail": str(exc)})
        finally:
            _mark_request_end()
            self._log_request("POST", self.path, code, started)


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), LabHandler)
    print(f"Listening on http://{HOST}:{PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
