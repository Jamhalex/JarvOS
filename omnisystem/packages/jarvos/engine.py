import json
import os
import uuid
from typing import List

from omnisystem.packages.core.consent_audit import log_audit
from omnisystem.packages.core.kernel.names import CORE, add_system_component
from omnisystem.packages.core.llm.cllm_runtime import build_insight_response
from omnisystem.packages.jarvos.contracts import InsightResponse, QueryRequest
from omnisystem.packages.jarvos.datacore import get_default_data_core

def respond(query_request: QueryRequest) -> InsightResponse:
    source = (query_request.context or {}).get("source", "")
    if source != "agent_smith":
        audit_id = log_audit(
            what="jarvos_read_query",
            why="Rejected: input must be routed by AgentSmith",
            data_used={"source": source},
            decision="REFUSE",
            confidence=1.0,
        )
        return build_insight_response("", [], audit_id, 0.0)
    data_core = get_default_data_core()
    try:
        items = data_core.list_records({})
    except Exception as exc:
        audit_id = log_audit(
            what="jarvos_read_query",
            why="DataCore API unavailable",
            data_used={"error": str(exc)},
            decision="REFUSE",
            confidence=0.0,
        )
        return InsightResponse(
            answer="DataCore API unavailable.",
            item_ids=[],
            audit_id=audit_id,
            confidence=0.0,
            uncertainty="DataCore unavailable",
        )
    query = query_request.query.lower()
    matched = []
    for item in items:
        blob = json.dumps(item).lower()
        if query in blob:
            matched.append(item.get("record_id"))
    matched = [m for m in matched if m]
    answer = f"Found {len(matched)} matching records."
    confidence = 0.7 if matched else 0.0
    audit_id = uuid.uuid4().hex
    memory_entry_id = ""
    try:
        memory_entry_id = data_core.append_memory_entry(
            add_system_component(
                {
                "source": "jarvos",
                "type": "QUERY",
                "summary": f"JarvOS query: {query_request.query}",
                "references": matched[:10],
                "confidence": confidence,
                "tags": ["query"],
                "raw_ref": {"query": query_request.query},
                "entry_id": audit_id,
                },
                CORE,
            )
        )
    except Exception:
        pass
    if not os.environ.get("OMNISYSTEM_RUNTIME_DIR") and hasattr(data_core, "_request"):
        try:
            status = data_core._request("GET", "/jarvos/status")
        except Exception:
            status = {}
        runtime = str(status.get("runtime") or "")
        if runtime:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = runtime
    metadata = {"memory_entry_id": memory_entry_id} if memory_entry_id else None
    audit_id = log_audit(
        what="jarvos_read_query",
        why=query_request.query,
        data_used={"matched_ids": matched[:10]},
        decision="ALLOW",
        confidence=confidence,
        metadata=metadata,
        entry_id=audit_id,
    )
    return build_insight_response(answer, matched, audit_id, confidence)
