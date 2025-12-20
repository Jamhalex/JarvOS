from typing import Any, Dict

from omnisystem.packages.core.data_access.guard import load_core_access_token
from omnisystem.packages.data_core.ingestion.ingest_folder import ingest_folder as _ingest_folder


def ingest_folder(
    path: str, mode: str = "inventory", include_hashes: bool = False, caller: str = "core"
) -> Dict[str, Any]:
    token = load_core_access_token()
    return _ingest_folder(
        path,
        mode=mode,
        include_hashes=include_hashes,
        access_token=token,
        caller=caller,
    )
