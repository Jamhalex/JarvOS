from typing import Any, Dict, List, Optional

from jarvos.infrastructure.storage.access_guard import load_core_access_token
from jarvos.infrastructure.storage import records as data_store
from jarvos.infrastructure.storage import derived_features as derived_store
from jarvos.infrastructure.storage import memory_log as memory_store


def store_record(record: Dict[str, Any], caller: str = "core") -> str:
    token = load_core_access_token()
    return data_store.store_record(record, access_token=token, caller=caller)


def list_records(
    filters: Optional[Dict[str, Any]] = None, caller: str = "core"
) -> List[Dict[str, Any]]:
    token = load_core_access_token()
    return data_store.list_records(filters or {}, access_token=token, caller=caller)


def get_record(record_id: str, caller: str = "core") -> Dict[str, Any]:
    token = load_core_access_token()
    return data_store.get_record(record_id, access_token=token, caller=caller)


def append_features(features: List[Dict[str, Any]], caller: str = "core") -> None:
    token = load_core_access_token()
    derived_store.append_features(features, access_token=token, caller=caller)


def list_features(subject_id: str = "", caller: str = "core") -> List[Dict[str, Any]]:
    token = load_core_access_token()
    return derived_store.list_features(subject_id=subject_id, access_token=token, caller=caller)


def append_memory_entry(entry: Dict[str, Any], caller: str = "core") -> str:
    token = load_core_access_token()
    return memory_store.append_memory_entry(entry, access_token=token, caller=caller)


def list_memory_entries(limit: int = 100, caller: str = "core") -> List[Dict[str, Any]]:
    token = load_core_access_token()
    return memory_store.list_memory_entries(limit=limit, access_token=token, caller=caller)


def get_memory_entry(memory_id: str, caller: str = "core") -> Dict[str, Any]:
    token = load_core_access_token()
    return memory_store.get_memory_entry(memory_id, access_token=token, caller=caller)
