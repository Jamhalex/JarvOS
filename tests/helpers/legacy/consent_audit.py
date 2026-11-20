"""Compatibility facade for the existing JSONL consent and audit APIs."""

from jarvos.infrastructure.storage.audit_journal import log_audit
from jarvos.infrastructure.storage.consent_ledger import (
    create_consent,
    get_consent,
    is_consent_revoked,
    is_consent_valid,
    revoke_consent,
)
