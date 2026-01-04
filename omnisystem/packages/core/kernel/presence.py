from typing import Dict, List


def compute_presence(
    snapshot: Dict[str, object],
    in_flight: int,
    overload: bool,
    kill_switch: bool,
    last_outcome: str,
) -> Dict[str, object]:
    state = str(snapshot.get("state") or "")
    tags: List[str] = []
    orb_state = "idle"
    tone = "neutral"
    line = "En espera. Listo para comandos."
    should_speak = False

    if snapshot.get("listening"):
        orb_state = "listening"
        tone = "calm"
        line = "Escucho tus órdenes. No hay chat libre."
        tags.append("listening")
    elif kill_switch:
        orb_state = "error_safe"
        tone = "alert"
        line = "Kill switch activo. Sistema en pausa."
        tags.extend(["kill_switch", "error_safe"])
        should_speak = True
    elif state == "ERROR_SAFE":
        orb_state = "error_safe"
        tone = "alert"
        line = "Modo seguro activo. Operando con cautela."
        tags.append("error_safe")
        should_speak = True
    elif overload or in_flight >= 6:
        orb_state = "error_safe"
        tone = "alert"
        line = "Carga alta. Priorizo estabilidad."
        tags.append("overload")
        should_speak = True
    elif snapshot.get("intent_in_progress"):
        orb_state = "thinking"
        tone = "focused"
        line = "Procesando. Dame un segundo."
        tags.append("intent")
    elif in_flight > 0:
        orb_state = "active"
        tone = "focused"
        line = "Operando tareas en curso."
        tags.append("active")
    elif last_outcome in {"blocked", "denied"}:
        orb_state = "error_safe"
        tone = "alert"
        line = "Acción bloqueada por seguridad."
        tags.extend(["policy_block", "error_safe"])
        should_speak = True
    elif last_outcome == "error":
        orb_state = "error_safe"
        tone = "alert"
        line = "Detecté un fallo. Mantengo modo seguro."
        tags.append("error")
        should_speak = True
    else:
        tags.append("limits_ok")

    return {
        "orb_state": orb_state,
        "voice": {"line": line, "tone": tone, "should_speak": should_speak},
        "tags": tags,
    }
