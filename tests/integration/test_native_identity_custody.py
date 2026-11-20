import ctypes
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import ssl
from tempfile import TemporaryDirectory

import pytest

from jarvos.infrastructure.auth import local_owner
from jarvos.infrastructure.auth.local_tls import LocalTlsTrust
from jarvos.infrastructure.storage.bootstrap import FixtureBootstrap
from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore
from jarvos.infrastructure.storage.key_custody import FixtureKeyRecovery, KeyIdentity, KeyPurpose
from jarvos.infrastructure.storage import runtime_root


@pytest.fixture
def installation(tmp_path):
    with TemporaryDirectory(prefix="jarvos-bootstrap-fixture-", dir=tmp_path) as directory:
        fixture = FixtureBootstrap(directory, b"a" * 32)
        root = fixture.initialize()
        yield fixture, root


def _verifier(uid, *, present=True, foreground=True):
    return lambda *identity: local_owner.verify_owner_presence(
        *identity, account=lambda: (uid, "synthetic-owner", Path("/synthetic")),
        foreground=lambda: foreground, authenticate=lambda name: present and name == "synthetic-owner",
    )


def _store(installation, **kwargs):
    fixture, root = installation
    return LocalEnforcementStore(
        root / "governance", enrolled_only=True, require_initialized=True,
        clock=lambda: 100, verify_presence=_verifier(fixture.uid), **kwargs,
    )


@pytest.mark.parametrize("principal, role, channel, foreground, authenticate, called", [
    ("uid:501", "owner", "native", True, True, True),
    ("uid:502", "owner", "native", True, True, False),
    ("uid:501", "agent", "native", True, True, False),
    ("uid:501", "owner", "browser", True, True, False),
    ("uid:501", "owner", "native", False, True, False),
    ("uid:501", "owner", "native", True, False, True),
])
def test_native_verifier_calls_only_the_selected_foreground_account(
    principal, role, channel, foreground, authenticate, called,
):
    attempts = []
    result = local_owner.verify_owner_presence(
        principal, role, channel, account=lambda: (501, "fixture", Path("/synthetic")),
        foreground=lambda: foreground, authenticate=lambda user: attempts.append(user) or authenticate,
    )
    assert attempts == (["fixture"] if called else [])
    assert result is (called and authenticate)


@pytest.mark.parametrize("failure", ["auth", "account", "rewritten", None])
def test_pam_adapter_auth_account_final_username_and_cleanup(monkeypatch, failure):
    calls = []
    username = ctypes.create_string_buffer(b"other" if failure == "rewritten" else b"fixture")

    class Function:
        def __init__(self, name, operation):
            self.name = name
            self.operation = operation

        def __call__(self, *args):
            calls.append(self.name)
            return self.operation(*args)

    class Library:
        pam_start = Function("start", lambda service, user, *_: 0 if (service, user) == (b"login", b"fixture") else 1)
        pam_authenticate = Function("auth", lambda _, flags: int(failure == "auth" or flags != 1))
        pam_acct_mgmt = Function("account", lambda _, flags: int(failure == "account" or flags != 1))
        pam_end = Function("end", lambda *_: 0)
        misc_conv = ctypes.CFUNCTYPE(ctypes.c_int)(lambda: 0)

        @staticmethod
        def _identity(_, item, pointer):
            assert item == 2
            ctypes.cast(pointer, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(username)
            return 0

        pam_get_item = Function("identity", _identity)

    monkeypatch.setattr(local_owner.ctypes, "CDLL", lambda _: Library)
    assert local_owner._pam_login("fixture") is (failure is None)
    assert calls == {
        "auth": ["start", "auth", "end"],
        "account": ["start", "auth", "account", "end"],
    }.get(failure, ["start", "auth", "account", "identity", "end"])


def test_fixture_enrollment_is_exact_owner_only_and_grants_no_permissions(installation, tmp_path):
    fixture, root = installation
    principal = f"uid:{fixture.uid}"
    store = _store(installation)
    snapshot = root / "jarvos_state_machine/state.json"
    initial = snapshot.read_bytes()
    runtime_root.validate_installation(root, fixture.uid, enrolling=True, check=fixture._check)
    with pytest.raises(PermissionError, match="not enrolled"):
        store.issue_owner_session(principal)
    with pytest.raises(PermissionError, match="ACTOR_UNVERIFIED"):
        store.issue_owner_session(f"uid:{fixture.uid + 1}", enroll=True)
    store.verify_presence = _verifier(fixture.uid, present=False)
    with pytest.raises(PermissionError, match="ACTOR_UNVERIFIED"):
        store.issue_owner_session(principal, enroll=True)
    store.verify_presence = _verifier(fixture.uid)
    token = store.issue_owner_session(principal, enroll=True)
    with pytest.raises(PermissionError, match="already enrolled"):
        store.issue_owner_session(principal, enroll=True)
    assert snapshot.read_bytes() == initial
    store.verify_lifecycle_owner(token)
    with store.transaction() as db:
        assert [tuple(row) for row in db.execute("SELECT principal FROM installation_owner")] == [(principal,)]
        assert [row[0] for row in db.execute("SELECT kind FROM journal ORDER BY rowid")] == [
            "owner.enroll", "session.issue",
        ]
        for table in ("receipts", "challenges", "claims", "lifecycle_dispositions"):
            assert not db.execute(f"SELECT 1 FROM {table}").fetchall()
    with TemporaryDirectory(prefix="jarvos-bootstrap-fixture-", dir=tmp_path) as directory:
        other = FixtureBootstrap(directory, b"b" * 32)
        other_root = other.initialize()
        other_store = _store((other, other_root))
        with pytest.raises(PermissionError, match="ACTOR_UNVERIFIED"):
            other_store.verify_lifecycle_owner(token)
        assert json.loads((other_root / "installation.json").read_bytes())["binding"] != json.loads(
            (root / "installation.json").read_bytes()
        )["binding"]


@pytest.mark.parametrize("fault", ["owner.enroll", "session.issue"])
def test_interrupted_enrollment_or_mandatory_audit_rolls_back_all_evidence(installation, monkeypatch, fault):
    fixture, root = installation
    principal = f"uid:{fixture.uid}"
    store = _store(installation)
    append = store._append

    def fail(db, actor, kind, reference):
        if kind == fault:
            if fault == "owner.enroll":
                raise InterruptedError("Enrollment interrupted")
            raise sqlite3.OperationalError("Mandatory audit unavailable")
        return append(db, actor, kind, reference)

    with monkeypatch.context() as patches:
        patches.setattr(store, "_append", fail)
        with pytest.raises((InterruptedError, sqlite3.OperationalError)):
            store.issue_owner_session(principal, enroll=True)
    runtime_root.validate_installation(root, fixture.uid, enrolling=True, check=fixture._check)
    with store.transaction() as db:
        for table in ("installation_owner", "sessions", "owner_session_provenance", "journal"):
            assert not db.execute(f"SELECT 1 FROM {table}").fetchall()
    assert store.issue_owner_session(principal, enroll=True)


def _identity(material, purpose, *, generation=1, installation="a" * 64):
    return KeyIdentity(installation, purpose, generation, sha256(material).hexdigest())


def test_fixture_recovery_binds_exact_identity_and_current_eligibility():
    material = b"d" * 32
    current = _identity(material, KeyPurpose.DATA_CORE, generation=2)
    eligible = type("Eligibility", (), {"permits": lambda self, identity: identity == current})()
    allow = type("PositiveFixture", (), {"permits": lambda self, identity: True})()
    recovery = FixtureKeyRecovery(b"r" * 32)
    capsule = recovery.seal(current, material)
    assert recovery.recover(current, capsule, eligible) == material
    for wrong in (
        _identity(material, KeyPurpose.SESSION_VAULT, generation=2),
        _identity(material, KeyPurpose.DATA_CORE),
        _identity(material, KeyPurpose.DATA_CORE, generation=2, installation="b" * 64),
    ):
        with pytest.raises(PermissionError, match="ineligible"):
            recovery.recover(wrong, capsule, eligible)
        with pytest.raises(PermissionError, match="different identity"):
            recovery.recover(wrong, capsule, allow)
    with pytest.raises(PermissionError, match="invalid"):
        FixtureKeyRecovery(b"z" * 32).recover(current, capsule, eligible)
    with pytest.raises(PermissionError):
        current.verify(b"another key")


def test_marked_key_refusal_preserves_independent_canonical_audit(installation, monkeypatch):
    fixture, root = installation
    store = _store(installation)
    token = store.issue_owner_session(f"uid:{fixture.uid}", enroll=True)
    monkeypatch.setattr(runtime_root, "installed_runtime", lambda: True)
    monkeypatch.setattr(runtime_root, "native_account", lambda: (fixture.uid, root.parent))
    monkeypatch.setattr(runtime_root, "runtime_directory", lambda _: str(root))
    monkeypatch.setattr(runtime_root, "check_runtime_path", fixture._check)
    path = root / "keys/data_core.key"
    assert len(runtime_root.load_data_core_key(path)) == 32
    with pytest.raises(PermissionError, match="different purpose"):
        runtime_root.read_runtime_key(path, KeyPurpose.CORE_ACCESS)
    path.write_bytes(b"wrong")
    with pytest.raises(PermissionError, match="required identity"):
        runtime_root.load_data_core_key(path)
    path.unlink()
    with pytest.raises(FileNotFoundError):
        runtime_root.load_data_core_key(path)
    assert store.audit(token)
    store.revoke_session(token)
    with pytest.raises(PermissionError, match="ACTOR_UNVERIFIED"):
        store.verify_lifecycle_owner(token)


def _handshake(client, server, *, hostname):
    c_in, c_out, s_in, s_out = [ssl.MemoryBIO() for _ in range(4)]
    sides = [
        (client.wrap_bio(c_in, c_out, server_hostname=hostname), c_out, s_in),
        (server.wrap_bio(s_in, s_out, server_side=True), s_out, c_in),
    ]
    complete = set()
    for _ in range(10):
        for sock, outgoing, incoming in sides:
            try:
                sock.do_handshake()
                complete.add(sock)
            except ssl.SSLWantReadError:
                pass
            incoming.write(outgoing.read())
        if len(complete) == len(sides):
            return sides[0][0].getpeercert(binary_form=True)
    raise AssertionError("TLS handshake did not finish")


def test_local_tls_pins_endpoint_installation_and_exact_key_pair(installation, tmp_path):
    _, root = installation
    cert_path = root / "keys/omnisystem_tls.crt"
    key_path = root / "keys/omnisystem_tls.key"
    cert, key = cert_path.read_bytes(), key_path.read_bytes()
    certificate = _identity(cert, KeyPurpose.TLS_CERTIFICATE)
    private = _identity(key, KeyPurpose.TLS_PRIVATE_KEY)
    trust = LocalTlsTrust("localhost", certificate)
    trust.verify_pair(cert, key, private, installation=certificate.installation)
    client = trust.client_context(cert, installation=certificate.installation)
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert_path, key_path)
    peer = _handshake(client, server, hostname="localhost")
    trust.verify_peer(peer, cert, installation=certificate.installation)
    with pytest.raises(PermissionError, match="pinned leaf"):
        trust.verify_peer(peer[:-1], cert, installation=certificate.installation)
    with pytest.raises(ssl.SSLCertVerificationError):
        _handshake(client, server, hostname="127.0.0.1")
    with pytest.raises(PermissionError, match="another installation"):
        trust.client_context(cert, installation="b" * 64)
    with pytest.raises(PermissionError, match="different custody identity"):
        trust.verify_pair(cert, key, _identity(key, KeyPurpose.TLS_PRIVATE_KEY, generation=2),
                          installation=certificate.installation)
    with TemporaryDirectory(prefix="jarvos-bootstrap-fixture-", dir=tmp_path) as directory:
        other = FixtureBootstrap(directory, b"b" * 32).initialize()
        other_cert = other / "keys/omnisystem_tls.crt"
        other_key = other / "keys/omnisystem_tls.key"
        with pytest.raises(PermissionError, match="do not match"):
            candidate = other_key.read_bytes()
            trust.verify_pair(cert, candidate, _identity(candidate, KeyPurpose.TLS_PRIVATE_KEY),
                              installation=certificate.installation)
        server.load_cert_chain(other_cert, other_key)
        with pytest.raises(ssl.SSLCertVerificationError):
            _handshake(client, server, hostname="localhost")
