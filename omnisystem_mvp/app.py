"""
Omnisystem MVP local HTTP API.
"""

import json
import sqlite3
from datetime import datetime, timedelta

from flask import Flask, request, Response

import db
from jarvos_mock import jarvos_decide

app = Flask(__name__)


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


@app.route("/event", methods=["POST"])
def post_event():
    data = request.get_json(silent=True) or {}
    source = data.get("source")
    event_type = data.get("type")
    domain = data.get("domain")
    payload = data.get("payload")

    if not source or not event_type:
        return {"error": "Missing source or type"}, 400

    db.insert_event(_now_iso(), source, event_type, domain, json.dumps(payload))
    return {"status": "ok"}


@app.route("/journal", methods=["POST"])
def post_journal():
    data = request.get_json(silent=True) or {}
    entry = data.get("entry")
    if not entry:
        return {"error": "Missing entry"}, 400
    db.insert_journal(_now_iso(), entry)
    return {"status": "saved"}


@app.route("/interact", methods=["POST"])
def post_interact():
    data = request.get_json(silent=True) or {}
    user_input = data.get("input", "")
    intent = user_input or ""
    context = {"time_spent_minutes": 0}

    decision = jarvos_decide(intent, context)
    jarvos_request = {"intent": intent, "context": context}
    result = {"action": decision.get("action")}

    db.insert_audit(
        _now_iso(),
        user_input,
        json.dumps(jarvos_request),
        json.dumps(decision),
        json.dumps(result),
    )

    return Response(decision.get("message", ""), mimetype="text/plain")


@app.route("/morning", methods=["GET"])
def get_morning():
    summary = db.get_today_summary()
    today_count, yesterday_count = _journal_stats()
    parts = []

    if summary:
        top = summary[0]
        domain = top.get("domain") or "unknown"
        total = top.get("total_events") or 0
        parts.append(f"Today, {domain} has {total} logged events so far.")
    else:
        parts.append("Today is quiet so far, with no recorded events.")

    parts.append(f"Yesterday had {yesterday_count} journal entries.")
    parts.append(f"Today has {today_count} journal entries so far.")

    return Response(" ".join(parts), mimetype="text/plain")


def main():
    db.init_db()
    app.run(host="127.0.0.1", port=7331)


if __name__ == "__main__":
    main()
