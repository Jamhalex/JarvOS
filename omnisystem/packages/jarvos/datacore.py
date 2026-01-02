"""Data Core interface stub for the JarvOS heartbeat runtime."""

import json
import os
import ssl
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from omnisystem.packages.core.data_access import data_core as core_data_core


class DataCore:
    """Minimal Data Core interface for reads and memory writes."""

    def list_records(self, filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def append_memory_entry(self, entry: Dict[str, Any]) -> str:
        raise NotImplementedError

    def list_memory_entries(self, limit: int = 100) -> List[Dict[str, Any]]:
        raise NotImplementedError


def _default_api_url() -> str:
    override = os.environ.get("OMNISYSTEM_API_URL")
    if override:
        return override.rstrip("/")
    port = os.environ.get("OMNISYSTEM_PORT", "7788")
    return f"https://127.0.0.1:{port}"


class ApiDataCore(DataCore):
    """HTTP client for the local Data Core API."""

    def __init__(self, base_url: str = "") -> None:
        self.base_url = base_url or _default_api_url()
        self._context = ssl._create_unverified_context()

    def _request(self, method: str, path: str, payload: Optional[Dict[str, Any]] = None, params=None) -> dict:
        url = f"{self.base_url}{path}"
        if params:
            query = urlencode({k: v for k, v in params.items() if v is not None})
            if query:
                url = f"{url}?{query}"
        data = json.dumps(payload, ensure_ascii=True).encode("utf-8") if payload is not None else None
        req = Request(url, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        with urlopen(req, timeout=2, context=self._context) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def list_records(self, filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        params = filters or {}
        response = self._request("GET", "/data-core/items", params=params)
        return response.get("items") or []

    def append_memory_entry(self, entry: Dict[str, Any]) -> str:
        response = self._request("POST", "/memory/log", payload=entry)
        return str(response.get("entry_id") or response.get("memory_id") or "")

    def list_memory_entries(self, limit: int = 100) -> List[Dict[str, Any]]:
        response = self._request("GET", "/memory/log", params={"limit": limit})
        return response.get("entries") or []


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
    return ApiDataCore()
