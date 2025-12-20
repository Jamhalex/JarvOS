import os
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Tuple

from omnisystem.packages.data_core.derived.store import append_features


SENSITIVE_EXCLUSIONS = {"health", "finance", "child", "biometric"}


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def _items_dir() -> str:
    return os.path.join(_runtime_dir(), "data_core", "items")


def _parse_iso(ts: str) -> datetime:
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except Exception:
        return datetime.now(timezone.utc)


def _retention_days(retention: str) -> int:
    if not retention:
        return 0
    if retention.endswith("d"):
        try:
            return int(retention[:-1])
        except ValueError:
            return 0
    return 0


def _load_items(window_days: int) -> List[Dict[str, Any]]:
    items_dir = _items_dir()
    if not os.path.exists(items_dir):
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(days=window_days)
    items = []
    for name in os.listdir(items_dir):
        if not name.endswith(".json"):
            continue
        path = os.path.join(items_dir, name)
        try:
            with open(path, "r", encoding="utf-8") as f:
                record = __import__("json").load(f)
        except Exception:
            continue
        ts = record.get("timestamp") or record.get("provenance", {}).get("ingested_at") or ""
        if ts:
            if _parse_iso(ts) < cutoff:
                continue
        items.append(record)
    return items


def _is_excluded(record: Dict[str, Any], exclusions: List[str]) -> bool:
    tags = set()
    for tag in record.get("sensitivity_tags") or []:
        tags.add(str(tag).lower())
    payload = record.get("payload") or {}
    for tag in payload.get("categories") or []:
        tags.add(str(tag).lower())
    for tag in payload.get("sensitivity_tags") or []:
        tags.add(str(tag).lower())
    return bool(tags.intersection(set(exclusions)))


def _feature(feature_type: str, subject_id: str, window: str, value: Dict[str, Any], sources: List[str], confidence: float) -> Dict[str, Any]:
    return {
        "feature_id": uuid.uuid4().hex,
        "subject_id": subject_id,
        "feature_type": feature_type,
        "computed_at": datetime.now(timezone.utc).isoformat(),
        "window": window,
        "value": value,
        "sources": sources,
        "confidence": confidence,
        "deletable": True,
    }


def build_twin(subject_id: str, window_days: int = 30, exclusions: List[str] = None) -> Dict[str, Any]:
    exclusions = exclusions or list(SENSITIVE_EXCLUSIONS)
    items = [item for item in _load_items(window_days) if not _is_excluded(item, exclusions)]
    sources = [item.get("record_id") for item in items if item.get("record_id")]
    window = f"last_{window_days}d"

    domains = Counter()
    tracking_counts = Counter()
    decisions = Counter()
    retention_risky = []
    dsar_count = 0
    for item in items:
        payload = item.get("payload") or {}
        domain = payload.get("domain") or item.get("domain")
        if domain:
            domains[domain] += 1
        for cat in payload.get("categories") or []:
            tracking_counts[str(cat).lower()] += 1
        if item.get("decision"):
            decisions[str(item.get("decision")).upper()] += 1
        if _retention_days(str(item.get("retention") or "")) > 180:
            retention_risky.append(item.get("record_id"))
        if str(item.get("event_type")) in ("DSAR_EXPORT_INGEST",):
            dsar_count += 1

    features: List[Dict[str, Any]] = []
    if domains:
        top_domains = domains.most_common(5)
        features.append(
            _feature(
                "ROUTINE",
                subject_id,
                window,
                {"top_domains": top_domains},
                sources,
                0.6,
            )
        )
    if tracking_counts:
        features.append(
            _feature(
                "CONSENT_PATTERN",
                subject_id,
                window,
                {
                    "tracking_categories": tracking_counts,
                    "decisions": decisions,
                },
                sources,
                0.6,
            )
        )
    if any(count >= 5 for count in tracking_counts.values()):
        features.append(
            _feature(
                "TRACKING_SPIKE",
                subject_id,
                window,
                {"spike_categories": {k: v for k, v in tracking_counts.items() if v >= 5}},
                sources,
                0.7,
            )
        )
    if retention_risky:
        features.append(
            _feature(
                "RETENTION_RISK",
                subject_id,
                window,
                {"count": len(retention_risky)},
                retention_risky,
                0.7,
            )
        )
    if dsar_count:
        features.append(
            _feature(
                "DSAR_TREND",
                subject_id,
                window,
                {"count": dsar_count},
                sources,
                0.5,
            )
        )

    append_features(features)
    insights = []
    for feature in features:
        if feature["feature_type"] == "ROUTINE":
            insights.append(
                {
                    "message": f"Top domains: {feature['value']['top_domains']}",
                    "sources": feature["sources"],
                }
            )
        if feature["feature_type"] == "TRACKING_SPIKE":
            insights.append(
                {
                    "message": "Tracking spike detected in recent activity.",
                    "sources": feature["sources"],
                }
            )
        if feature["feature_type"] == "RETENTION_RISK":
            insights.append(
                {
                    "message": "Retention risk detected (long retention claims).",
                    "sources": feature["sources"],
                }
            )

    return {"features": features, "insights": insights, "sources": sources}
