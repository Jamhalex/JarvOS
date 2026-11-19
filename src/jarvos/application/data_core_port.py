"""Storage operations consumed by the query use case."""

from typing import Any, Dict, List, Optional


class DataCore:
    """Minimal Data Core interface for reads and memory writes."""

    def list_records(self, filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def append_memory_entry(self, entry: Dict[str, Any]) -> str:
        raise NotImplementedError

    def list_memory_entries(self, limit: int = 100) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def runtime_location(self) -> str:
        return ""
