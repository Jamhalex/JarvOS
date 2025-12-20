import json
from typing import List

from omnisystem.packages.core.consent_audit import log_audit
from omnisystem.packages.core.data_access.data_core import append_memory_entry, list_records
from omnisystem.packages.core.llm.cllm_runtime import build_insight_response
from omnisystem.packages.jarvos.contracts import InsightResponse, QueryRequest

def respond(query_request: QueryRequest) -> InsightResponse:
    source = (query_request.context or {}).get("source", "")
    if source != "agent_smith":
        audit_id = log_audit(
            what="jarvos_read_query",
            why="Rejected: input must be routed by Agent Smith",
            data_used={"source": source},
            decision="REFUSE",
            confidence=1.0,
        )
        return build_insight_response("", [], audit_id, 0.0)
    items = list_records({}, caller="jarvos")
    query = query_request.query.lower()
    matched = []
    for item in items:
        blob = json.dumps(item).lower()
        if query in blob:
            matched.append(item.get("record_id"))
    matched = [m for m in matched if m]
    answer = f"Found {len(matched)} matching records."
    confidence = 0.7 if matched else 0.0
    audit_id = log_audit(
        what="jarvos_read_query",
        why=query_request.query,
        data_used={"matched_ids": matched[:10]},
        decision="ALLOW",
        confidence=confidence,
    )
    append_memory_entry(
        {
            "source": "jarvos",
            "type": "QUERY",
            "summary": f"jarvos query: {query_request.query}",
            "references": matched[:10],
            "confidence": confidence,
            "tags": ["query"],
            "raw_ref": {"query": query_request.query},
        },
        caller="jarvos",
    )
    return build_insight_response(answer, matched, audit_id, confidence)
