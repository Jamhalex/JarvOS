import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def _runtime_dir() -> str:
    return os.environ.get(
        "OMNISYSTEM_RUNTIME_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".runtime")),
    )


def send_email(
    to: str,
    subject: str,
    body_text: str,
    attachments: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    runtime_dir = _runtime_dir()
    outbox_dir = os.path.join(runtime_dir, "outbox")
    os.makedirs(outbox_dir, exist_ok=True)
    message_id = uuid.uuid4().hex
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    filename = f"{timestamp}_{message_id}.eml"
    path = os.path.join(outbox_dir, filename)
    attachment_lines = []
    for attachment in attachments or []:
        attachment_lines.append(
            f"- {attachment.get('name','attachment')} ({attachment.get('path','')})"
        )
    content = "\n".join(
        [
            f"To: {to}",
            f"Subject: {subject}",
            f"Message-Id: <{message_id}@omnisystem.local>",
            "",
            body_text,
            "",
            "Attachments:",
            "\n".join(attachment_lines) if attachment_lines else "(none)",
        ]
    )
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return {"outbox_path": path, "message_id": message_id}
