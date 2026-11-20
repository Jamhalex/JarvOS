"""JSON map adapter for the legacy consent and confirmation formats."""

import json
import os
import tempfile


class GovernanceJSONStore:
    def __init__(self, get_path):
        self.get_path = get_path

    def load(self) -> dict:
        try:
            with open(self.get_path(), encoding="utf-8") as stream:
                records = json.load(stream)
        except (FileNotFoundError, ValueError):
            return {}
        return records if isinstance(records, dict) else {}

    def save(self, records: dict) -> None:
        path = self.get_path()
        directory = os.path.dirname(path) or "."
        os.makedirs(directory, exist_ok=True)
        fd, temporary = tempfile.mkstemp(dir=directory, prefix=".governance-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(records, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
