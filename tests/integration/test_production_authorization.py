"""Verify the production handler, with only platform presence supplied by the fixture."""

import json
import ssl
from http.server import ThreadingHTTPServer
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from jarvos.application.lifecycle import build_state_machine, lifecycle_binding, submit_owner_transition
from jarvos.application.owner_privacy import owner_privacy_store
from jarvos.infrastructure.storage import lifecycle
from jarvos.interfaces.api.dashboard import DashboardHandler
from tests.helpers.runtime import init_runtime_security


@pytest.fixture
def owner_runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNISYSTEM_RUNTIME_DIR", str(tmp_path))
    init_runtime_security(str(tmp_path), with_tls=True)
    store = owner_privacy_store()
    store.verify_presence = lambda principal, role, channel: (principal, role, channel) == ("owner", "owner", "native")
    token = store.issue_owner_session("owner", enroll=True)
    return tmp_path, store, token


def persist_operational_snapshot(revision=0, **metadata):
    lifecycle.persist_snapshot({
        "current_state": "OPERATIONAL",
        "_lifecycle_revision": revision,
        "context": {
            "authority_confirmed": True,
            "limits_defined": True,
            "relation_mode": "active_confirmed",
            "minimal_core_active": True,
            "operational_active": True,
        },
        **metadata,
    })


def test_verified_onboarding_and_unsigned_lifecycle_request(owner_runtime):
    _, store, token = owner_runtime
    command = "confirm_authority"
    context = {"authority_acknowledged": True}
    body = {
        "event_id": "authority", "event_type": command, "context": context,
        "actor": {"actor_type": "user", "actor_id": "owner", "auth_context": {"method": "pam"}},
        "consent": {"consent_receipt_id": "legacy", "scope": "onboarding", "purpose": command, "retention": "session"},
    }
    with pytest.raises(PermissionError, match="Verified owner"):
        build_state_machine().apply_event(body)
    assert not lifecycle.load_snapshot()
    receipt = store.grant(
        token, "INIT", operation="lifecycle", phase="transition",
        resource=lifecycle_binding("authority", command, context), purpose=command,
        scopes=["lifecycle.transition"], expires=store.clock() + 60, declared=True,
    )
    assert submit_owner_transition(token, "authority", command, context, receipt)["current_state"] == "AUTHORITY_CONFIRMED"
    assert submit_owner_transition(token, "authority", command, context, receipt)["current_state"] == "AUTHORITY_CONFIRMED"
    assert len(lifecycle.load_snapshot()["pending_effects"]) == 1
    with pytest.raises(PermissionError):
        submit_owner_transition(token, "authority", command, {"authority_acknowledged": False}, receipt)


def test_tls_production_owner_routes_refuse_legacy_inputs(owner_runtime):
    root, store, token = owner_runtime
    receipt = store.grant(
        token, "OPERATIONAL", operation="action", phase="execute", resource="local:doc",
        purpose="test", scopes=["local.edit"], expires=store.clock() + 60, declared=True,
    )
    persist_operational_snapshot(1)
    fallback = type(store)(store.directory, verify_presence=lambda *_: True)
    fixture_token = fallback.issue_session("owner", "owner", "native")
    server = ThreadingHTTPServer(("127.0.0.1", 0), DashboardHandler)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(str(root / "keys/omnisystem_tls.crt"), str(root / "keys/omnisystem_tls.key"))
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    client = ssl._create_unverified_context()

    def request(path, method="GET", credential=None, payload=None, confirmation=None):
        headers = {"Authorization": "Bearer " + credential} if credential else {}
        if confirmation:
            headers["X-JarvOS-Confirm-Delete"] = confirmation
        data = json.dumps(payload).encode() if payload is not None else None
        req = Request(f"https://127.0.0.1:{server.server_port}{path}", method=method, data=data, headers=headers)
        try:
            with urlopen(req, context=client, timeout=3) as response:
                return response.status, json.load(response)
        except HTTPError as exc:
            with exc:
                return exc.code, json.load(exc)

    try:
        assert request("/health")[0] == 200
        assert request("/mode", credential=fixture_token)[0] == 403
        assert request("/mode", credential=token)[0] == 200
        assert request("/airlock/plan/x/execute", "POST", token, {"actor_role": "agent_smith"})[0] == 403
        assert request("/models/ollama/pull", "POST", token, {"model": "example"})[0] == 403
        lifecycle.persist_snapshot({"current_state": "REVOKED", "_lifecycle_revision": 2})
        before = lifecycle.load_snapshot()
        assert request("/consents")[0] == 403
        assert request("/consents", credential=fixture_token)[0] == 403
        assert request("/consents", "POST", payload={"consent_provided": True})[0] == 403
        assert request("/airlock/plan/x/approve", "POST", payload={"actor_role": "user", "approval_token": "APPROVE"})[0] == 403
        assert request("/airlock/plan/x/execute", "POST", token, {"actor_role": "agent_smith"})[0] == 403
        assert request("/consents", credential=token)[1]["consents"][0]["id"] == receipt
        assert request(f"/consents/{receipt}/revoke", "POST", token)[0] == 200
        assert request("/audit", credential=token)[0] == 200
        from jarvos.infrastructure.storage.session_vault import store_session

        store_session("privacy.test", {"cookies": []}, 10)
        assert request("/sessions/privacy.test", "DELETE", token)[0] == 403
        assert request("/sessions/privacy.test", "DELETE", fixture_token, confirmation="privacy.test")[0] == 403
        assert request("/sessions/privacy.test", "DELETE", token, confirmation="privacy.test")[0] == 200
        assert lifecycle.load_snapshot() == before
        store.revoke_session(token)
        assert request("/audit", credential=token)[0] == 403
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_heartbeat_uses_explicit_verified_receipt_and_refuses_metadata(owner_runtime):
    from jarvos.application.heartbeat import HeartbeatRequest, run_verified_echo

    _, store, token = owner_runtime
    persist_operational_snapshot()
    with pytest.raises(PermissionError):
        run_verified_echo(token, HeartbeatRequest(text="hello", consent_provided=True))
    assert store.inspect(token, "OPERATIONAL") == []
    receipt = store.grant(
        token, "OPERATIONAL", operation="heartbeat", phase="read", resource="hello",
        purpose="echo", scopes=["local.echo"], expires=store.clock() + 60, declared=True,
    )
    result = run_verified_echo(token, HeartbeatRequest(text="hello", consent_id=receipt))
    assert result["output"] == "hello"
    assert any(entry["id"] == result["audit_id"] and entry["reference"] == receipt
               for entry in store.audit(token, "OPERATIONAL"))
    with pytest.raises(PermissionError):
        run_verified_echo(token, HeartbeatRequest(text="different", consent_id=receipt))
    lifecycle.persist_snapshot({"current_state": "PAUSED"})
    with pytest.raises(PermissionError):
        run_verified_echo(token, HeartbeatRequest(text="hello", consent_id=receipt))



def test_unused_claims_refuse_after_session_or_revision_changes(owner_runtime):
    _, store, token = owner_runtime
    binding = dict(operation="action", resource="local:doc:2", purpose="edit", scopes=["local.write"])
    receipt = store.grant(
        token, "OPERATIONAL", phase="execute", expires=store.clock() + 60,
        declared=True, **binding,
    )
    challenge = store.challenge(token, "OPERATIONAL", receipt, level=2, **binding)
    claim = store.reserve(token, challenge, "OPERATIONAL", 1, check_policy=lambda: True, **binding)
    with pytest.raises(PermissionError, match="STATE_FORBIDS_OPERATION"):
        store.start(token, claim, "PAUSED", 2, check_policy=lambda: True, **binding)
    with pytest.raises(PermissionError, match="STALE_REVISION"):
        store.start(token, claim, "OPERATIONAL", 3, check_policy=lambda: True, **binding)
    store.revoke_session(token)
    with pytest.raises(PermissionError, match="ACTOR_UNVERIFIED"):
        store.start(token, claim, "OPERATIONAL", 1, check_policy=lambda: True, **binding)


@pytest.mark.parametrize(
    ("path", "key"),
    [("/mode", "mode"), ("/policy/active", "pack"), ("/sessions", "preferences")],
)
def test_owner_configuration_read_does_not_expose_data_or_run_in_terminal(owner_runtime, path, key):
    _, _, token = owner_runtime
    persist_operational_snapshot()
    handler = object.__new__(DashboardHandler)
    handler.headers = {}
    with pytest.raises(PermissionError, match="ACTOR_UNVERIFIED"):
        handler._dispatch_protected("GET", path)
    handler.headers["Authorization"] = f"Bearer {token}"
    code, body = handler._dispatch_protected("GET", path)
    assert code == 200 and key in body
    assert "sessions" not in body
    lifecycle.persist_snapshot({"current_state": "REVOKED"})
    with pytest.raises(PermissionError, match="STATE_FORBIDS_OPERATION"):
        handler._dispatch_protected("GET", path)


def test_prod_item_read_requires_receipt_for_exact_record_and_retains_core_guard(owner_runtime):
    from jarvos.application.local_reads import item_binding
    from jarvos.infrastructure.storage.access_guard import load_core_access_token
    from jarvos.infrastructure.storage.records import store_record

    _, store, token = owner_runtime
    persist_operational_snapshot()
    record = store_record({"event_type": "PERSONAL_TEST", "payload": {"value": "fixture"}},
                          access_token=load_core_access_token())
    handler = object.__new__(DashboardHandler)
    handler.headers = {"Authorization": f"Bearer {token}"}
    path = f"/data-core/items/{record}"
    with pytest.raises(PermissionError, match="EVIDENCE_SCOPE_MISMATCH"):
        handler._dispatch_protected("GET", path)
    receipt = store.grant(
        token, "OPERATIONAL", expires=store.clock() + 60, declared=True, **item_binding(record),
    )
    handler.headers["X-JarvOS-Consent"] = receipt
    assert handler._dispatch_protected("GET", path)[1]["item"]["record_id"] == record
    with pytest.raises(PermissionError, match="EVIDENCE_SCOPE_MISMATCH"):
        handler._dispatch_protected("GET", "/data-core/items/" + "c" * 64)
    with pytest.raises(PermissionError, match="Invalid record identifier"):
        handler._dispatch_protected("GET", "/data-core/items/../keys")
    token_file = lifecycle.enforcement_directory().parent / "keys" / "core_access.token"
    original_token = token_file.read_bytes()
    token_file.unlink()
    with pytest.raises(RuntimeError, match="Core access token missing"):
        handler._dispatch_protected("GET", path)
    token_file.write_bytes(original_token)
    store.withdraw(token, "OPERATIONAL", receipt)
    with pytest.raises(PermissionError, match="CONSENT_REVOKED"):
        handler._dispatch_protected("GET", path)


def test_revoked_owner_vault_deletion_removes_exact_entry_and_is_idempotent(owner_runtime):
    from jarvos.infrastructure.storage import session_vault

    root, store, token = owner_runtime
    lifecycle.persist_snapshot({"current_state": "REVOKED", "_lifecycle_revision": 8})
    snapshot = lifecycle.load_snapshot()
    session_vault.store_session("example.test", {"cookies": [{"name": "secret", "value": "value"}]}, 10)
    session_vault.store_session("other.test", {"cookies": []}, 10)
    handler = object.__new__(DashboardHandler)
    handler.headers = {}
    path = "/sessions/example.test"
    with pytest.raises(PermissionError, match="ACTOR_UNVERIFIED"):
        handler._dispatch_protected("DELETE", path)
    handler.headers["Authorization"] = f"Bearer {token}"
    with pytest.raises(PermissionError, match="Exact deletion confirmation"):
        handler._dispatch_protected("DELETE", path)
    handler.headers["X-JarvOS-Confirm-Delete"] = "example.test"
    status, result = handler._dispatch_protected("DELETE", path)
    assert status == 200
    assert handler._dispatch_protected("DELETE", path) == (status, result)
    assert not (root / "sessions" / "example.test.json.enc").exists()
    assert not session_vault.get_session_metadata("example.test")
    assert session_vault.get_session_metadata("other.test")
    assert lifecycle.load_snapshot() == snapshot
    entries = store.audit(token, "REVOKED")
    assert [entry["kind"] for entry in entries].count("privacy.delete.intent") == 1
    assert [entry["kind"] for entry in entries].count("privacy.delete.completed") == 1
    assert "example.test" not in json.dumps(entries)


def test_vault_delete_resumes_after_blob_unlink_and_refuses_retention_hold(owner_runtime, monkeypatch):
    from jarvos.application import owner_privacy
    from jarvos.application.owner_privacy import delete_session
    from jarvos.infrastructure.storage import session_vault

    root, store, _ = owner_runtime
    store.clock = lambda: 1000.0
    token = store.issue_owner_session("owner")
    monkeypatch.setattr(owner_privacy, "owner_privacy_store", lambda: store)
    lifecycle.persist_snapshot({"current_state": "REVOKED"})
    session_vault.store_session("held.test", {"cookies": []}, 10)
    index = session_vault._load_index()
    index["sessions"]["held.test"]["retention_hold"] = True
    session_vault._write_index(index)
    with pytest.raises(PermissionError, match="ineligible"):
        delete_session(token, "held.test", "held.test")
    assert (root / "sessions" / "held.test.json.enc").exists()
    session_vault.store_session("retry.test", {"cookies": []}, 10)

    def fail_index(*args):
        raise OSError("index write interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(session_vault.os, "replace", fail_index)
        with pytest.raises(OSError, match="interrupted"):
            delete_session(token, "retry.test", "retry.test")
    assert not (root / "sessions" / "retry.test.json.enc").exists()
    assert session_vault.get_session_metadata("retry.test")
    assert delete_session(token, "retry.test", "retry.test")
    assert not session_vault.get_session_metadata("retry.test")


@pytest.mark.parametrize("observed_time", [999.0, 1300.0], ids=["before-issuance", "at-expiry"])
def test_vault_deletion_rejects_session_outside_valid_time(owner_runtime, monkeypatch, observed_time):
    from jarvos.application import owner_privacy
    from jarvos.infrastructure.storage import session_vault

    root, store, _ = owner_runtime
    store.clock = lambda: 1000.0
    token = store.issue_owner_session("owner")
    monkeypatch.setattr(owner_privacy, "owner_privacy_store", lambda: store)
    lifecycle.persist_snapshot({"current_state": "REVOKED"})
    session_vault.store_session("clock-boundary.test", {"cookies": []}, 10)
    before = lifecycle.load_snapshot()

    store.clock = lambda: observed_time
    with pytest.raises(PermissionError, match="ACTOR_UNVERIFIED"):
        owner_privacy.delete_session(token, "clock-boundary.test", "clock-boundary.test")
    assert (root / "sessions" / "clock-boundary.test.json.enc").exists()
    assert lifecycle.load_snapshot() == before
    store.clock = lambda: 1000.0
    assert not any(row["kind"].startswith("privacy.delete.") for row in store.audit(token))


@pytest.mark.parametrize(("prefix", "key"), [("/memory/log/", "entry"), ("/dsar/cases/", "case")])
def test_owner_scope_for_memory_and_dsar_details(owner_runtime, prefix, key):
    from jarvos.application.local_reads import resource_binding
    from jarvos.infrastructure.storage.data_access.data_core import append_memory_entry
    from jarvos.infrastructure.storage.dsar import create_case

    _, store, token = owner_runtime
    persist_operational_snapshot()
    identifier = (
        append_memory_entry({"summary": "local memory"})
        if key == "entry" else create_case("owner", "example.test", "access")
    )
    handler = object.__new__(DashboardHandler)
    handler.headers = {"Authorization": f"Bearer {token}"}
    with pytest.raises(PermissionError, match="EVIDENCE_SCOPE_MISMATCH"):
        handler._dispatch_protected("GET", prefix + identifier)
    receipt = store.grant(
        token, "OPERATIONAL", expires=store.clock() + 60, declared=True,
        **resource_binding(prefix, identifier),
    )
    handler.headers["X-JarvOS-Consent"] = receipt
    assert key in handler._dispatch_protected("GET", prefix + identifier)[1]
    with pytest.raises(PermissionError, match="EVIDENCE_SCOPE_MISMATCH"):
        handler._dispatch_protected("GET", prefix + "0" * 32)
    with pytest.raises(PermissionError):
        handler._dispatch_protected("GET", prefix.rstrip("/"))


def test_query_mode_show_uses_session_and_other_commands_stay_disabled(owner_runtime, monkeypatch, capsys):
    import getpass
    import sys

    from jarvos.interfaces.cli import query

    _, store, token = owner_runtime
    persist_operational_snapshot()
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)
    monkeypatch.setattr(getpass, "getpass", lambda _: token)
    assert query.main(["mode", "show"]) == 0
    assert json.loads(capsys.readouterr().out)["mode"]
    assert query.main(["mode", "set", "FREE"]) == 1
    store.revoke_session(token)
    assert query.main(["mode", "show"]) == 1


@pytest.mark.parametrize(
    ("setting", "value", "path", "field", "result"),
    [
        ("mode", "CONTROLLED", "/mode", "mode", {"ok": True, "mode": "CONTROLLED"}),
        ("policy", "finance", "/policy/active", "name", None),
        ("session_preferences", 12, "/sessions/preferences", "allow_reuse_minutes",
         {"preferences": {"allow_reuse_minutes": 12}}),
    ],
)
def test_owner_settings_require_exact_current_one_time_confirmation(owner_runtime, setting, value, path, field, result):
    from io import BytesIO

    from jarvos.application.local_settings import approve_setting

    _, store, token = owner_runtime
    persist_operational_snapshot(2)
    handler = object.__new__(DashboardHandler)

    def post(credential, **body):
        raw = json.dumps(body).encode()
        handler.headers = {"Content-Length": str(len(raw))}
        if credential:
            handler.headers["Authorization"] = f"Bearer {credential}"
        handler.rfile = BytesIO(raw)
        return handler._dispatch_protected("POST", path)

    with pytest.raises(PermissionError):
        post("", **{field: value, "challenge": "APPROVE"})
    with pytest.raises(PermissionError):
        approve_setting(token, setting, value, declared=True, confirmed=False)
    stale = approve_setting(token, setting, value, declared=True, confirmed=True)
    persist_operational_snapshot(3)
    with pytest.raises(PermissionError, match="STALE_REVISION"):
        post(token, **{field: value, "challenge": stale})
    challenge = approve_setting(token, setting, value, declared=True, confirmed=True)
    fixture = type(store)(store.directory, verify_presence=lambda *_: True).issue_session("owner", "owner", "native")
    with pytest.raises(PermissionError):
        post(fixture, **{field: value, "challenge": challenge})
    different_value = {"mode": "FREE", "policy": "health", "session_preferences": 15}[setting]
    with pytest.raises(PermissionError, match="EVIDENCE_SCOPE_MISMATCH"):
        post(token, **{field: different_value, "challenge": challenge})
    code, body = post(token, **{field: value, "challenge": challenge})
    assert code == 200
    if result is None:
        assert body["pack"]["name"] == value
    else:
        assert body == result
    with pytest.raises(PermissionError, match="CONFIRMATION_CONSUMED"):
        post(token, **{field: value, "challenge": challenge})


@pytest.mark.parametrize(
    ("path", "key", "field"),
    [
        ("/data-core/items", "items", "record_id"),
        ("/memory/log", "entries", "memory_id"),
        ("/dsar/cases", "cases", "case_id"),
    ],
)
def test_collection_reads_only_explicit_receipt_pairs(owner_runtime, path, key, field):
    from jarvos.application.local_reads import resource_binding
    from jarvos.infrastructure.storage.data_access.data_core import append_memory_entry, store_record
    from jarvos.infrastructure.storage.dsar import create_case

    _, store, token = owner_runtime
    persist_operational_snapshot()
    if key == "items":
        create = lambda name: store_record({"event_type": "TEST", "payload": {"value": name}})
    elif key == "entries":
        create = lambda name: append_memory_entry({"summary": name})
    else:
        create = lambda name: create_case(name, "example.test", "access")
    first = create("first")
    second = create("second")
    receipt = store.grant(
        token, "OPERATIONAL", expires=store.clock() + 60, declared=True,
        **resource_binding(path + "/", first),
    )
    handler = object.__new__(DashboardHandler)
    handler.headers = {"Authorization": f"Bearer {token}", "X-JarvOS-Consent": receipt}
    handler.path = f"{path}?id={first}"
    assert [item[field] for item in handler._dispatch_protected("GET", path)[1][key]] == [first]
    handler.path = f"{path}?id={first}&id={second}"
    handler.headers["X-JarvOS-Consent"] = f"{receipt},{receipt}"
    with pytest.raises(PermissionError, match="EVIDENCE_SCOPE_MISMATCH"):
        handler._dispatch_protected("GET", path)
    assert store.withdraw(token, "OPERATIONAL", receipt)
    handler.headers["X-JarvOS-Consent"] = receipt
    handler.path = f"{path}?id={first}"
    with pytest.raises(PermissionError, match="CONSENT_REVOKED"):
        handler._dispatch_protected("GET", path)


def test_owner_reconcile_is_audited_terminal_bookkeeping(owner_runtime):
    _, store, token = owner_runtime
    binding = dict(operation="action", resource="local:doc:2", purpose="edit", scopes=["local.write"])
    receipt = store.grant(token, "OPERATIONAL", phase="execute", expires=store.clock() + 60,
                          declared=True, **binding)
    challenge = store.challenge(token, "OPERATIONAL", receipt, level=2, **binding)
    claim = store.reserve(token, challenge, "OPERATIONAL", 1, check_policy=lambda: True, **binding)
    lifecycle.persist_snapshot({"current_state": "ERROR_SAFE", "_lifecycle_revision": 8})
    before = lifecycle.load_snapshot()
    with pytest.raises(PermissionError):
        store.reconcile_owner(token, "ERROR_SAFE", confirmed=False)
    with pytest.raises(PermissionError):
        store.reconcile_owner(token, "REVOKED", confirmed=True)
    result = store.reconcile_owner(token, "ERROR_SAFE", confirmed=True)
    assert result["invalidated"] == 1
    assert lifecycle.load_snapshot() == before
    with pytest.raises(PermissionError, match="STALE_REVISION"):
        store.start(token, claim, "OPERATIONAL", 1, check_policy=lambda: True, **binding)


def test_uncertain_setting_failure_rolls_forward_to_refusal(owner_runtime, monkeypatch):
    from jarvos.application import local_settings

    _, store, token = owner_runtime
    persist_operational_snapshot(12)
    first = local_settings.approve_setting(token, "mode", "CONTROLLED", declared=True, confirmed=True)

    def fail(*args, **kwargs):
        raise OSError("simulated partial effect")

    monkeypatch.setattr(local_settings, "set_mode", fail)
    with pytest.raises(OSError, match="partial effect"):
        local_settings.configure_setting(token, "mode", "CONTROLLED", first)
    second = local_settings.approve_setting(token, "mode", "FREE", declared=True, confirmed=True)
    with pytest.raises(PermissionError, match="requires reconciliation"):
        local_settings.configure_setting(token, "mode", "FREE", second)
    assert store.reconcile().get("uncertain") == 0
    with pytest.raises(PermissionError, match="requires reconciliation"):
        local_settings.configure_setting(token, "mode", "FREE", second)


def test_cli_mode_and_policy_mutations_use_same_challenge_gate(owner_runtime, monkeypatch, capsys):
    import getpass
    import sys

    from jarvos.application.local_settings import approve_setting
    from jarvos.interfaces.cli import agent_smith, query

    _, _, token = owner_runtime
    persist_operational_snapshot(2)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)
    for cli, argv, name, value in (
        (query, ["mode", "set", "CONTROLLED"], "mode", "CONTROLLED"),
        (agent_smith, ["policy", "select", "health"], "policy", "health"),
    ):
        challenge = approve_setting(token, name, value, declared=True, confirmed=True)
        for status in (0, 1):
            responses = iter((token, challenge))
            monkeypatch.setattr(getpass, "getpass", lambda _: next(responses))
            assert cli.main(argv) == status

    monkeypatch.setattr(getpass, "getpass", lambda _: token)
    capsys.readouterr()
    assert agent_smith.main(["policy", "show"]) == 0
    assert json.loads(capsys.readouterr().out)["name"] == "health"
    assert agent_smith.main(["policy", "diff"]) == 0
    assert isinstance(json.loads(capsys.readouterr().out), dict)
    assert agent_smith.main(["submit"]) == 1


def test_pending_transition_audit_blocks_protected_reads_but_preserves_owner_privacy(owner_runtime, monkeypatch):
    _, store, token = owner_runtime
    receipt = store.grant(
        token, "OPERATIONAL", operation="heartbeat", phase="read", resource="hello",
        purpose="echo", scopes=["local.echo"], expires=store.clock() + 60, declared=True,
    )
    persist_operational_snapshot(2, _transition_audit_intent={"unprojected": True})
    handler = object.__new__(DashboardHandler)
    handler.headers = {"Authorization": f"Bearer {token}"}
    with pytest.raises(PermissionError, match="audit reconciliation"):
        handler._dispatch_protected("GET", "/mode")
    assert handler._dispatch_protected("GET", "/audit")[0] == 200
    assert handler._dispatch_protected("POST", f"/consents/{receipt}/revoke")[0] == 200
    assert lifecycle.load_snapshot()["_lifecycle_revision"] == 2

    def unavailable():
        raise OSError("Lifecycle unavailable")

    monkeypatch.setattr(lifecycle, "load_snapshot", unavailable)
    assert handler._dispatch_protected("GET", "/api/audit")[0] == 200


def test_owner_replay_requires_a_verified_disposition_and_never_reauthorizes(owner_runtime):
    _, store, token = owner_runtime
    command = "confirm_authority"
    context = {"authority_acknowledged": True}
    receipt = store.grant(
        token, "INIT", operation="lifecycle", phase="transition",
        resource=lifecycle_binding("replay", command, context), purpose=command,
        scopes=["lifecycle.transition"], expires=store.clock() + 60, declared=True,
    )
    expected = {"current_state": "AUTHORITY_CONFIRMED"}
    assert submit_owner_transition(token, "replay", command, context, receipt) == expected
    before = lifecycle.load_snapshot()
    assert submit_owner_transition(token, "replay", command, context, receipt) == expected
    assert lifecycle.load_snapshot() == before
    decisions = [row for row in store.audit(token, "AUTHORITY_CONFIRMED")
                 if row["kind"] == "lifecycle.authorize"]
    assert len(decisions) == 1

    del before["event_dedup_index"]["replay"]["verified_binding"]
    lifecycle.persist_snapshot(before)
    with pytest.raises(PermissionError, match="HISTORICAL_EVENT"):
        submit_owner_transition(token, "replay", command, context, receipt)


def test_owner_audit_correlates_settings_outcome_in_revoked(owner_runtime):
    from jarvos.application.local_settings import approve_setting, configure_setting

    _, store, token = owner_runtime
    persist_operational_snapshot(2)
    challenge = approve_setting(token, "session_preferences", 5, declared=True, confirmed=True)
    configure_setting(token, "session_preferences", 5, challenge)
    lifecycle.persist_snapshot({"current_state": "REVOKED", "_lifecycle_revision": 3})
    handler = object.__new__(DashboardHandler)
    handler.headers = {"Authorization": f"Bearer {token}"}
    status, rows = handler._dispatch_protected("GET", "/api/audit")
    assert status == 200
    outcomes = [(row["kind"], row["reference"]) for row in rows if row["kind"].startswith("execution.")]
    assert [kind for kind, _ in outcomes] == ["execution.reserve", "execution.start", "execution.succeeded"]
    assert len({reference for _, reference in outcomes}) == 1


def test_production_handlers_have_no_legacy_dispatch_in_their_hierarchy():
    from http.server import BaseHTTPRequestHandler

    from jarvos.interfaces.api.event_server import JarvOSHandler

    assert JarvOSHandler.__bases__ == (BaseHTTPRequestHandler,)
    assert all(not hasattr(parent, "do_POST") for parent in DashboardHandler.__mro__[1:])
    assert all(not hasattr(parent, "do_DELETE") for parent in DashboardHandler.__mro__[1:])


def test_operational_label_without_required_context_confers_no_read_authority(owner_runtime):
    _, store, token = owner_runtime
    lifecycle.persist_snapshot({"current_state": "OPERATIONAL", "_lifecycle_revision": 2})
    handler = object.__new__(DashboardHandler)
    handler.headers = {"Authorization": f"Bearer {token}"}
    with pytest.raises(PermissionError, match="Lifecycle context unavailable"):
        handler._dispatch_protected("GET", "/mode")
    assert handler._dispatch_protected("GET", "/audit")[0] == 200
    assert not any(entry["kind"] == "mode.read" for entry in store.audit(token))


def _transition_receipt(store, token, event_id, command, context):
    return store.grant(
        token, "INIT", operation="lifecycle", phase="transition",
        resource=lifecycle_binding(event_id, command, context), purpose=command,
        scopes=["lifecycle.transition"], expires=store.clock() + 60, declared=True,
    )


def test_lifecycle_owner_journal_correlates_commit_and_deduplicates_refusals(owner_runtime):
    from jarvos.governance.kernel.state_machine import GuardError

    _, store, token = owner_runtime
    command = "confirm_authority"
    denied_context = {"authority_acknowledged": False, "private": "sensitive request context"}
    denied = _transition_receipt(store, token, "raw-refused", command, denied_context)
    with pytest.raises(GuardError):
        submit_owner_transition(token, "raw-refused", command, denied_context, denied)
    with pytest.raises(PermissionError):
        submit_owner_transition(token, "raw-refused", command, denied_context, denied)
    assert lifecycle.load_snapshot() == {}

    for _ in range(2):
        with pytest.raises(PermissionError, match="STATE_FORBIDS_OPERATION"):
            submit_owner_transition(token, "raw-policy-refused", "enter_operational", {}, denied)

    context = {"authority_acknowledged": True}
    receipt = _transition_receipt(store, token, "raw-committed", command, context)
    for _ in range(2):
        assert submit_owner_transition(token, "raw-committed", command, context, receipt) == {
            "current_state": "AUTHORITY_CONFIRMED",
        }

    rows = [row for row in owner_privacy_store().audit(token) if "lifecycle" in row]
    refused = [row["lifecycle"] for row in rows if row["kind"] == "lifecycle.refused"]
    assert [row["reason"] for row in refused] == ["GUARD_DENIED", "STATE_FORBIDS_OPERATION"]
    assert all(row["source_revision"] == 0 and row["resulting_revision"] is None for row in refused)
    [committed] = [row for row in rows if row["kind"] == "lifecycle.committed"]
    detail = committed["lifecycle"]
    [authorization] = [row for row in rows if row["id"] == detail["authorization_id"]]
    assert authorization["reference"] == committed["reference"]
    assert detail["disposition_id"] == committed["id"]
    assert (detail["source"], detail["destination"]) == ("INIT", "AUTHORITY_CONFIRMED")
    assert (detail["source_revision"], detail["resulting_revision"]) == (0, 1)
    assert detail["policy_revision"]
    payload = json.dumps(rows)
    assert all(raw not in payload for raw in (receipt, denied, "raw-committed", "sensitive request context"))


def test_lifecycle_recovery_distinguishes_interruption_from_commit(owner_runtime, monkeypatch):
    from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore

    _, store, token = owner_runtime
    command = "confirm_authority"
    context = {"authority_acknowledged": True}
    first = _transition_receipt(store, token, "interrupted", command, context)

    def fail(*args, **kwargs):
        raise OSError("injected persistence failure")

    with monkeypatch.context() as fault:
        fault.setattr(lifecycle, "persist_snapshot", fail)
        with pytest.raises(OSError):
            submit_owner_transition(token, "interrupted", command, context, first)

    assert lifecycle.load_snapshot() == {}
    with pytest.raises(PermissionError, match="HISTORICAL_EVENT"):
        submit_owner_transition(token, "interrupted", command, context, first)
    assert lifecycle.load_snapshot() == {}

    second = _transition_receipt(store, token, "committed", command, context)
    with monkeypatch.context() as fault:
        fault.setattr(LocalEnforcementStore, "commit_transition", fail)
        with pytest.raises(OSError):
            submit_owner_transition(token, "committed", command, context, second)
    assert len(lifecycle.load_snapshot()["pending_effects"]) == 1
    with pytest.raises(PermissionError, match="reconciliation"):
        lifecycle.read_revision()

    handler = object.__new__(DashboardHandler)
    handler.headers = {"Authorization": f"Bearer {token}"}
    status, rows = handler._dispatch_protected("GET", "/api/audit")
    assert status == 200
    assert [row["kind"] for row in rows].count("lifecycle.committed") == 1
    # The journal can be repaired independently of the guarded historical projection.
    with pytest.raises(PermissionError, match="reconciliation"):
        lifecycle.read_revision()
    assert submit_owner_transition(token, "committed", command, context, second) == {
        "current_state": "AUTHORITY_CONFIRMED",
    }
    assert lifecycle.read_revision() == 1
    assert len(lifecycle.load_snapshot()["pending_effects"]) == 1
    kinds = [row["kind"] for row in store.audit(token)]
    assert kinds.count("lifecycle.interrupted") == 1
    assert kinds.count("lifecycle.committed") == 1
