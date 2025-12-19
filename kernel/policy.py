"""
JarvOS Kernel: Policy Engine

Enforces the JarvOS Constitution.
Every action must be approved or denied here.
"""

from datetime import datetime


class PolicyDecision:
    def __init__(self, allowed: bool, reason: str):
        self.allowed = allowed
        self.reason = reason
        self.timestamp = datetime.utcnow()


class PolicyEngine:
    def evaluate(self, action: dict) -> PolicyDecision:
        """
        Evaluate an action against constitutional rules.

        action must declare:
        - name
        - privilege_level
        """

        privilege = action.get("privilege_level")

        if privilege is None:
            return PolicyDecision(
                allowed=False,
                reason="Missing privilege level declaration"
            )

        if not isinstance(privilege, int) or privilege < 0 or privilege > 3:
            return PolicyDecision(
                allowed=False,
                reason="Invalid privilege level"
            )

        confidence = action.get("confidence", 1.0)
        if privilege >= 2 and isinstance(confidence, (int, float)):
            if confidence < 0.5:
                return PolicyDecision(
                    allowed=False,
                    reason="Insufficient confidence for high-stakes action"
                )

        return PolicyDecision(
            allowed=True,
            reason="Policy check passed"
        )
