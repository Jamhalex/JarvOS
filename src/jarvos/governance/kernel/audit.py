"""
JarvOS Kernel: Audit

Writes user-owned audit logs.
Every allow/deny decision must emit an audit entry.
"""

from jarvos.infrastructure.storage.audit_journal import write_audit
