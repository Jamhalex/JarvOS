import ast
from importlib import import_module
from pathlib import Path

import pytest
import jarvos

from jarvos.application import heartbeat


def test_legacy_workflow_entry_points_are_absent_from_the_production_package(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", str(tmp_path))
    for module in (
        "action_authorization", "actions.export", "agent_smith.intake", "agent_smith.negotiation_plans",
        "airlock.engine", "dsar.workflow", "filesystem_registration", "heartbeat_composition",
        "llm_router", "memory.analysis", "query_composition", "query_engine", "twin.builder",
    ):
        with pytest.raises(ModuleNotFoundError):
            import_module("jarvos.application." + module)
    assert not hasattr(heartbeat, "run_heartbeat")
    assert not list(tmp_path.iterdir())


def test_governance_imports_only_inward_and_production_does_not_import_fixtures():
    root = Path(jarvos.__file__).parent
    for file in root.rglob("*.py"):
        package = ("jarvos", *file.relative_to(root).parts[:-1])
        layer = package[1] if len(package) > 1 else ""
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                imports = [item.name for item in node.names]
            elif isinstance(node, ast.ImportFrom):
                prefix = package[:len(package) - node.level + 1] if node.level else ()
                stem = ".".join((*prefix, *(node.module or "").split("."))).rstrip(".")
                imports = [stem]
                imports.extend(f"{stem}.{item.name}" for item in node.names)
            else:
                continue
            for name in imports:
                assert name.split(".")[0] not in {"tests", "omnisystem"}, (file, name)
                if name.startswith("jarvos.") and layer == "governance":
                    assert name.split(".")[1] in {"domain", "governance"}, (file, name)
                if name.startswith("jarvos.") and layer == "domain":
                    assert name.split(".")[1] == "domain", (file, name)


def test_projection_contract_stays_inward_and_kernel_stays_out_of_production_launchers():
    root = Path(jarvos.__file__).parent
    kernel = root / "application" / "microkernel"
    for file in kernel.glob("*.py"):
        tree = ast.parse(file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.level:
                    assert node.level == 1 and node.module in {"contracts", "graph"}, file
                else:
                    assert not node.module.startswith("jarvos"), file
            elif isinstance(node, ast.Import):
                assert all(not alias.name.startswith("jarvos") for alias in node.names), file

    contract = root / "application" / "lifecycle_history_read.py"
    allowed = {"dataclasses", "typing", "jarvos.application.microkernel.contracts", "jarvos.domain.events.facts"}
    for node in ast.walk(ast.parse(contract.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            assert not node.level and node.module in allowed
        elif isinstance(node, ast.Import):
            assert all(alias.name in allowed for alias in node.names)

    for file in (root / "interfaces").rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                names = (node.module or "", *(alias.name for alias in node.names))
            elif isinstance(node, ast.Import):
                names = tuple(alias.name for alias in node.names)
            else:
                continue
            assert all("microkernel" not in name and "lifecycle_history" not in name
                       and "event_coordination" not in name for name in names), file
