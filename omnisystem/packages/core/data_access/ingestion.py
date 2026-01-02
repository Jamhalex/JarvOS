from typing import Any, Dict, Optional

from omnisystem.packages.core.data_access.guard import load_core_access_token
from omnisystem.packages.data_core.ingestion.ingest_folder import ingest_folder as _ingest_folder


def ingest_folder(
    path: str, mode: str = "inventory", include_hashes: bool = False, caller: str = "core"
) -> Dict[str, Any]:
    """
    Core wrapper for data_core ingestion.

    Security note:
    - Inventory mode without hashes is treated as low-risk metadata enumeration and does not require a core access token.
    - Any other mode (or inventory with hashes) requires a core access token.
    """
    access_token: Optional[str] = None

    # Require token only when the operation is beyond low-risk inventory.
    if mode != "inventory" or include_hashes:
        access_token = load_core_access_token()

    return _ingest_folder(
        path,
        mode=mode,
        include_hashes=include_hashes,
        access_token=access_token or "",
        caller=caller,
    )
