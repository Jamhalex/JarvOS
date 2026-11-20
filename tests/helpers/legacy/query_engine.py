import json
import os
import uuid
from typing import Callable

from tests.helpers.legacy.compatibility import authorize_query
from tests.helpers.legacy.consent_audit import log_audit
from jarvos.application.insight_response import build_insight_response
from jarvos.domain.actions.runtime_contracts import InsightResponse, QueryRequest
from jarvos.application.data_core_port import DataCore

def respond(query_request: QueryRequest, *, data_core_factory: Callable[[], DataCore]) -> InsightResponse:
    source = (query_request.context or {}).get("source", "")
    authorization = authorize_query(source)
    if not authorization.allowed:
        audit_id = log_audit(
            what="jarvos_read_query",
            why=authorization.reason,
            data_used={"source": source},
            decision="REFUSE",
            confidence=1.0,
        )
        return build_insight_response("", [], audit_id, 0.0)
    data_core = data_core_factory()
    try:
        items = data_core.list_records({})
    except Exception as exc:
        audit_id = log_audit(
            what="jarvos_read_query",
            why="Data Core API unavailable",
            data_used={"error": str(exc)},
            decision="REFUSE",
            confidence=0.0,
        )
        return InsightResponse(
            answer="Data Core API unavailable.",
            item_ids=[],
            audit_id=audit_id,
            confidence=0.0,
            uncertainty="data core unavailable",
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
            {
                "source": "jarvos",
                "type": "QUERY",
                "summary": f"jarvos query: {query_request.query}",
                "references": matched[:10],
                "confidence": confidence,
                "tags": ["query"],
                "raw_ref": {"query": query_request.query},
                "entry_id": audit_id,
            }
        )
    except Exception:
        pass
    if not os.environ.get("OMNISYSTEM_RUNTIME_DIR"):
        try:
            runtime = data_core.runtime_location()
        except Exception:
            runtime = ""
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
