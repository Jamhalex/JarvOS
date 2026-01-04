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
DEFAULT_OLLAMA_FAST_MODEL = "llama3.1"
DEFAULT_OLLAMA_DEEP_MODEL = "llama3.1"


def _normalize_host(host: str) -> str:
    host = host.strip()
    if not host:
        return DEFAULT_OLLAMA_HOST
    if "://" not in host:
        return f"http://{host}"
    return host


def resolve_ollama_host() -> str:
    return _normalize_host(os.environ.get("OLLAMA_HOST", ""))


def resolve_ollama_model(route: str = "", model_hint: str = "") -> Dict[str, str]:
    route = (route or "").strip().lower()
    model_hint = (model_hint or "").strip()
    if model_hint.startswith("ollama/"):
        model_hint = model_hint.split("/", 1)[1]
    if model_hint:
        return {"model": model_hint, "route": route or "custom"}
    if route == "deep":
        model = os.environ.get("OMNISYSTEM_OLLAMA_DEEP_MODEL", DEFAULT_OLLAMA_DEEP_MODEL)
    else:
        model = os.environ.get("OMNISYSTEM_OLLAMA_FAST_MODEL", DEFAULT_OLLAMA_FAST_MODEL)
        route = "fast"
    return {"model": model, "route": route}


def choose_route(intent: str) -> str:
    text = (intent or "").strip().lower()
    if len(text) > 180 or "plan" in text or "estrategia" in text:
        return "deep"
    return "fast"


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
    route: str = "",
    model_hint: str = "",
) -> Dict[str, Any]:
    host = resolve_ollama_host()
    route = route or choose_route(intent)
    model_info = resolve_ollama_model(route=route, model_hint=model_hint)
    model = model_info["model"]
    if not ollama_available(host=host, timeout=0.2):
        audit_id = log_audit(
            what="llm_unavailable",
            why="Ollama not reachable",
            data_used={"host": host, "model": model, "route": route},
            decision="DEGRADE",
            confidence=0.0,
        )
        return {
            "ok": False,
            "reason": "llm_unavailable",
            "audit_id": audit_id,
            "route": route,
            "model": model,
            "proposal": {"intent": intent, "plan": [], "confidence": 0.0},
        }
    prompt = build_llm_prompt(intent, tools)
    try:
        response = _ollama_generate(prompt, host, model, timeout=timeout)
        proposal = parse_llm_plan(response)
        return {
            "ok": True,
            "proposal": proposal,
            "host": host,
            "model": model,
            "route": route,
        }
    except Exception as exc:
        audit_id = log_audit(
            what="llm_error",
            why="Ollama proposal failed",
            data_used={"host": host, "model": model, "route": route, "error": str(exc)},
            decision="DEGRADE",
            confidence=0.0,
        )
        return {
            "ok": False,
            "reason": "llm_error",
            "audit_id": audit_id,
            "route": route,
            "model": model,
            "proposal": {"intent": intent, "plan": [], "confidence": 0.0},
        }


def build_llm_status() -> Dict[str, Any]:
    host = resolve_ollama_host()
    available = False
    error = ""
    try:
        available = ollama_available(host=host, timeout=0.2)
    except Exception as exc:
        error = str(exc)
    return {
        "available": available,
        "host": host,
        "models": {
            "default": os.environ.get("OMNISYSTEM_OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL),
            "fast": os.environ.get("OMNISYSTEM_OLLAMA_FAST_MODEL", DEFAULT_OLLAMA_FAST_MODEL),
            "deep": os.environ.get("OMNISYSTEM_OLLAMA_DEEP_MODEL", DEFAULT_OLLAMA_DEEP_MODEL),
        },
        "error": error,
    }
