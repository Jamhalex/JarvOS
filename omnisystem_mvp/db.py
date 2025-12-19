"""
Omnisystem MVP DB helpers.
"""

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
