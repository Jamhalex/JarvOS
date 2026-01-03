"""Optional Ollama adapter for Frankenstein proposal generation."""

import json
import os
import socket
from typing import Any, Dict, List
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from omnisystem.packages.core.consent_audit import log_audit
from omnisystem.packages.jarvos.llm_router import build_llm_prompt, parse_llm_plan


DEFAULT_OLLAMA_HOST = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "llama3.1"


def _normalize_host(host: str) -> str:
    host = host.strip()
    if not host:
        return DEFAULT_OLLAMA_HOST
    if "://" not in host:
        return f"http://{host}"
    return host


def resolve_ollama_host() -> str:
    return _normalize_host(os.environ.get("OLLAMA_HOST", ""))


def ollama_available(host: str = "", timeout: float = 0.2) -> bool:
    target = _normalize_host(host or resolve_ollama_host())
    parsed = urlparse(target)
    port = parsed.port or 11434
    hostname = parsed.hostname or "127.0.0.1"
    try:
        with socket.create_connection((hostname, port), timeout=timeout):
            return True
    except OSError:
        return False


def _ollama_generate(prompt: str, host: str, model: str, timeout: float) -> str:
    target = _normalize_host(host)
    url = f"{target.rstrip('/')}/api/generate"
    payload = json.dumps({"model": model, "prompt": prompt, "stream": False}, ensure_ascii=True)
    request = Request(url, data=payload.encode("utf-8"), headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=timeout) as response:
        body = response.read().decode("utf-8")
    data = json.loads(body)
    return str(data.get("response", ""))


def generate_proposal(
    intent: str,
    tools: List[Dict[str, str]],
    timeout: float = 2.0,
) -> Dict[str, Any]:
    host = resolve_ollama_host()
    if not ollama_available(host=host, timeout=0.2):
        audit_id = log_audit(
            what="llm_unavailable",
            why="Ollama not reachable",
            data_used={"host": host},
            decision="DEGRADE",
            confidence=0.0,
        )
        return {
            "ok": False,
            "reason": "llm_unavailable",
            "audit_id": audit_id,
            "proposal": {"intent": intent, "plan": [], "confidence": 0.0},
        }
    model = os.environ.get("OMNISYSTEM_OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)
    prompt = build_llm_prompt(intent, tools)
    try:
        response = _ollama_generate(prompt, host, model, timeout=timeout)
        proposal = parse_llm_plan(response)
        return {"ok": True, "proposal": proposal, "host": host, "model": model}
    except Exception as exc:
        audit_id = log_audit(
            what="llm_error",
            why="Ollama proposal failed",
            data_used={"host": host, "model": model, "error": str(exc)},
            decision="DEGRADE",
            confidence=0.0,
        )
        return {
            "ok": False,
            "reason": "llm_error",
            "audit_id": audit_id,
            "proposal": {"intent": intent, "plan": [], "confidence": 0.0},
        }
