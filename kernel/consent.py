"""
JarvOS Kernel: Consent Registry

Stores consent receipts for data access and supports revocation.
"""

import json
import os
import time
from secrets import token_hex
from typing import Any, Dict, List, Tuple


class ConsentRegistry:
    def __init__(self, store_path: str = "logs/consent_store.json"):
        self.store_path = store_path
        self._records: Dict[str, Dict[str, Any]] = {}
        self._load()

    # ---------- Persistence ----------

    def _load(self):
        try:
            if os.path.exists(self.store_path):
                with open(self.store_path, "r", encoding="utf-8") as f:
                    self._records = json.load(f)
            else:
                self._records = {}
        except Exception:
            self._records = {}

    def _save(self):
        os.makedirs(os.path.dirname(self.store_path), exist_ok=True)
        with open(self.store_path, "w", encoding="utf-8") as f:
            json.dump(self._records, f)

    # ---------- Consent receipts ----------

    def _expires_at(self, retention_seconds: Any) -> float:
        if isinstance(retention_seconds, (int, float)) and retention_seconds > 0:
            return time.time() + float(retention_seconds)
        return 0.0

    def record_receipt(
        self,
        data_source: str,
        purpose: str,
        scope: Any,
        retention_seconds: Any,
        channel: str,
        action_name: str = "",
    ) -> str:
        consent_id = token_hex(8)
        now = time.time()
        self._records[consent_id] = {
            "action_name": action_name,
            "data_source": data_source,
            "purpose": purpose,
            "scope": scope,
            "retention_seconds": retention_seconds,
            "channel": channel,
            "granted_at": now,
            "expires_at": self._expires_at(retention_seconds),
            "status": "active",
        }
        self._save()
        return consent_id

    def revoke(self, consent_id: str) -> bool:
        consent = self._records.get(consent_id)
        if consent is not None:
            consent["status"] = "revoked"
            consent["revoked_at"] = time.time()
            self._save()
            return True
        return False

    def _is_valid(self, consent_id: str, consent: Dict[str, Any]) -> bool:
        status = consent.get("status", "active")
        if status != "active":
            return False
        expires_at = consent.get("expires_at", 0.0)
        if expires_at and time.time() > expires_at:
            consent["status"] = "expired"
            consent["expired_at"] = time.time()
            self._records[consent_id] = consent
            self._save()
            return False
        return True

    def find_matching(
        self,
        data_source: str,
        purpose: str,
        scope: Any,
        retention_seconds: Any,
    ) -> List[str]:
        matches = []
        for consent_id, consent in self._records.items():
            if not self._is_valid(consent_id, consent):
                continue
            if consent.get("data_source") != data_source:
                continue
            if consent.get("purpose") != purpose:
                continue
            if consent.get("scope") != scope:
                continue
            if consent.get("retention_seconds") != retention_seconds:
                continue
            matches.append(consent_id)
        return matches

    def check_required(self, action: Dict[str, Any]) -> Tuple[bool, List[str]]:
        data_sources = action.get("data_sources") or []
        if not data_sources:
            return True, []

        purpose = action.get("purpose")
        scope = action.get("scope")
        retention_seconds = action.get("retention_seconds")
        missing = []
        for src in data_sources:
            matches = self.find_matching(src, purpose, scope, retention_seconds)
            if not matches:
                missing.append(src)
        return len(missing) == 0, missing
