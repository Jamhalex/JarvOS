from typing import Dict

from omnisystem.packages.core.identity.session_vault import load_session, store_session


def get_auth_method(domain: str) -> str:
    return "MANUAL"


def request_passkey(domain: str) -> Dict:
    return {"status": "unavailable", "domain": domain}


def store_session_blob(domain: str, encrypted_session_blob: Dict, ttl_minutes: int) -> Dict:
    return store_session(domain, encrypted_session_blob, ttl_minutes)


def load_session_blob(domain: str) -> Dict:
    return load_session(domain)
