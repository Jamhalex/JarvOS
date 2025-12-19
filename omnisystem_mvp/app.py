"""
Omnisystem MVP local HTTP API.
"""

import json
import sqlite3
from datetime import datetime, timedelta
import os

from flask import Flask, request, Response

import db
from jarvos_mock import jarvos_decide

app = Flask(__name__)
EXPORTS_DIR = os.path.join(os.path.dirname(__file__), "exports")
CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.json")
# Self-test: POST /event and confirm it appears in the DB.


def shape_response(action, reason, context_summary):
    # Self-test: responses stay under 3 sentences and remain calm.
    what = context_summary or "Recibí tu mensaje."
    why = reason or "No hay señales suficientes."

    if action == "REFLECT":
        did = "Haré una pausa breve para reflejar."
    elif action == "INTERVENE":
        did = "Haré una intervención suave."
    else:
        did = "No haré ninguna acción."

    return f"{what} {why} {did}"


def _now_iso():
    return datetime.utcnow().isoformat() + "Z"


def _db_path():
    return db.DB_PATH


def _journal_stats():
    today = datetime.utcnow().date().isoformat()
    yesterday = (datetime.utcnow().date() - timedelta(days=1)).isoformat()
    conn = sqlite3.connect(_db_path())
    try:
        cur = conn.execute(
            "SELECT COUNT(*) FROM journal WHERE ts LIKE ?",
            (f"{today}%",),
        )
        today_count = cur.fetchone()[0]
        cur = conn.execute(
            "SELECT COUNT(*) FROM journal WHERE ts LIKE ?",
            (f"{yesterday}%",),
        )
        yesterday_count = cur.fetchone()[0]
    finally:
        conn.close()
    return today_count, yesterday_count


def _get_mode():
    if not os.path.exists(CONFIG_PATH):
        return "soft"
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        mode = data.get("mode", "soft")
        return mode if mode in ("soft", "strict") else "soft"
    except Exception:
        return "soft"


@app.route("/event", methods=["POST"])
def post_event():
    data = request.get_json(silent=True) or {}
    source = data.get("source")
    event_type = data.get("type")
    domain = data.get("domain")
    payload = data.get("payload")

    if not source or not event_type:
        return {"error": "Missing source or type"}, 400

    if isinstance(payload, str):
        payload_text = payload
    else:
        payload_text = json.dumps(payload)
    db.insert_event(_now_iso(), source, event_type, domain, payload_text)
    return {"status": "ok"}


@app.route("/journal", methods=["POST"])
def post_journal():
    # Self-test: write a journal entry and confirm linked_event_ids are stored.
    data = request.get_json(silent=True) or {}
    entry = data.get("entry")
    if not entry:
        return {"error": "Missing entry"}, 400
    now = datetime.utcnow()
    start = (now - timedelta(minutes=15)).isoformat() + "Z"
    end = (now + timedelta(minutes=15)).isoformat() + "Z"
    linked_ids = db.fetch_event_ids_between(start, end)
    entry_payload = json.dumps({"text": entry, "linked_event_ids": linked_ids})
    db.insert_journal(now.isoformat() + "Z", entry_payload)
    return {"status": "saved"}


@app.route("/interact", methods=["POST"])
def post_interact():
    data = request.get_json(silent=True) or {}
    user_input = data.get("input", "")
    intent = user_input or ""
    normalized = intent.strip().lower()

    if normalized == "today":
        time_totals = db.top_domains_today()
        alerts = db.attention_alerts_today()
        total_minutes = sum(ms for _domain, ms in time_totals) / 60000 if time_totals else 0

        lines = []
        if time_totals:
            lines.append("Hoy:")
            for domain, ms in time_totals[:3]:
                minutes = round(ms / 60000)
                lines.append(f"- {domain}: {minutes} min")
            lines.append(f"Total: {round(total_minutes)} min")
        else:
            summary = db.get_today_summary()
            total_events = sum(item.get("total_events", 0) for item in summary)
            lines.append(f"Total events today: {total_events}.")
            for item in summary[:3]:
                lines.append(f"- {item.get('domain')}: {item.get('total_events')}")

        if alerts:
            lines.append("Alertas de atención:")
            for domain, count in list(alerts.items())[:3]:
                lines.append(f"- {domain}: {count}")

        return Response("\n".join(lines[:8]), mimetype="text/plain")

    if normalized == "why last":
        last = db.get_last_audit()
        if not last:
            return Response("No audit entries yet.", mimetype="text/plain")

        try:
            jarvos_response = json.loads(last.get("jarvos_response") or "{}")
        except Exception:
            jarvos_response = {}
        user_text = last.get("user_input") or ""
        shaped = shape_response(
            jarvos_response.get("action", "NONE"),
            jarvos_response.get("reason") or jarvos_response.get("message"),
            f"Revisé tu última entrada: {user_text}.",
        )
        return Response(shaped, mimetype="text/plain")

    if normalized == "when i wrote this":
        conn = sqlite3.connect(_db_path())
        try:
            row = conn.execute(
                "SELECT ts, entry FROM journal ORDER BY id DESC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()

        if not row:
            return Response("No journal entries yet.", mimetype="text/plain")

        journal_ts = row[0]
        try:
            entry_data = json.loads(row[1] or "{}")
        except Exception:
            entry_data = {"text": row[1]}

        try:
            center = datetime.fromisoformat(journal_ts.replace("Z", ""))
        except Exception:
            center = datetime.utcnow()
        start = (center - timedelta(minutes=15)).isoformat() + "Z"
        end = (center + timedelta(minutes=15)).isoformat() + "Z"
        events = db.fetch_events_between(start, end)

        domain_counts = {}
        alert_found = False
        for ev in events:
            domain = ev.get("domain") or "unknown"
            domain_counts[domain] = domain_counts.get(domain, 0) + 1
            if ev.get("type") == "ATTENTION_PATTERN_DETECTED":
                alert_found = True

        lines = []
        if domain_counts:
            top_domain = max(domain_counts.items(), key=lambda item: item[1])[0]
            lines.append(f"En ese momento, el foco estuvo en {top_domain}.")
        else:
            lines.append("No hubo eventos cercanos a ese momento.")

        if alert_found:
            lines.append("Hubo una alerta de atención cerca de ese momento.")
        else:
            lines.append("No hubo alertas de atención cerca de ese momento.")

        if entry_data.get("text"):
            lines.append("La entrada fue registrada con calma.")

        return Response("\n".join(lines[:4]), mimetype="text/plain")

    if normalized in ("export all", "export today"):
        os.makedirs(EXPORTS_DIR, exist_ok=True)
        stamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        if normalized == "export all":
            export_data = db.export_all_rows()
            filename = f"omnisystem_export_all_{stamp}.json"
        else:
            export_data = db.export_today_rows()
            filename = f"omnisystem_export_today_{stamp}.json"

        path = os.path.join(EXPORTS_DIR, filename)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(export_data, f)

        return Response(f"Exported to {path}", mimetype="text/plain")

    if normalized == "delete all":
        db.insert_audit(
            _now_iso(),
            user_input,
            json.dumps({"intent": "delete all"}),
            json.dumps({"action": "PROMPT"}),
            json.dumps({"status": "pending_confirmation"}),
        )
        return Response("Type: confirm delete all", mimetype="text/plain")

    if normalized == "confirm delete all":
        db.insert_audit(
            _now_iso(),
            user_input,
            json.dumps({"intent": "confirm delete all"}),
            json.dumps({"action": "DELETE"}),
            json.dumps({"status": "confirmed"}),
        )
        db.wipe_all()
        return Response("All data deleted.", mimetype="text/plain")

    context = {"time_spent_minutes": 0}
    decision = jarvos_decide(intent, context)
    jarvos_request = {"intent": intent, "context": context}
    shaped = shape_response(
        decision.get("action"),
        decision.get("reason") or decision.get("message"),
        "Escuché tu mensaje.",
    )
    result = {"action": decision.get("action"), "shaped": shaped}

    db.insert_audit(
        _now_iso(),
        user_input,
        json.dumps(jarvos_request),
        json.dumps(decision),
        json.dumps(result),
    )

    return Response(shaped, mimetype="text/plain")


@app.route("/morning", methods=["GET"])
def get_morning():
    yesterday_prefix = (datetime.utcnow().date() - timedelta(days=1)).isoformat()
    time_totals = db.time_by_domain_for_date(yesterday_prefix)
    mode = _get_mode()

    conn = sqlite3.connect(_db_path())
    try:
        rows = conn.execute(
            "SELECT domain, COUNT(*) AS total_events FROM events WHERE ts LIKE ? GROUP BY domain ORDER BY total_events DESC",
            (f"{yesterday_prefix}%",),
        ).fetchall()
    finally:
        conn.close()

    total_events = sum(row[1] for row in rows) if rows else 0
    top_domain = rows[0][0] if rows else None

    lines = ["Buenos días.", "Ayer:"]
    if time_totals:
        top = sorted(time_totals.items(), key=lambda item: item[1], reverse=True)[0]
        minutes = round(top[1] / 60000)
        lines.append(f"- Dominio principal: {top[0]} (aprox. {minutes} min).")
    elif top_domain:
        lines.append(f"- Dominio principal: {top_domain}.")
    else:
        lines.append("- Todavía no hay actividad registrada.")

    if total_events:
        lines.append(f"- Eventos totales: {total_events}.")

    lines.append("Hoy:")
    if mode == "strict":
        lines.append("- Modo estricto: avanza con calma y con pausas breves.")
    else:
        lines.append("- Modo suave: mantén un ritmo amable y consciente.")

    return Response("\n".join(lines[:6]), mimetype="text/plain")


def main():
    db.init_db()
    app.run(host="127.0.0.1", port=7331)


if __name__ == "__main__":
    main()
