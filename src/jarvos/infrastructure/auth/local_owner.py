"""Explicit foreground Linux owner presence through the host PAM login policy."""

import ctypes
import os
import sys

from jarvos.paths import native_account_identity


_PAM_DISALLOW_NULL_AUTHTOK = 1
_PAM_USER = 2


def owner_principal():
    uid, _, _ = native_account_identity()
    return f"uid:{uid}"


def _foreground_terminal():
    if os.environ.get("SSH_CONNECTION") or not all(
        stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr)
    ):
        return False
    return os.tcgetpgrp(sys.stdin.fileno()) == os.getpgrp()


def _pam_login(username):
    pam = ctypes.CDLL("libpam.so.0")
    misc = ctypes.CDLL("libpam_misc.so.0")

    class Conversation(ctypes.Structure):
        _fields_ = [("function", ctypes.c_void_p), ("data", ctypes.c_void_p)]

    handle = ctypes.c_void_p()
    conversation = Conversation(ctypes.cast(misc.misc_conv, ctypes.c_void_p), None)
    pam.pam_start.argtypes = (
        ctypes.c_char_p, ctypes.c_char_p, ctypes.POINTER(Conversation), ctypes.POINTER(ctypes.c_void_p)
    )
    for name in ("pam_authenticate", "pam_acct_mgmt", "pam_end"):
        getattr(pam, name).argtypes = (ctypes.c_void_p, ctypes.c_int)
    pam.pam_get_item.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))

    username = os.fsencode(username)
    result = pam.pam_start(b"login", username, ctypes.byref(conversation), ctypes.byref(handle))
    if result:
        return False
    try:
        result = pam.pam_authenticate(handle, _PAM_DISALLOW_NULL_AUTHTOK)
        if not result:
            result = pam.pam_acct_mgmt(handle, _PAM_DISALLOW_NULL_AUTHTOK)
        if result:
            return False
        authenticated_user = ctypes.c_void_p()
        result = pam.pam_get_item(handle, _PAM_USER, ctypes.byref(authenticated_user))
        return not result and ctypes.cast(authenticated_user, ctypes.c_char_p).value == username
    finally:
        pam.pam_end(handle, result)


def verify_owner_presence(principal, role, channel, *, account=native_account_identity,
                          foreground=_foreground_terminal, authenticate=_pam_login):
    """Admit only the selected native principal through the foreground owner channel."""
    try:
        uid, username, _ = account()
        if (principal, role, channel) != (f"uid:{uid}", "owner", "native") or not foreground():
            return False
        return authenticate(username) is True
    except (OSError, ValueError):
        return False
