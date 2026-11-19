import json
import os
import tempfile
import unittest

from jarvos.application.dsar.templates import generate_dsar_template
from jarvos.infrastructure.storage.dsar import get_case
from jarvos.application.dsar.workflow import create_dsar_case, ingest_export
from jarvos.domain.consent.identity_profile import IdentityProfile
from jarvos.infrastructure.storage.identity_profile import save_profile
from tests.helpers.runtime import init_runtime_security


class DSARWorkflowIntegrationTest(unittest.TestCase):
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

    def test_create_without_consent_refuse(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            profile = IdentityProfile(domains=["example.com"])
            save_profile(profile)
            params = self._load_fixture("dsar_create_no_consent.json")
            result = create_dsar_case(
                subject_id=profile.subject_id,
                controller=params["controller"],
                request_type=params["request_type"],
                consent_scope=params["consent_scope"],
                consent_purpose=params["consent_purpose"],
                consent_retention=params["consent_retention"],
                confidence=params["confidence"],
                actor_role=params["actor_role"],
                profile=profile,
            )
            self.assertEqual(result["decision"], "REFUSE")
            self.assertIsNone(result["case_id"])
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_create_low_confidence_refuse(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            profile = IdentityProfile(domains=["example.com"])
            save_profile(profile)
            params = self._load_fixture("dsar_create_low_conf.json")
            result = create_dsar_case(
                subject_id=profile.subject_id,
                controller=params["controller"],
                request_type=params["request_type"],
                consent_scope=params["consent_scope"],
                consent_purpose=params["consent_purpose"],
                consent_retention=params["consent_retention"],
                confidence=params["confidence"],
                actor_role=params["actor_role"],
                profile=profile,
            )
            self.assertEqual(result["decision"], "REFUSE")
            self.assertIsNone(result["case_id"])
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_create_ok_and_template(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            profile = IdentityProfile(names=["Miami"], emails=["miami@example.com"])
            save_profile(profile)
            params = self._load_fixture("dsar_create_ok.json")
            result = create_dsar_case(
                subject_id=profile.subject_id,
                controller=params["controller"],
                request_type=params["request_type"],
                consent_scope=params["consent_scope"],
                consent_purpose=params["consent_purpose"],
                consent_retention=params["consent_retention"],
                confidence=params["confidence"],
                actor_role=params["actor_role"],
                profile=profile,
            )
            self.assertEqual(result["decision"], "ALLOW")
            case = get_case(result["case_id"])
            template = generate_dsar_template(case, profile)
            self.assertIn("Data Subject Request", template)
            self.assertIn("Apple", template)
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)

    def test_ingest_export(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            profile = IdentityProfile(names=["Miami"], emails=["miami@example.com"])
            save_profile(profile)
            params = self._load_fixture("dsar_create_ok.json")
            result = create_dsar_case(
                subject_id=profile.subject_id,
                controller=params["controller"],
                request_type=params["request_type"],
                consent_scope=params["consent_scope"],
                consent_purpose=params["consent_purpose"],
                consent_retention=params["consent_retention"],
                confidence=params["confidence"],
                actor_role=params["actor_role"],
                profile=profile,
            )
            export_path = os.path.abspath(
                os.path.join(
                    os.path.dirname(__file__),
                    "..",
                    "fixtures",
                    "exports",
                    "dsar_export.zip",
                )
            )
            ingest = ingest_export(result["case_id"], export_path, profile)
            self.assertIsNotNone(ingest["stored_id"])
            case = get_case(result["case_id"])
            self.assertEqual(case.get("status"), "FULFILLED")
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
