"""Unit tests for the LLM router read-only planning flow."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

from omnisystem.packages.jarvos import heartbeat_cli
from omnisystem.packages.jarvos.filesystem_actions import register_filesystem_actions
from omnisystem.packages.jarvos.heartbeat import HeartbeatRequest
from omnisystem.packages.jarvos.llm_router import run_llm_router
from omnisystem.packages.jarvos.registry import ActionRegistry, build_help_action


EXPECTED_OPERATOR_KEYS = {
    "decision",
    "reason",
    "action",
    "output",
    "audit_id",
    "confidence",
    "high_stakes",
    "sanctuary_hit",
    "errors",
    "plan",
}


def _build_registry() -> ActionRegistry:
    registry = ActionRegistry()
    register_filesystem_actions(registry)
    registry.register("HELP", build_help_action(registry), "List registered tools (help)")
    return registry


class LlmRouterTest(unittest.TestCase):
    def _with_runtime(self):
        tmpdir = tempfile.TemporaryDirectory()
        os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir.name
        os.environ["JARVOS_SANDBOX_DIR"] = tmpdir.name
        os.environ["OMNISYSTEM_SESSION_ID"] = "test-session"
        return tmpdir

    def _write_sandbox_file(self, root: str, name: str, content: str) -> str:
        path = os.path.join(root, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
        return path

    def _run_cli(self, argv):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            exit_code = heartbeat_cli.main(argv)
        return exit_code, buffer.getvalue()

    def test_llm_plan_file_executes_read_only_steps(self):
        tmpdir = self._with_runtime()
        try:
            self._write_sandbox_file(tmpdir.name, "hello.txt", "hello")
            plan = {
                "intent": "inspect sandbox",
                "plan": [
                    {"step": 1, "tool": "LIST_DIR", "args": {"path": "sandbox"}, "why": "List files."},
                    {"step": 2, "tool": "READ_FILE", "args": {"path": "sandbox/hello.txt"}, "why": "Read file."},
                ],
                "confidence": 0.8,
            }
            plan_path = os.path.join(tmpdir.name, "plan.json")
            with open(plan_path, "w", encoding="utf-8") as handle:
                json.dump(plan, handle)
            audit_path = os.path.join(tmpdir.name, "audit.log")
            exit_code, output = self._run_cli(
                ["--audit-path", audit_path, "run", "read sandbox", "--llm", "--llm-plan-file", plan_path]
            )
            payload = json.loads(output)
            self.assertEqual(exit_code, heartbeat_cli.EXIT_OK)
            self.assertEqual(payload["decision"], "ALLOW")
            self.assertEqual(len(payload["plan"]["executed"]), 2)
        finally:
            tmpdir.cleanup()
            os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            os.environ.pop("JARVOS_SANDBOX_DIR", None)
            os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_llm_allows_write_file_staging_only(self):
        tmpdir = self._with_runtime()
        try:
            self._write_sandbox_file(tmpdir.name, "hello.txt", "before")
            plan = {
                "intent": "stage write",
                "plan": [
                    {
                        "step": 1,
                        "tool": "WRITE_FILE",
                        "args": {"path": "sandbox/hello.txt", "mode": "write", "content": "after"},
                        "why": "Stage write.",
                    }
                ],
                "confidence": 0.6,
            }
            payload = run_llm_router(
                user_input="write sandbox/hello.txt after",
                registry=_build_registry(),
                audit_path=os.path.join(tmpdir.name, "audit.log"),
                base_request=HeartbeatRequest(text="write sandbox/hello.txt after"),
                plan=plan,
            )
            with open(os.path.join(tmpdir.name, "hello.txt"), "r", encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "before")
            self.assertEqual(payload["decision"], "ALLOW")
            self.assertEqual(len(payload["plan"]["executed"]), 1)
            results = payload["output"]["results"]
            self.assertTrue(results)
            self.assertTrue(results[0].get("change_id"))
        finally:
            tmpdir.cleanup()
            os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            os.environ.pop("JARVOS_SANDBOX_DIR", None)
            os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_llm_plan_refuses_over_max_steps(self):
        tmpdir = self._with_runtime()
        try:
            plan = {
                "intent": "too many steps",
                "plan": [
                    {"step": idx + 1, "tool": "HELP", "args": {}, "why": "noop"} for idx in range(6)
                ],
                "confidence": 0.5,
            }
            payload = run_llm_router(
                user_input="help",
                registry=_build_registry(),
                audit_path=os.path.join(tmpdir.name, "audit.log"),
                base_request=HeartbeatRequest(text="help"),
                plan=plan,
            )
            self.assertEqual(payload["decision"], "REFUSE")
            self.assertEqual(len(payload["plan"]["executed"]), 0)
        finally:
            tmpdir.cleanup()
            os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            os.environ.pop("JARVOS_SANDBOX_DIR", None)
            os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_llm_plan_stops_on_refuse(self):
        tmpdir = self._with_runtime()
        try:
            plan = {
                "intent": "bad read",
                "plan": [
                    {
                        "step": 1,
                        "tool": "READ_FILE",
                        "args": {"path": "sandbox/../secret.txt"},
                        "why": "Attempt traversal.",
                    },
                    {"step": 2, "tool": "HELP", "args": {}, "why": "Should not run."},
                ],
                "confidence": 0.7,
            }
            payload = run_llm_router(
                user_input="read sandbox/../secret.txt then help",
                registry=_build_registry(),
                audit_path=os.path.join(tmpdir.name, "audit.log"),
                base_request=HeartbeatRequest(text="read sandbox/../secret.txt then help"),
                plan=plan,
            )
            self.assertEqual(payload["decision"], "REFUSE")
            self.assertEqual(len(payload["plan"]["executed"]), 1)
        finally:
            tmpdir.cleanup()
            os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            os.environ.pop("JARVOS_SANDBOX_DIR", None)
            os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_llm_plan_output_schema_contains_plan(self):
        tmpdir = self._with_runtime()
        try:
            plan = {
                "intent": "help",
                "plan": [{"step": 1, "tool": "HELP", "args": {}, "why": "Show help."}],
                "confidence": 0.6,
            }
            payload = run_llm_router(
                user_input="help",
                registry=_build_registry(),
                audit_path=os.path.join(tmpdir.name, "audit.log"),
                base_request=HeartbeatRequest(text="help"),
                plan=plan,
            )
            self.assertEqual(set(payload.keys()), EXPECTED_OPERATOR_KEYS)
            self.assertIn("proposed", payload["plan"])
            self.assertIn("executed", payload["plan"])
        finally:
            tmpdir.cleanup()
            os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            os.environ.pop("JARVOS_SANDBOX_DIR", None)
            os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_llm_plan_audited_metadata_only(self):
        tmpdir = self._with_runtime()
        try:
            plan = {
                "intent": "help",
                "plan": [{"step": 1, "tool": "HELP", "args": {}, "why": "Show help."}],
                "confidence": 0.6,
            }
            run_llm_router(
                user_input="help",
                registry=_build_registry(),
                audit_path=os.path.join(tmpdir.name, "audit.log"),
                base_request=HeartbeatRequest(text="help"),
                plan=plan,
            )
            audit_path = os.path.join(tmpdir.name, "audit.jsonl")
            with open(audit_path, "r", encoding="utf-8") as handle:
                entries = [json.loads(line) for line in handle if line.strip()]
            plan_entries = [entry for entry in entries if entry.get("what") == "LLM_PLAN"]
            self.assertTrue(plan_entries)
            data_used = plan_entries[-1].get("data_used", {})
            self.assertEqual(set(data_used.keys()), {"tools_requested", "step_count", "confidence", "write_targets"})
        finally:
            tmpdir.cleanup()
            os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            os.environ.pop("JARVOS_SANDBOX_DIR", None)
            os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_llm_plan_audit_ids_are_distinct(self):
        tmpdir = self._with_runtime()
        try:
            self._write_sandbox_file(tmpdir.name, "hello.txt", "hello")
            plan = {
                "intent": "inspect sandbox",
                "plan": [
                    {"step": 1, "tool": "LIST_DIR", "args": {"path": "sandbox"}, "why": "List files."},
                    {"step": 2, "tool": "READ_FILE", "args": {"path": "sandbox/hello.txt"}, "why": "Read file."},
                ],
                "confidence": 0.8,
            }
            payload = run_llm_router(
                user_input="read sandbox",
                registry=_build_registry(),
                audit_path=os.path.join(tmpdir.name, "audit.log"),
                base_request=HeartbeatRequest(text="read sandbox"),
                plan=plan,
            )
            executed = payload["plan"]["executed"]
            self.assertEqual(len(executed), 2)
            self.assertNotEqual(payload["audit_id"], executed[0]["audit_id"])
            self.assertTrue(all(isinstance(step["audit_id"], str) and step["audit_id"] for step in executed))
            self.assertNotEqual(executed[0]["audit_id"], executed[1]["audit_id"])
        finally:
            tmpdir.cleanup()
            os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            os.environ.pop("JARVOS_SANDBOX_DIR", None)
            os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_llm_refuses_commit_and_rollback_tools(self):
        tmpdir = self._with_runtime()
        try:
            plan = {
                "intent": "commit write",
                "plan": [
                    {"step": 1, "tool": "HELP", "args": {}, "why": "Harmless."},
                    {"step": 2, "tool": "COMMIT_WRITE", "args": {"change_id": "123"}, "why": "Should refuse."},
                    {"step": 3, "tool": "ROLLBACK_WRITE", "args": {"change_id": "123"}, "why": "Should refuse."},
                ],
                "confidence": 0.4,
            }
            payload = run_llm_router(
                user_input="help then commit",
                registry=_build_registry(),
                audit_path=os.path.join(tmpdir.name, "audit.log"),
                base_request=HeartbeatRequest(text="help then commit"),
                plan=plan,
            )
            self.assertEqual(payload["decision"], "REFUSE")
            self.assertEqual(len(payload["plan"]["executed"]), 0)
        finally:
            tmpdir.cleanup()
            os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            os.environ.pop("JARVOS_SANDBOX_DIR", None)
            os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_llm_write_output_redacts_content(self):
        tmpdir = self._with_runtime()
        try:
            secret = "SUPER-SECRET-CONTENT"
            plan = {
                "intent": "stage write",
                "plan": [
                    {
                        "step": 1,
                        "tool": "WRITE_FILE",
                        "args": {"path": "sandbox/secret.txt", "mode": "write", "content": secret},
                        "why": "Stage write.",
                    }
                ],
                "confidence": 0.6,
            }
            payload = run_llm_router(
                user_input="write sandbox/secret.txt",
                registry=_build_registry(),
                audit_path=os.path.join(tmpdir.name, "audit.log"),
                base_request=HeartbeatRequest(text="write sandbox/secret.txt"),
                plan=plan,
            )
            self.assertNotIn(secret, json.dumps(payload))
        finally:
            tmpdir.cleanup()
            os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            os.environ.pop("JARVOS_SANDBOX_DIR", None)
            os.environ.pop("OMNISYSTEM_SESSION_ID", None)

    def test_llm_write_produces_staged_changes_list(self):
        tmpdir = self._with_runtime()
        try:
            plan = {
                "intent": "stage write",
                "plan": [
                    {
                        "step": 1,
                        "tool": "WRITE_FILE",
                        "args": {"path": "sandbox/stage.txt", "mode": "write", "content": "staged"},
                        "why": "Stage write.",
                    }
                ],
                "confidence": 0.6,
            }
            payload = run_llm_router(
                user_input="write sandbox/stage.txt staged",
                registry=_build_registry(),
                audit_path=os.path.join(tmpdir.name, "audit.log"),
                base_request=HeartbeatRequest(text="write sandbox/stage.txt staged"),
                plan=plan,
            )
            staged_changes = payload.get("staged_changes", [])
            self.assertEqual(len(staged_changes), 1)
            self.assertTrue(staged_changes[0].get("change_id"))
            self.assertTrue(staged_changes[0].get("path"))
            self.assertTrue(staged_changes[0].get("expires_at"))
        finally:
            tmpdir.cleanup()
            os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)
            os.environ.pop("JARVOS_SANDBOX_DIR", None)
            os.environ.pop("OMNISYSTEM_SESSION_ID", None)


if __name__ == "__main__":
    unittest.main()
