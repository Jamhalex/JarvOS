from datetime import datetime, timedelta, timezone

from omnisystem.packages.core.experiments import frankenstein_data_core as dc


def test_timeline_append_and_query(tmp_path):
    base = tmp_path / "data_core"
    ts1 = "2024-01-01T00:00:00+00:00"
    ts2 = "2024-01-01T01:00:00+00:00"
    dc.append_event(
        {
            "event": "TEST_AUDIT",
            "decision": "ALLOW",
            "actor": "tester",
            "reason": "unit",
            "ts": ts1,
        },
        kind="audit_log",
        base_dir=str(base),
    )
    dc.append_event(
        {
            "source": "agent_smith",
            "type": "navigation",
            "confidence": 0.9,
            "payload_min": {"url": "https://example.com"},
            "ts": ts2,
        },
        kind="agent_event",
        base_dir=str(base),
    )
    dc.write_snapshot({"state": "OPERATIONAL", "ts": ts1}, base_dir=str(base))

    events = dc.query_timeline(base_dir=str(base), limit=10)
    assert len(events) == 3
    assert events[0]["ts"] == ts2


def test_get_moment_returns_latest_snapshot(tmp_path):
    base = tmp_path / "data_core"
    ts1 = "2024-01-01T00:00:00+00:00"
    ts2 = "2024-01-01T02:00:00+00:00"
    dc.write_snapshot({"state": "INIT", "ts": ts1}, base_dir=str(base))
    dc.write_snapshot({"state": "OPERATIONAL", "ts": ts2}, base_dir=str(base))

    moment = dc.get_moment(ts2, base_dir=str(base))
    assert moment["snapshot"]["state"] == "OPERATIONAL"
    assert moment["snapshot"]["ts"] == ts2


def test_normalize_agent_event(tmp_path):
    base = tmp_path / "data_core"
    normalized = dc.normalize_agent_event({"type": "audio_transcript", "payload_min": {"t": "x"}})
    assert normalized["type"] == "audio_transcript"
    assert normalized["source"] == "agent_smith"
    assert isinstance(normalized["confidence"], float)
    dc.append_event(normalized, kind="agent_event", base_dir=str(base))


def test_modes_and_streaks(tmp_path):
    base = tmp_path / "data_core"
    modes = dc.update_modes({"nani_mode": True, "streak_mode": True}, base_dir=str(base))
    assert modes["nani_mode"] is True
    assert modes["streak_mode"] is True

    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    day1 = start.date().isoformat()
    day2 = (start + timedelta(days=1)).date().isoformat()
    streaks = dc.record_streak_activity(day1, base_dir=str(base))
    assert streaks["current_streak"] == 1
    streaks = dc.record_streak_activity(day2, base_dir=str(base))
    assert streaks["current_streak"] == 2
