from concurrent.futures import ThreadPoolExecutor
import sqlite3

import pytest

from tests.integration.test_session_consent_temporal import moment, store


BINDING = dict(operation="action", resource="fixture:one", purpose="edit", scopes=["local.write"])


def prepared(tmp_path, times, *, level=2):
    enforcement = store(tmp_path, [moment(t) for t in times])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    receipt = enforcement.grant(token, "OPERATIONAL", phase="execute", expires=500,
                                declared=True, **BINDING)
    challenge = enforcement.challenge(token, "OPERATIONAL", receipt, level=level, **BINDING)
    return enforcement, token, receipt, challenge


def test_challenge_uses_transaction_time_and_exact_300_second_expiry(tmp_path):
    enforcement, _, _, challenge = prepared(tmp_path, [100, 101, 102, 401.999, 402])
    with sqlite3.connect(enforcement.directory / "enforcement.sqlite3") as db:
        assert db.execute("SELECT issued, expires FROM challenges").fetchone() == (102, 402)
    # This helper isolates the challenge boundary after the original session expires.
    with enforcement.transaction() as db:
        actor = db.execute("SELECT * FROM sessions").fetchone()
        enforcement._challenge(db, actor, challenge)
    with enforcement.transaction() as db:
        actor = db.execute("SELECT * FROM sessions").fetchone()
        with pytest.raises(PermissionError, match="CONFIRMATION_EXPIRED"):
            enforcement._challenge(db, actor, challenge)


def test_level3_delay_boundary_and_one_time_consumption(tmp_path):
    enforcement, token, _, challenge = prepared(tmp_path, [100, 101, 102, 103, 107.999, 108, 109], level=3)
    enforcement.declare(token, challenge, "I consent to this fixture operation")
    with pytest.raises(PermissionError, match="CONFIRMATION_TOO_EARLY"):
        enforcement.reserve(token, challenge, "OPERATIONAL", 1, check_policy=lambda: True, **BINDING)
    claim = enforcement.reserve(token, challenge, "OPERATIONAL", 1, check_policy=lambda: True, **BINDING)
    with pytest.raises(PermissionError, match="CONFIRMATION_CONSUMED"):
        enforcement.reserve(token, challenge, "OPERATIONAL", 1, check_policy=lambda: True, **BINDING)
    with sqlite3.connect(enforcement.directory / "enforcement.sqlite3") as db:
        assert db.execute("SELECT expires FROM claims WHERE id=?", (claim,)).fetchone()[0] == 118


def test_claim_start_uses_fresh_transaction_deadline(tmp_path):
    enforcement, token, _, challenge = prepared(tmp_path, [100, 101, 102, 103, 112.999])
    claim = enforcement.reserve(token, challenge, "OPERATIONAL", 1, check_policy=lambda: True, **BINDING)
    enforcement.start(token, claim, "OPERATIONAL", 1, check_policy=lambda: True, **BINDING)
    with sqlite3.connect(enforcement.directory / "enforcement.sqlite3") as db:
        assert db.execute("SELECT status, expires FROM claims WHERE id=?", (claim,)).fetchone() == ("started", 113)


def test_claim_start_refuses_at_exact_deadline(tmp_path):
    enforcement, token, _, challenge = prepared(tmp_path, [100, 101, 102, 103, 113])
    claim = enforcement.reserve(token, challenge, "OPERATIONAL", 1, check_policy=lambda: True, **BINDING)
    with pytest.raises(PermissionError, match="STALE_REVISION"):
        enforcement.start(token, claim, "OPERATIONAL", 1, check_policy=lambda: True, **BINDING)
    with sqlite3.connect(enforcement.directory / "enforcement.sqlite3") as db:
        assert db.execute("SELECT status FROM claims WHERE id=?", (claim,)).fetchone()[0] == "reserved"


def test_temporal_uncertainty_keeps_challenge_unconsumed(tmp_path):
    enforcement = store(tmp_path, [moment(100), moment(101), moment(102), moment(103, wall=False)])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    receipt = enforcement.grant(token, "OPERATIONAL", phase="execute", expires=500,
                                declared=True, **BINDING)
    challenge = enforcement.challenge(token, "OPERATIONAL", receipt, level=2, **BINDING)
    with pytest.raises(PermissionError, match="TEMPORAL_EVIDENCE"):
        enforcement.reserve(token, challenge, "OPERATIONAL", 1, check_policy=lambda: True, **BINDING)
    with sqlite3.connect(enforcement.directory / "enforcement.sqlite3") as db:
        assert db.execute("SELECT consumed FROM challenges").fetchone()[0] == 0


def test_mandatory_audit_failure_rolls_back_consumption(tmp_path, monkeypatch):
    enforcement, token, _, challenge = prepared(tmp_path, [100, 101, 102, 103])
    def fail(*_):
        raise sqlite3.OperationalError("journal unavailable")
    monkeypatch.setattr(enforcement, "_append", fail)
    with pytest.raises(sqlite3.OperationalError, match="journal unavailable"):
        enforcement.reserve(token, challenge, "OPERATIONAL", 1, check_policy=lambda: True, **BINDING)
    with sqlite3.connect(enforcement.directory / "enforcement.sqlite3") as db:
        assert db.execute("SELECT consumed FROM challenges").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM claims").fetchone()[0] == 0


def test_concurrent_reservation_consumes_once(tmp_path):
    enforcement, token, _, challenge = prepared(tmp_path, [100, 101, 102, 103, 104])
    def attempt(_):
        try:
            return enforcement.reserve(token, challenge, "OPERATIONAL", 1,
                                       check_policy=lambda: True, **BINDING)
        except PermissionError as exc:
            return str(exc)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, range(2)))
    assert sum(result == "CONFIRMATION_CONSUMED" for result in results) == 1
