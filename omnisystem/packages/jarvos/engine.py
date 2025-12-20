import json
import os
import urllib.request
from typing import List

from omnisystem.packages.core.consent_audit import log_audit
from omnisystem.packages.jarvos.contracts import InsightResponse, QueryRequest


def _api_base() -> str:
    return os.environ.get("OMNISYSTEM_API_URL", "http://127.0.0.1:7788")


def _fetch_items() -> List[dict]:
    url = f"{_api_base()}/data-core/items"
    with urllib.request.urlopen(url, timeout=2) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data.get("items") or []


def respond(query_request: QueryRequest) -> InsightResponse:
    items = _fetch_items()
    query = query_request.query.lower()
    matched = []
    for item in items:
        blob = json.dumps(item).lower()
        if query in blob:
            matched.append(item.get("record_id"))
    matched = [m for m in matched if m]
    answer = f"Found {len(matched)} matching records."
    audit_id = log_audit(
        what="jarvos_read_query",
        why=query_request.query,
        data_used={"matched_ids": matched[:10]},
        decision="ALLOW",
        confidence=1.0,
    )
    return InsightResponse(answer=answer, item_ids=matched, audit_id=audit_id)
