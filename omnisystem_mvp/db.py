"""
Omnisystem MVP DB helpers.
"""

import json
import os
import sqlite3
from datetime import date

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "omnisystem.db")
SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        schema_sql = f.read()
    conn = _connect()
    try:
        conn.executescript(schema_sql)
        conn.commit()
    finally:
        conn.close()


def insert_event(ts, source, event_type, domain, payload):
    conn = _connect()
    try:
        cur = conn.execute(
            "INSERT INTO events (ts, source, type, domain, payload) VALUES (?, ?, ?, ?, ?)",
            (ts, source, event_type, domain, payload),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def insert_audit(ts, user_input, jarvos_request, jarvos_response, result):
    conn = _connect()
    try:
        cur = conn.execute(
            "INSERT INTO audit (ts, user_input, jarvos_request, jarvos_response, result) VALUES (?, ?, ?, ?, ?)",
            (ts, user_input, jarvos_request, jarvos_response, result),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def insert_journal(ts, entry):
    conn = _connect()
    try:
        cur = conn.execute(
            "INSERT INTO journal (ts, entry) VALUES (?, ?)",
            (ts, entry),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def get_today_summary():
    today_prefix = date.today().isoformat()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT domain, COUNT(*) AS total_events, MAX(ts) AS last_seen "
            "FROM events WHERE ts LIKE ? GROUP BY domain ORDER BY total_events DESC",
            (f"{today_prefix}%",),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_last_audit():
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM audit ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def export_all_rows():
    conn = _connect()
    try:
        events = conn.execute("SELECT * FROM events").fetchall()
        audit = conn.execute("SELECT * FROM audit").fetchall()
        journal = conn.execute("SELECT * FROM journal").fetchall()
        return {
            "events": [dict(row) for row in events],
            "audit": [dict(row) for row in audit],
            "journal": [dict(row) for row in journal],
        }
    finally:
        conn.close()


def export_today_rows():
    today_prefix = date.today().isoformat()
    conn = _connect()
    try:
        events = conn.execute(
            "SELECT * FROM events WHERE ts LIKE ?",
            (f"{today_prefix}%",),
        ).fetchall()
        audit = conn.execute(
            "SELECT * FROM audit WHERE ts LIKE ?",
            (f"{today_prefix}%",),
        ).fetchall()
        journal = conn.execute(
            "SELECT * FROM journal WHERE ts LIKE ?",
            (f"{today_prefix}%",),
        ).fetchall()
        return {
            "events": [dict(row) for row in events],
            "audit": [dict(row) for row in audit],
            "journal": [dict(row) for row in journal],
        }
    finally:
        conn.close()


def wipe_all():
    conn = _connect()
    try:
        conn.execute("DELETE FROM events")
        conn.execute("DELETE FROM audit")
        conn.execute("DELETE FROM journal")
        conn.commit()
    finally:
        conn.close()


def fetch_event_ids_between(start_ts, end_ts):
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id FROM events WHERE ts >= ? AND ts <= ?",
            (start_ts, end_ts),
        ).fetchall()
        return [row["id"] for row in rows]
    finally:
        conn.close()


def fetch_events_between(start_ts, end_ts):
    # Self-test: create events and verify matching window returns expected IDs.
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, ts, domain, type FROM events WHERE ts >= ? AND ts <= ?",
            (start_ts, end_ts),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def time_by_domain_for_date(date_prefix):
    conn = _connect()
    totals = {}
    try:
        rows = conn.execute(
            "SELECT domain, payload, type FROM events WHERE ts LIKE ?",
            (f"{date_prefix}%",),
        ).fetchall()
        for row in rows:
            if row["type"] != "TIME_UPDATE":
                continue
            try:
                payload = json.loads(row["payload"] or "{}")
            except Exception:
                payload = {}
            delta = payload.get("delta_ms", 0)
            if not isinstance(delta, (int, float)):
                continue
            domain = row["domain"] or "unknown"
            totals[domain] = totals.get(domain, 0) + delta
        return totals
    finally:
        conn.close()


def time_by_domain_today():
    today_prefix = date.today().isoformat()
    return time_by_domain_for_date(today_prefix)

# Self-test: insert TIME_UPDATE events and verify totals match expected minutes.


def top_domains_today():
    totals = time_by_domain_today()
    return sorted(totals.items(), key=lambda item: item[1], reverse=True)


def attention_alerts_today():
    today_prefix = date.today().isoformat()
    conn = _connect()
    counts = {}
    try:
        rows = conn.execute(
            "SELECT domain FROM events WHERE ts LIKE ? AND type = ?",
            (f"{today_prefix}%", "ATTENTION_PATTERN_DETECTED"),
        ).fetchall()
        for row in rows:
            domain = row["domain"] or "unknown"
            counts[domain] = counts.get(domain, 0) + 1
        return counts
    finally:
        conn.close()
