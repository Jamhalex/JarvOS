class JarvOSState:
    def __init__(self):
        self.sanctuary_enabled = False
        self.last_channel = None  # last known source channel (headset/phone/laptop/watch/alexa)

STATE = JarvOSState()

