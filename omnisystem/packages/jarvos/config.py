import os


def jarvos_mode() -> str:
    return os.environ.get("JARVOS_MODE", "READ_ONLY").upper()
