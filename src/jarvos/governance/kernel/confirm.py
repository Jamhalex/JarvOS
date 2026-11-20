import time
from secrets import token_hex

from jarvos.governance.ports import EvidenceMapStore


class ConfirmationManager:
    def __init__(self, ttl_seconds=300, level3_delay_seconds=5, *, store: EvidenceMapStore):
        self.ttl_seconds = ttl_seconds
        self.level3_delay_seconds = level3_delay_seconds
        self.store = store
        self._records = {}
        self._load()

    # ---------- Persistence ----------

    def _load(self):
        self._records = self.store.load()

    def _save(self):
        self.store.save(self._records)

    # ---------- Token lifecycle ----------

    def create_token(self, action: dict, level: int):
        token = token_hex(8)
        now = time.time()

        self._records[token] = {
            "action": action,
            "level": level,
            "created_at": now,
            "expires_at": now + self.ttl_seconds,
            "consent": None,
            "consent_ts": None,
        }

        self._save()
        return token

    def get_record(self, token: str):
        record = self._records.get(token)
        if not record:
            return None

        if time.time() > record.get("expires_at", 0):
            # auto-expire
            self._records.pop(token, None)
            self._save()
            return None

        return record

    def consume(self, token: str):
        self._records.pop(token, None)
        self._save()

    # ---------- Level 3 consent ----------

    def record_consent(self, token: str, purpose: str, statement: str, channel: str):
        record = self.get_record(token)
        if not record:
            return False, "Consent invalid or expired"

        record["consent"] = {
            "purpose": purpose,
            "statement": statement,
            "channel": channel,
            "ts": time.time(),
        }
        record["consent_ts"] = time.time()

        self._save()
        return True, "ok"

    def check_level3_ready(self, token: str):
        record = self.get_record(token)
        if not record:
            return False, "Confirmation invalid or expired"

        if not record.get("consent"):
            return False, "Consent not recorded"

        consent_ts = record.get("consent_ts", 0)
        if time.time() - consent_ts < self.level3_delay_seconds:
            return False, "Level 3 delay not satisfied yet"

        return True, "ok"

