"""Unit tests for LLM self-review propagation."""

import os
import tempfile
import unittest

from omnisystem.packages.jarvos import filesystem_actions
from omnisystem.packages.jarvos.filesystem_actions import register_filesystem_actions
from omnisystem.packages.jarvos.heartbeat import HeartbeatRequest
from omnisystem.packages.jarvos.llm_router import run_llm_router
from omnisystem.packages.jarvos.registry import ActionRegistry, build_help_action


def _build_registry() -> ActionRegistry:
    registry = ActionRegistry()
    register_filesystem_actions(registry)
    registry.register("HELP", build_help_action(registry), "List registered tools (help)")
    return registry


class SelfReviewTest(unittest.TestCase):
    def test_llm_self_review_visible_in_review(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            os.environ["JARVOS_SANDBOX_DIR"] = tmpdir
            os.environ["OMNISYSTEM_SESSION_ID"] = "session-a"
            plan = {
                "intent": "write with review",
                "plan": [
                    {
                        "step": 1,
                        "tool": "WRITE_FILE",
                        "args": {"path": "sandbox/note.txt", "mode": "write", "content": "hello"},
                        "self_review": {
                            "summary": "Add greeting",
                            "rationale": "Provide a sample file",
                            "risks": ["Overwrites existing content"],
                            "confidence": 0.7,
                        },
                        "why": "Stage write.",
                    }
                ],
                "confidence": 0.6,
            }
            payload = run_llm_router(
                user_input="write sandbox/note.txt hello",
                registry=_build_registry(),
                audit_path=os.path.join(tmpdir, "audit.log"),
                base_request=HeartbeatRequest(text="write sandbox/note.txt hello"),
                plan=plan,
            )
            change_id = payload["output"]["results"][0]["change_id"]
            review = filesystem_actions.review_write_action(
                {"channel": "cli"},
                {"params": {"change_id": change_id, "session_id": os.environ["OMNISYSTEM_SESSION_ID"]}},
            )
            self.assertTrue(review["ok"])
            self.assertIn("self_review", review["output_json"])
            self.assertEqual(review["output_json"]["self_review"]["summary"], "Add greeting")
            os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            os.environ.pop("JARVOS_SANDBOX_DIR", None)
            os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_self_review_not_required_for_non_llm_writes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            os.environ["JARVOS_SANDBOX_DIR"] = tmpdir
            os.environ["OMNISYSTEM_SESSION_ID"] = "session-a"
            result = filesystem_actions.write_file_action(
                {"channel": "cli"},
                {"params": {"path": "sandbox/plain.txt", "content": "ok", "mode": "write", "session_id": "session-a"}},
            )
            change_id = result["output_json"]["change_id"]
            review = filesystem_actions.review_write_action(
                {"channel": "cli"},
                {"params": {"change_id": change_id, "session_id": os.environ["OMNISYSTEM_SESSION_ID"]}},
            )
            self.assertTrue(review["ok"])
            self.assertNotIn("self_review", review["output_json"])
            os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            os.environ.pop("JARVOS_SANDBOX_DIR", None)
            os.environ.pop("OMNISYSTEM_SESSION_ID", None)


if __name__ == "__main__":
    unittest.main()
