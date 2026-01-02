from omnisystem.packages.core.kernel.bus import EventBus
from omnisystem.packages.core.kernel.gate import ActionGate


def on_executed(payload):
    print("✅ EXECUTED:", payload)


def on_refused(payload):
    print("⛔ REFUSED:", payload)


if __name__ == "__main__":
    bus = EventBus()
    gate = ActionGate(bus)

    bus.subscribe("ACTION_EXECUTED", on_executed)
    bus.subscribe("ACTION_REFUSED", on_refused)

    # Test 1: valid action
    bus.publish("ACTION_REQUESTED", {"name": "FOCUS_START", "privilege_level": 1})

    # Test 2: invalid action (missing privilege)
    bus.publish("ACTION_REQUESTED", {"name": "DELETE_ALL_MEMORY"})
