"""
JarvOS mock decision stub.
"""


def jarvos_decide(intent: str, context: dict) -> dict:
    intent_text = (intent or "").lower()
    time_spent = context.get("time_spent_minutes", 0) if isinstance(context, dict) else 0

    if "why" in intent_text:
        return {
            "action": "REFLECT",
            "message": "Vale la pena detenerse un momento.",
            "reason": "Pediste una explicación.",
            "confidence": 0.7,
        }

    if isinstance(time_spent, (int, float)) and time_spent > 20:
        return {
            "action": "INTERVENE",
            "message": "Un descanso corto puede ayudar.",
            "reason": "Ha pasado un rato largo.",
            "confidence": 0.75,
        }

    return {
        "action": "NONE",
        "message": "Todo puede seguir igual.",
        "reason": "No hay señales suficientes.",
        "confidence": 0.4,
    }
