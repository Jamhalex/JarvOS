"""
JarvOS Kernel: Resonance Gate

Minimal uncertainty handling for high-stakes actions.
"""

from typing import Any, Dict


class ResonanceGate:
    def __init__(self, min_confidence: float = 0.5):
        self.min_confidence = min_confidence

    def _effective_confidence(self, action: Dict[str, Any]) -> float:
        confidence = action.get("confidence")
        if isinstance(confidence, (int, float)):
            return float(confidence)

        uncertainty = action.get("uncertainty")
        if isinstance(uncertainty, (int, float)):
            return max(0.0, min(1.0, 1.0 - float(uncertainty)))

        return 0.0

    def evaluate(self, action: Dict[str, Any]) -> Dict[str, Any]:
        privilege = action.get("privilege_level", 0)
        if privilege < 2:
            return {"allowed": True, "reason": "Resonance not required for low-stakes action"}

        confidence = self._effective_confidence(action)
        if confidence < self.min_confidence:
            return {
                "allowed": False,
                "reason": "Insufficient confidence for high-stakes action",
                "confidence": confidence,
            }

        return {"allowed": True, "reason": "Resonance threshold met", "confidence": confidence}
