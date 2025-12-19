"""
JarvOS mock decision stub.
"""


def jarvos_decide(intent: str, context: dict) -> dict:
    intent_text = (intent or "").lower()
    time_spent = context.get("time_spent_minutes", 0) if isinstance(context, dict) else 0

    if "why" in intent_text:
        return {
            "action": "REFLECT",
            "message": "Let's pause and reflect on the intention behind this request.",
            "confidence": 0.7,
        }

    if isinstance(time_spent, (int, float)) and time_spent > 20:
        return {
            "action": "INTERVENE",
            "message": "You've been engaged for a while; a short pause could help.",
            "confidence": 0.75,
        }

    return {
        "action": "NONE",
        "message": "No intervention is needed right now.",
        "confidence": 0.4,
    }
