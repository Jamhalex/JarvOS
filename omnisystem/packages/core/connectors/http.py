import json
import re
from typing import Any, Dict, Tuple
from urllib.parse import urlparse
from urllib.request import Request, urlopen


REDACT_HEADER_KEYS = {"authorization", "cookie", "set-cookie", "x-api-key"}
REDACT_BODY_KEYS = {"authorization", "token", "access_token", "refresh_token", "cookie", "password"}


def redact_headers(headers: Dict[str, str]) -> Dict[str, str]:
    redacted = {}
    for key, value in (headers or {}).items():
        if key.lower() in REDACT_HEADER_KEYS:
            redacted[key] = "<redacted>"
        else:
            redacted[key] = value
    return redacted


def _redact_text(text: str) -> str:
    patterns = [
        r"(authorization=)[^&\\s]+",
        r"(access_token=)[^&\\s]+",
        r"(refresh_token=)[^&\\s]+",
        r"(token=)[^&\\s]+",
        r"(password=)[^&\\s]+",
        r"(cookie=)[^&\\s]+",
    ]
    out = text
    for pattern in patterns:
        out = re.sub(pattern, r"\\1<redacted>", out, flags=re.IGNORECASE)
    return out


def redact_body(body: Any) -> Any:
    if body is None:
        return None
    if isinstance(body, (bytes, bytearray)):
        return "<redacted_bytes>"
    if isinstance(body, dict):
        redacted = {}
        for key, value in body.items():
            if str(key).lower() in REDACT_BODY_KEYS:
                redacted[key] = "<redacted>"
            else:
                redacted[key] = value
        return redacted
    if isinstance(body, list):
        return [redact_body(item) for item in body]
    if isinstance(body, str):
        return _redact_text(body)
    return body


def send_http(
    method: str,
    url: str,
    headers: Dict[str, str],
    body: Any,
    timeout: int = 10,
) -> Dict[str, Any]:
    data = None
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode("utf-8")
            headers = {**(headers or {}), "Content-Type": "application/json"}
        elif isinstance(body, (bytes, bytearray)):
            data = body
        else:
            data = str(body).encode("utf-8")
    req = Request(url, data=data, method=method.upper())
    for key, value in (headers or {}).items():
        req.add_header(key, value)
    with urlopen(req, timeout=timeout) as resp:
        status = resp.getcode()
        resp_headers = dict(resp.headers.items())
        resp_body = resp.read().decode("utf-8", errors="replace")
    return {"status": status, "headers": resp_headers, "body": resp_body, "url": urlparse(url).geturl()}
