# kernel/channels.py
CHANNELS = {
    "headset": {"can_request": True,  "can_confirm": False},
    "watch":   {"can_request": False, "can_confirm": True},
    "phone":   {"can_request": True,  "can_confirm": True},
    "api":     {"can_request": True,  "can_confirm": True},
}

