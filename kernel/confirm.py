import json
import os
import time
from secrets import token_hex


class ConfirmationManager:
    def __init__(self, ttl_seconds=300, level3_delay_seconds=5, store_path="logs/confirm_store.json"):
        self.ttl_seconds = ttl_seconds
        self.level3_delay_seconds = level3_delay_seconds
        self.store_path = store_path
        self._records = {}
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

