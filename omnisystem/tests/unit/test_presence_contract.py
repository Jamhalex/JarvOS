from omnisystem.packages.core.kernel import presence as presence_module


ALLOWED_TONES = {"calm", "alert", "neutral", "focused"}
ALLOWED_ORB_STATES = {"idle", "active", "thinking", "error_safe", "listening"}


def assert_voice_contract(presence: dict) -> None:
    voice = presence.get("voice", {})
    assert isinstance(voice.get("line"), str)
    assert voice.get("tone") in ALLOWED_TONES
    assert isinstance(voice.get("should_speak"), bool)
    assert presence.get("orb_state") in ALLOWED_ORB_STATES


def test_presence_contract_default_state() -> None:
    snapshot = {"state": "OPERATIONAL"}
    presence = presence_module.compute_presence(
        snapshot=snapshot,
        in_flight=0,
        overload=False,
        kill_switch=False,
        last_outcome="ok",
    )
    assert_voice_contract(presence)


def test_presence_contract_active_in_flight() -> None:
    snapshot = {"state": "OPERATIONAL"}
    presence = presence_module.compute_presence(
        snapshot=snapshot,
        in_flight=2,
        overload=False,
        kill_switch=False,
        last_outcome="ok",
    )
    assert presence["orb_state"] == "active"
    assert_voice_contract(presence)


def test_presence_contract_listening_flag() -> None:
    snapshot = {"state": "OPERATIONAL", "listening": True}
    presence = presence_module.compute_presence(
        snapshot=snapshot,
        in_flight=0,
        overload=False,
        kill_switch=False,
        last_outcome="ok",
    )
    assert presence["orb_state"] == "listening"
    assert_voice_contract(presence)
