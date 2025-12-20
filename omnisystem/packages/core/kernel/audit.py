"""
JarvOS Kernel: Audit

Writes user-owned audit logs.
Every allow/deny decision must emit an audit entry.
"""

from datetime import datetime


def write_audit(log_path: str, event_type: str, payload: dict):
    ts = datetime.utcnow().isoformat() + "Z"
    line = f"{ts} | {event_type} | {payload}\n"
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(line)

