"""Helpers for building stable JarvOS heartbeat CLI output payloads."""

from typing import Any, Dict, Iterable, List, Optional

from omnisystem.packages.jarvos.heartbeat import HeartbeatResult


def build_result(
    decision: str,
    reason: str,
    action: str,
    output: Any,
    audit_id: str,
    confidence: float,
    high_stakes: bool,
    sanctuary_hit: bool,
    errors: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    normalized_output = "" if output is None else output
    normalized_reason = reason or ""
    normalized_errors: List[str] = [str(item) for item in (errors or []) if str(item)]
    return {
        "decision": decision,
        "reason": normalized_reason,
        "action": action,
        "output": normalized_output,
        "audit_id": audit_id,
        "confidence": float(confidence),
        "high_stakes": bool(high_stakes),
        "sanctuary_hit": bool(sanctuary_hit),
        "errors": normalized_errors,
    }


def result_from_heartbeat(result: HeartbeatResult, errors: Optional[Iterable[str]] = None) -> Dict[str, Any]:
    return build_result(
        decision=result.decision,
        reason=result.reason,
        action=result.action_type,
        output=result.output,
        audit_id=result.audit_id,
        confidence=result.confidence,
        high_stakes=result.high_stakes,
        sanctuary_hit=result.sanctuary_hit,
        errors=errors,
    )


def error_result(message: str, decision: str = "REFUSE") -> Dict[str, Any]:
    return build_result(
        decision=decision,
        reason=message,
        action="",
        output="",
        audit_id="",
        confidence=0.0,
        high_stakes=False,
        sanctuary_hit=False,
        errors=[message],
    )
