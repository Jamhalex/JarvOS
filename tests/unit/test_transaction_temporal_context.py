from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier

import pytest

from jarvos.infrastructure.storage.enforcement import LocalEnforcementStore
from jarvos.temporal.contract import (ClockReading, ClockStatus, TimeUncertainty,
                                      TransactionTemporalContext, current_transaction_time)


def observation(second):
    return ClockReading(datetime.fromtimestamp(second, timezone.utc), second * 1_000_000_000,
                        None, None, ClockStatus.AVAILABLE, ClockStatus.AVAILABLE,
                        ClockStatus.UNAVAILABLE, ClockStatus.UNAVAILABLE, TimeUncertainty.UNKNOWN)


class Source:
    def __init__(self, readings):
        self.readings = iter(readings)
        self.calls = 0

    def observe(self):
        self.calls += 1
        return next(self.readings)


def test_store_captures_one_observation_for_each_transaction(tmp_path):
    source = Source([observation(10), observation(11), observation(12)])
    store = LocalEnforcementStore(tmp_path / "store", temporal_source=source)
    for expected in (10, 11, 12):
        with store.transaction():
            assert current_transaction_time().reading == observation(expected)
            assert current_transaction_time().reading == observation(expected)
    assert source.calls == 3
    with pytest.raises(RuntimeError, match="No transaction"):
        current_transaction_time()


def test_explicit_refresh_replaces_observation_only_in_active_context():
    source = Source([observation(10), observation(12)])
    context = TransactionTemporalContext(source)
    with context:
        first = context.reading
        assert context.refresh() == observation(12)
        assert context.reading != first
    with pytest.raises(RuntimeError, match="inactive"):
        context.refresh()


def test_concurrent_contexts_remain_isolated():
    barrier = Barrier(2)
    sources = [Source([observation(20)]), Source([observation(30)])]

    def work(source, expected):
        with TransactionTemporalContext(source):
            barrier.wait()
            return current_transaction_time().reading.observed_at_utc.timestamp() == expected

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda values: work(*values), zip(sources, (20, 30))))
    assert results == [True, True]
    assert [source.calls for source in sources] == [1, 1]


def test_missing_evidence_is_retained_without_fabricating_values():
    missing = ClockReading(None, None, None, None, ClockStatus.UNAVAILABLE,
                           ClockStatus.UNAVAILABLE, ClockStatus.UNAVAILABLE,
                           ClockStatus.UNAVAILABLE, TimeUncertainty.UNKNOWN)
    with TransactionTemporalContext(Source([missing])) as context:
        assert context.reading == missing
        assert context.reading.observed_at_utc is None


def test_source_exception_and_transaction_interruption_clear_context(tmp_path):
    class Broken:
        def observe(self):
            raise OSError("clock unavailable")

    with pytest.raises(OSError, match="clock unavailable"):
        with TransactionTemporalContext(Broken()):
            pass
    with pytest.raises(RuntimeError, match="No transaction"):
        current_transaction_time()

    store = LocalEnforcementStore(tmp_path / "store", temporal_source=Source([observation(1)]))
    with pytest.raises(InterruptedError):
        with store.transaction():
            assert current_transaction_time().reading == observation(1)
            raise InterruptedError
    with pytest.raises(RuntimeError, match="No transaction"):
        current_transaction_time()


def test_default_store_keeps_legacy_clock_and_has_no_temporal_context(tmp_path):
    store = LocalEnforcementStore(tmp_path / "store", clock=lambda: 42)
    assert store.temporal_source is None
    with store.transaction():
        with pytest.raises(RuntimeError, match="No transaction"):
            current_transaction_time()


def test_temporal_context_cannot_be_reused_or_nested():
    source = Source([observation(1), observation(2)])
    context = TransactionTemporalContext(source)
    with context:
        nested = TransactionTemporalContext(source)
        with pytest.raises(RuntimeError, match="already active"):
            nested.__enter__()
    with pytest.raises(RuntimeError, match="cannot be reused"):
        with context:
            pass
