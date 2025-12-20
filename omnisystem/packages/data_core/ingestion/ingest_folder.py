import mimetypes
import os
from typing import Any, Dict, List

from omnisystem.packages.core.crypto.crypto import is_crypto_available
from omnisystem.packages.data_core.blob_store import store_blob
from omnisystem.packages.data_core.utils.hash import sha256_file


def ingest_folder(
    path: str,
    mode: str = "inventory",
    include_hashes: bool = False,
    access_token: str = "",
    caller: str = "core",
) -> Dict[str, Any]:
    records: List[Dict[str, Any]] = []
    total_bytes = 0
    file_count = 0
    for root, _, files in os.walk(path):
        for name in files:
            file_path = os.path.join(root, name)
            rel_path = os.path.relpath(file_path, path)
            stat = os.stat(file_path)
            ext = os.path.splitext(name)[1].lstrip(".").lower()
            mime, _ = mimetypes.guess_type(file_path)
            entry = {
                "relative_path": rel_path,
                "size": int(stat.st_size),
                "mtime": int(stat.st_mtime),
                "file_type": ext,
                "mime": mime or "application/octet-stream",
            }
            if include_hashes:
                entry["sha256"] = sha256_file(file_path)
            if mode == "copy":
                if not is_crypto_available():
                    raise RuntimeError("Encryption unavailable for copy mode")
                blob_id, created = store_blob(file_path, access_token=access_token, caller=caller)
                entry["blob_id"] = blob_id
                entry["blob_created"] = created
            records.append(entry)
            total_bytes += int(stat.st_size)
            file_count += 1
    summary = {"file_count": file_count, "total_bytes": total_bytes}
    return {"mode": mode, "path": path, "files": records, "summary": summary}
