"""
JarvOS Kernel: Command Bus

All events in JarvOS flow through this bus.
No module or interface may execute actions directly.
"""

from typing import Callable, Dict, List


class EventBus:
    def __init__(self):
        self.subscribers: Dict[str, List[Callable]] = {}

    def subscribe(self, event_type: str, handler: Callable):
        if event_type not in self.subscribers:
            self.subscribers[event_type] = []
        self.subscribers[event_type].append(handler)

    def publish(self, event_type: str, payload: dict):
        handlers = self.subscribers.get(event_type, [])
        for handler in handlers:
            handler(payload)

