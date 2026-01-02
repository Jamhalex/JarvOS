"""Data Core interface stub for the JarvOS heartbeat runtime."""

from typing import Any, Dict, List, Optional

from omnisystem.packages.core.data_access import data_core as core_data_core


class DataCore:
    """Minimal Data Core interface for reads and memory writes."""

    def list_records(self, filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def append_memory_entry(self, entry: Dict[str, Any]) -> str:
        raise NotImplementedError

    def list_memory_entries(self, limit: int = 100) -> List[Dict[str, Any]]:
        raise NotImplementedError


class CoreDataCore(DataCore):
    """Wrapper around core data access helpers."""

    def list_records(self, filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        return core_data_core.list_records(filters=filters or {}, caller="jarvos_heartbeat")

    def append_memory_entry(self, entry: Dict[str, Any]) -> str:
        return core_data_core.append_memory_entry(entry, caller="jarvos_heartbeat")

    def list_memory_entries(self, limit: int = 100) -> List[Dict[str, Any]]:
        return core_data_core.list_memory_entries(limit=limit, caller="jarvos_heartbeat")


class NullDataCore(DataCore):
    """Safe fallback that performs no reads or writes."""

    def list_records(self, filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        return []

    def append_memory_entry(self, entry: Dict[str, Any]) -> str:
        return ""

    def list_memory_entries(self, limit: int = 100) -> List[Dict[str, Any]]:
        return []


def get_default_data_core() -> DataCore:
    """Return the default Data Core implementation."""
    return CoreDataCore()
