from typing import List

from jarvos.domain.actions.runtime_contracts import InsightResponse


def build_insight_response(
    answer: str,
    item_ids: List[str],
    audit_id: str,
    confidence: float,
) -> InsightResponse:
    if not item_ids:
        return InsightResponse(
            answer="I do not have sufficient memory to answer.",
            item_ids=[],
            audit_id=audit_id,
            confidence=0.0,
            uncertainty="insufficient memory",
        )
    uncertainty = "low confidence" if confidence < 0.5 else "normal"
    return InsightResponse(
        answer=answer,
        item_ids=item_ids,
        audit_id=audit_id,
        confidence=confidence,
        uncertainty=uncertainty,
    )
