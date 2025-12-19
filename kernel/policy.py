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
    def _effective_confidence(self, action: dict) -> float:
        confidence = action.get("confidence")
        if isinstance(confidence, (int, float)):
            return float(confidence)

        uncertainty = action.get("uncertainty")
        if isinstance(uncertainty, (int, float)):
            return max(0.0, min(1.0, 1.0 - float(uncertainty)))

        return 1.0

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

        confidence = self._effective_confidence(action)
        if privilege >= 2:
            if confidence < 0.5:
                return PolicyDecision(
                    allowed=False,
                    reason="Insufficient confidence for high-stakes action"
                )

        return PolicyDecision(
            allowed=True,
            reason="Policy check passed"
        )
