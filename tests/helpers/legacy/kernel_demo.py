"""Demonstrate two synthetic kernel decisions without a production listener."""

from pathlib import Path
from tempfile import TemporaryDirectory

from jarvos.application.event_bus import EventBus
from tests.helpers.legacy.gate import ActionGate


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        bus = EventBus()
        ActionGate(bus, str(Path(directory) / "audit.log"))
        bus.subscribe("ACTION_EXECUTED", lambda payload: print("POLICY ALLOW", payload))
        bus.subscribe("ACTION_REFUSED", lambda payload: print("POLICY REFUSE", payload))
        bus.publish("ACTION_REQUESTED", {"name": "FOCUS_START", "privilege_level": 1})
        bus.publish("ACTION_REQUESTED", {"name": "DELETE_ALL_MEMORY"})
