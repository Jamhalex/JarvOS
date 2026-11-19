import json
import os
import tempfile
import unittest
import zipfile

from jarvos.application.agent_smith.intake import handle_event
from jarvos.infrastructure.storage.data_access.data_core import get_record
from jarvos.domain.consent.identity_profile import IdentityProfile
from jarvos.infrastructure.storage.identity_profile import save_profile
from tests.helpers.runtime import init_runtime_security


class OwnerClaimIntegrationTest(unittest.TestCase):
    def _load_fixture(self, name: str) -> dict:
        path = os.path.abspath(
            os.path.join(
                os.path.dirname(__file__),
                "..",
                "fixtures",
                "events",
                name,
            )
        )
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def test_domain_match_claim(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            profile = IdentityProfile(domains=["example.com"])
            save_profile(profile)

            event = self._load_fixture("ownership_domain_match.json")
            result = handle_event(event)

            record_path = os.path.join(
                tmpdir, "data_core", "items", f"{result['stored_id']}.json.enc"
            )
            record = get_record(result["stored_id"], caller="test")
            claim = record.get("owner_claim") or {}
            self.assertEqual(claim.get("claim_type"), "DOMAIN_MATCH")
            self.assertGreaterEqual(claim.get("confidence", 0.0), 0.8)

            audit_path = os.path.join(tmpdir, "audit.jsonl")
            with open(audit_path, "r", encoding="utf-8") as f:
                entries = [json.loads(line) for line in f if line.strip()]
            entry = next(e for e in entries if e.get("entry_id") == result["audit_id"])
            summary = (entry.get("data_used") or {}).get("owner_claim") or {}
            self.assertEqual(summary.get("claim_type"), "DOMAIN_MATCH")

        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_filepath_heuristic_claim(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            save_profile(IdentityProfile())

            event = self._load_fixture("ownership_filepath.json")
            downloads_dir = os.path.join(tmpdir, "Downloads")
            os.makedirs(downloads_dir, exist_ok=True)
            zip_path = os.path.join(downloads_dir, "sample.zip")
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("notes.txt", "sample")
            event["payload"]["path"] = zip_path
            result = handle_event(event)

            record_path = os.path.join(
                tmpdir, "data_core", "items", f"{result['stored_id']}.json.enc"
            )
            record = get_record(result["stored_id"], caller="test")
            claim = record.get("owner_claim") or {}
            self.assertEqual(claim.get("claim_type"), "FILEPATH_HEURISTIC")
            self.assertLessEqual(claim.get("confidence", 1.0), 0.6)

            audit_path = os.path.join(tmpdir, "audit.jsonl")
            with open(audit_path, "r", encoding="utf-8") as f:
                entries = [json.loads(line) for line in f if line.strip()]
            entry = next(e for e in entries if e.get("entry_id") == result["audit_id"])
            summary = (entry.get("data_used") or {}).get("owner_claim") or {}
            self.assertEqual(summary.get("claim_type"), "FILEPATH_HEURISTIC")

        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
