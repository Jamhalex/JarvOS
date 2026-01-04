"""
OmniSystem MVP local HTTP API.
"""

import json
import sqlite3
from datetime import datetime, timedelta
import os
import sys

from flask import Flask, request, Response, render_template

import db

LEGACY_JARVOS_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "jarvos", "legacy")
)
if LEGACY_JARVOS_DIR not in sys.path:
    sys.path.append(LEGACY_JARVOS_DIR)

from jarvos_reasoner import JarvosReasoner

app = Flask(__name__)
EXPORTS_DIR = os.path.join(os.path.dirname(__file__), "exports")
CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.json")
RECEIPTS_PATH = os.path.join(os.path.dirname(__file__), "receipts.log")
# Self-test: POST /event and confirm it appears in the DB.


def _sentence(text):
    if not text:
        return ""
    clean = text.strip()
    if not clean:
        return ""
    if not clean.endswith("."):
        clean += "."
    return clean[0].upper() + clean[1:]


def _action_sentence(system_action):
    if not system_action or system_action == "NONE":
        return "No tomé ninguna acción."
    return "Se registró una acción del sistema."


def render_reasoning(reasoning):
    # Language layer: render structured reasoning without adding new inference.
    if not reasoning:
        return ""

    sentences = []
    reasoning_type = reasoning.get("type")
    cause = reasoning.get("cause")
    facts = list(reasoning.get("facts") or [])

    if reasoning_type == "CAUSAL_EXPLANATION" and cause:
        sentences.append(_sentence(f"esto se debió a {cause}"))
    else:
        sentences.append("Esto fue lo que ocurrió.")
        if facts:
            sentences.append(_sentence(facts[0]))

    action_sentence = _action_sentence(reasoning.get("system_action"))
    if action_sentence and len(sentences) < 3:
        sentences.append(action_sentence)

    return " ".join(sentences[:3]).strip()


def _extract_reasoning(record):
    if not record:
        return None
    try:
        parsed = json.loads(record.get("jarvos_response") or "{}")
    except Exception:
        return None
    if isinstance(parsed, dict) and parsed.get("type"):
        return parsed
    return None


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


def _day_start(dt):
    return dt.replace(hour=0, minute=0, second=0, microsecond=0)


def _respond_with_reasoning(user_input, jarvos_request, reasoning, fallback_text=""):
    shaped = render_reasoning(reasoning)
    if not shaped:
        shaped = fallback_text

    db.insert_audit(
        _now_iso(),
        user_input,
        json.dumps(jarvos_request),
        json.dumps(reasoning or {}),
        json.dumps({"action": (reasoning or {}).get("system_action", "NONE"), "shaped": shaped}),
    )
    return Response(shaped, mimetype="text/plain")


@app.route("/", methods=["GET"])
def index():
    return render_template("index.html")


@app.route("/ui/health", methods=["GET"])
def ui_health():
    return {"ok": True, "ts": _now_iso()}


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
        try:
            json.loads(payload)
            payload_text = payload
        except Exception:
            payload_text = json.dumps(payload)
    else:
        payload_text = json.dumps(payload)
    db.insert_event(_now_iso(), source, event_type, domain, payload_text)
    return {"status": "ok"}


@app.route("/audit", methods=["GET"])
def get_audit():
    limit = request.args.get("limit", "50")
    try:
        limit_val = max(1, min(int(limit), 200))
    except Exception:
        limit_val = 50
    conn = sqlite3.connect(_db_path())
    try:
        rows = conn.execute(
            "SELECT * FROM audit ORDER BY id DESC LIMIT ?",
            (limit_val,),
        ).fetchall()
    finally:
        conn.close()
    audit = [dict(zip(["id", "ts", "user_input", "jarvos_request", "jarvos_response", "result"], row)) for row in rows]
    return Response(json.dumps(audit), mimetype="application/json")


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
    reasoner = JarvosReasoner(now=datetime.utcnow())

    if normalized == "today":
        start = _day_start(datetime.utcnow())
        events = db.fetch_events_since(start.isoformat() + "Z")
        reasoning = reasoner.reason_recent(events)
        return _respond_with_reasoning(
            user_input,
            {"intent": "today", "range_start": start.isoformat() + "Z"},
            reasoning,
            fallback_text="Nada más por ahora.",
        )

    if normalized == "week":
        # Self-test: type week and confirm a brief temporal summary.
        start = _day_start(datetime.utcnow() - timedelta(days=6))
        events = db.fetch_events_since(start.isoformat() + "Z")
        reasoning = reasoner.reason_week(events)
        return _respond_with_reasoning(
            user_input,
            {"intent": "week", "range_start": start.isoformat() + "Z"},
            reasoning,
            fallback_text="Nada más por ahora.",
        )

    if normalized == "pattern":
        # Self-test: type pattern and confirm a simple temporal pattern.
        start = _day_start(datetime.utcnow() - timedelta(days=6))
        events = db.fetch_events_since(start.isoformat() + "Z")
        reasoning = reasoner.reason_pattern(events)
        return _respond_with_reasoning(
            user_input,
            {"intent": "pattern", "range_start": start.isoformat() + "Z"},
            reasoning,
            fallback_text="Nada más por ahora.",
        )

    if normalized == "week reflection":
        return _respond_with_reasoning(
            user_input,
            {"intent": "week reflection"},
            None,
            fallback_text="Nada más por ahora.",
        )

    if normalized in ("mode soft", "mode strict"):
        mode = normalized.split()[-1]
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump({"mode": mode}, f)
        response_text = f"Modo actualizado a {mode}."
        db.insert_audit(
            _now_iso(),
            user_input,
            json.dumps({"intent": "mode", "mode": mode}),
            json.dumps({"action": "NONE", "message": response_text, "reason": "Cambio de modo."}),
            json.dumps({"action": "NONE", "shaped": response_text}),
        )
        return Response(response_text, mimetype="text/plain")

    if normalized == "why last":
        last = db.get_last_audit()
        reasoning = reasoner.reason_why_last(_extract_reasoning(last))
        return _respond_with_reasoning(
            user_input,
            {"intent": "why last", "last_audit_id": (last or {}).get("id")},
            reasoning,
            fallback_text="Nada más por ahora.",
        )

    if normalized == "when i wrote this":
        journal_row = db.get_last_journal()
        if not journal_row:
            return Response("Nada más por ahora.", mimetype="text/plain")

        journal_ts = journal_row.get("ts")
        entry_payload = journal_row.get("entry") or ""
        try:
            entry_data = json.loads(entry_payload)
        except Exception:
            entry_data = {"text": entry_payload}

        try:
            center = datetime.fromisoformat(journal_ts.replace("Z", ""))
        except Exception:
            center = datetime.utcnow()
        start = (center - timedelta(minutes=15)).isoformat() + "Z"
        end = (center + timedelta(minutes=15)).isoformat() + "Z"
        events = db.fetch_events_between(start, end)

        reasoning = reasoner.reason_contextual(events, journal_entry=entry_data)
        return _respond_with_reasoning(
            user_input,
            {"intent": "when i wrote this", "range": {"start": start, "end": end}},
            reasoning,
            fallback_text="Nada más por ahora.",
        )

    if normalized == "receipts":
        if not os.path.exists(RECEIPTS_PATH):
            return Response("No receipts recorded yet.", mimetype="text/plain")
        try:
            with open(RECEIPTS_PATH, "r", encoding="utf-8") as f:
                lines = f.readlines()
        except Exception:
            return Response("No receipts recorded yet.", mimetype="text/plain")
        if not lines:
            return Response("No receipts recorded yet.", mimetype="text/plain")
        return Response("".join(lines[-10:]), mimetype="text/plain")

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
        # Self-test: delete all then receipts -> should show requested.
        db.insert_audit(
            _now_iso(),
            user_input,
            json.dumps({"intent": "delete all"}),
            json.dumps({"action": "PROMPT"}),
            json.dumps({"status": "pending_confirmation"}),
        )
        receipt = {
            "ts": _now_iso(),
            "type": "DELETE_ALL_REQUESTED",
            "user_input": user_input,
        }
        with open(RECEIPTS_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(receipt) + "\n")
        return Response("Type: confirm delete all", mimetype="text/plain")

    if normalized == "confirm delete all":
        # Self-test: confirm delete all then receipts -> should show confirmed, DB wiped.
        db.insert_audit(
            _now_iso(),
            user_input,
            json.dumps({"intent": "confirm delete all"}),
            json.dumps({"action": "DELETE"}),
            json.dumps({"status": "confirmed"}),
        )
        receipt = {
            "ts": _now_iso(),
            "type": "DELETE_ALL_CONFIRMED",
            "user_input": user_input,
        }
        with open(RECEIPTS_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(receipt) + "\n")
        db.wipe_all()
        # Self-test: today shows no data after wipe.
        return Response("All data deleted.", mimetype="text/plain")

    return _respond_with_reasoning(
        user_input,
        {"intent": intent, "note": "no_reasoning"},
        None,
        fallback_text="",
    )


@app.route("/morning", methods=["GET"])
def get_morning():
    reasoner = JarvosReasoner(now=datetime.utcnow())
    start = _day_start(datetime.utcnow() - timedelta(days=1))
    end = start + timedelta(days=1) - timedelta(seconds=1)
    events = db.fetch_events_between(start.isoformat() + "Z", end.isoformat() + "Z")
    reasoning = reasoner.reason_recent(events)
    shaped = render_reasoning(reasoning) or "Nada mas por ahora."
    return Response(shaped, mimetype="text/plain")


@app.route("/events", methods=["GET"])
def get_events():
    limit = request.args.get("limit", "50")
    try:
        limit_val = max(1, min(int(limit), 200))
    except Exception:
        limit_val = 50
    conn = sqlite3.connect(_db_path())
    try:
        rows = conn.execute(
            "SELECT * FROM events ORDER BY id DESC LIMIT ?",
            (limit_val,),
        ).fetchall()
    finally:
        conn.close()
    events = [dict(zip(["id", "ts", "source", "type", "domain", "payload"], row)) for row in rows]
    return Response(json.dumps(events), mimetype="application/json")


def main():
    db.init_db()
    app.run(host="0.0.0.0", port=7331)


if __name__ == "__main__":
    main()
