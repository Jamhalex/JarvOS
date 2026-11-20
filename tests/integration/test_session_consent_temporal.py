from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
import sqlite3

import pytest

from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore
from jarvos.temporal.contract import ClockReading, ClockStatus, TimeUncertainty


class SequenceSource:
    def __init__(self, values):
        self.values = iter(values)
        self.calls = 0

    def observe(self):
        self.calls += 1
        return next(self.values)


def moment(seconds, *, mono=None, boot="boot", uncertainty=TimeUncertainty.NONE_CLAIMED,
           wall=True, elapsed=True, bound=None):
    return ClockReading(
        datetime.fromtimestamp(seconds, timezone.utc) if wall else None,
        int(seconds * 1_000_000_000) if elapsed and mono is None else mono,
        None, boot,
        ClockStatus.AVAILABLE if wall else ClockStatus.UNAVAILABLE,
        ClockStatus.AVAILABLE if elapsed else ClockStatus.UNAVAILABLE,
        ClockStatus.UNAVAILABLE,
        ClockStatus.AVAILABLE if boot is not None else ClockStatus.UNAVAILABLE,
        uncertainty, bound,
    )


def store(tmp_path, readings):
    return LocalEnforcementStore(
        tmp_path / "governance", clock=lambda: -1000, temporal_source=SequenceSource(readings),
        temporal_validation=True,
        verify_presence=lambda *_: True, enrolled_only=True,
    )


def test_session_and_receipt_share_one_transaction_observation(tmp_path):
    enforcement = store(tmp_path, [moment(100), moment(101), moment(102)])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    receipt = enforcement.grant(token, "OPERATIONAL", operation="data", phase="read",
                                resource="fixture", purpose="inspect", scopes=["read"],
                                expires=200, declared=True)
    with enforcement.transaction() as db:
        session = db.execute("SELECT issued, expires FROM sessions").fetchone()
        consent = db.execute("SELECT issued, expires FROM receipts WHERE id=?", (receipt,)).fetchone()
    assert tuple(session) == (100, 400)
    assert tuple(consent) == (101, 200)
    assert enforcement.temporal_source.calls == 3


def test_session_and_receipt_exact_expiry_and_preissuance(tmp_path):
    enforcement = store(tmp_path, [moment(100), moment(150), moment(200), moment(400)])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    receipt = enforcement.grant(token, "OPERATIONAL", operation="data", phase="read",
                                resource="fixture", purpose="inspect", scopes=["read"],
                                expires=200, declared=True)
    binding = dict(operation="data", phase="read", resource="fixture",
                   purpose="inspect", scopes=["read"])
    with pytest.raises(PermissionError, match="CONSENT_EXPIRED"):
        enforcement.authorize_bound_read(token, "OPERATIONAL", receipt, **binding)
    with pytest.raises(PermissionError, match="ACTOR_UNVERIFIED"):
        enforcement.verify_lifecycle_owner(token)

    prior = store(tmp_path / "earlier", [moment(100), moment(99)])
    prior_token = prior.issue_owner_session("fixture-owner", enroll=True)
    with pytest.raises(PermissionError, match="TEMPORAL_EVIDENCE"):
        prior.verify_lifecycle_owner(prior_token)


@pytest.mark.parametrize("bad", [
    moment(101, wall=False),
    moment(101, uncertainty=TimeUncertainty.UNKNOWN),
    moment(101, uncertainty=TimeUncertainty.ESTIMATED, bound=1_000_000),
    moment(101, boot="other"),
    moment(101, mono=1),
    moment(99),
    moment(500, mono=101_000_000_000),
])
def test_uncertain_or_discontinuous_observations_withhold_authorization(tmp_path, bad):
    enforcement = store(tmp_path, [moment(100), bad])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    with pytest.raises(PermissionError, match="TEMPORAL_EVIDENCE"):
        enforcement.verify_lifecycle_owner(token)


def test_revocation_is_durable_across_subsequent_clock_regression(tmp_path):
    enforcement = store(tmp_path, [moment(100), moment(101), moment(102), moment(101)])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    enforcement.grant(token, "OPERATIONAL", operation="data", phase="read",
                      resource="fixture", purpose="inspect", scopes=["read"],
                      expires=200, declared=True)
    enforcement.revoke_session(token)
    with pytest.raises(PermissionError):
        enforcement.verify_lifecycle_owner(token)


def test_missing_source_and_source_exception_refuse_without_creating_authority(tmp_path):
    enforcement = store(tmp_path, [moment(100), None])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    with pytest.raises(TypeError, match="ClockReading"):
        enforcement.verify_lifecycle_owner(token)


def test_withdrawal_remains_durable_after_clock_regression(tmp_path):
    enforcement = store(tmp_path, [moment(100), moment(101), moment(102), moment(101)])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    receipt = enforcement.grant(token, "OPERATIONAL", operation="data", phase="read",
                                resource="fixture", purpose="inspect", scopes=["read"],
                                expires=200, declared=True)
    assert enforcement.withdraw(token, "OPERATIONAL", receipt)
    with pytest.raises(PermissionError, match="TEMPORAL_EVIDENCE"):
        enforcement.verify_lifecycle_owner(token)
    with sqlite3.connect(enforcement.directory / "enforcement.sqlite3") as db:
        assert db.execute("SELECT revoked FROM receipts WHERE id=?", (receipt,)).fetchone()[0] == 1


def test_mandatory_audit_failure_rolls_back_fixture_grant(tmp_path, monkeypatch):
    enforcement = store(tmp_path, [moment(100), moment(101)])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    def fail(*_):
        raise sqlite3.OperationalError("audit unavailable")
    monkeypatch.setattr(enforcement, "_append", fail)
    with pytest.raises(sqlite3.OperationalError, match="audit unavailable"):
        enforcement.grant(token, "OPERATIONAL", operation="data", phase="read",
                          resource="fixture", purpose="inspect", scopes=["read"],
                          expires=200, declared=True)
    with sqlite3.connect(enforcement.directory / "enforcement.sqlite3") as db:
        assert db.execute("SELECT count(*) FROM receipts").fetchone()[0] == 0


def test_concurrent_transactions_keep_observations_isolated(tmp_path):
    enforcement = store(tmp_path, [moment(100), moment(101), moment(102)])
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(enforcement.verify_lifecycle_owner, [token, token]))
    assert results == [None, None]
    assert enforcement.temporal_source.calls == 3


def test_legacy_clock_remains_active_when_fixture_validation_is_unselected(tmp_path):
    source = SequenceSource([moment(100, uncertainty=TimeUncertainty.UNKNOWN)])
    enforcement = LocalEnforcementStore(tmp_path / "governance", clock=lambda: 250,
                                        temporal_source=source, verify_presence=lambda *_: True,
                                        enrolled_only=True)
    token = enforcement.issue_owner_session("fixture-owner", enroll=True)
    with sqlite3.connect(enforcement.directory / "enforcement.sqlite3") as db:
        assert db.execute("SELECT issued, expires FROM sessions").fetchone() == (250, 550)
    assert token and source.calls == 1
