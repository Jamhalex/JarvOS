import json
import os
import sqlite3
from datetime import datetime, date
from typing import Any, Dict, List

DB_NAME = "omnisystem.db"
SCHEMA_FILE = "schema.sql"


def now_iso() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _db_path() -> str:
    return os.path.join(os.path.dirname(__file__), DB_NAME)


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_db_path())
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    schema_path = os.path.join(os.path.dirname(__file__), SCHEMA_FILE)
    with open(schema_path, "r", encoding="utf-8") as f:
        schema_sql = f.read()

    conn = connect()
    try:
        conn.executescript(schema_sql)
        conn.commit()
    finally:
        conn.close()


def insert_event(source: str, event_type: str, domain: str, payload: Dict[str, Any]) -> int:
    conn = connect()
    try:
        cur = conn.execute(
            "INSERT INTO events (ts, source, type, domain, payload_json) VALUES (?, ?, ?, ?, ?)",
            (now_iso(), source, event_type, domain, json.dumps(payload)),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def insert_audit(command: str, jarvos_request: Dict[str, Any], jarvos_response: Dict[str, Any], result: Dict[str, Any]) -> int:
    conn = connect()
    try:
        cur = conn.execute(
            "INSERT INTO audit (ts, command, jarvos_request_json, jarvos_response_json, result_json) VALUES (?, ?, ?, ?, ?)",
            (
                now_iso(),
                command,
                json.dumps(jarvos_request),
                json.dumps(jarvos_response),
                json.dumps(result),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def fetch_events(limit: int = 50) -> List[Dict[str, Any]]:
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT * FROM events ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def fetch_audit(limit: int = 50) -> List[Dict[str, Any]]:
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT * FROM audit ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def summary_today() -> List[Dict[str, Any]]:
    conn = connect()
    today_prefix = date.today().isoformat()
    try:
        rows = conn.execute(
            """
            SELECT
                domain,
                COUNT(*) AS total_events,
                MAX(ts) AS last_seen,
                SUM(CASE WHEN payload_json LIKE '%\"risk\"%' THEN 1 ELSE 0 END) AS risk_like
            FROM events
            WHERE ts LIKE ?
            GROUP BY domain
            ORDER BY total_events DESC
            """,
            (f"{today_prefix}%",),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def wipe_events_and_audit() -> None:
    conn = connect()
    try:
        conn.execute("DELETE FROM events")
        conn.execute("DELETE FROM audit")
        conn.commit()
    finally:
        conn.close()


def set_policy(domain: str, status: str) -> None:
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO policy (domain, status, updated_at) VALUES (?, ?, ?)",
            (domain, status, now_iso()),
        )
        conn.commit()
    finally:
        conn.close()


def fetch_policy() -> List[Dict[str, Any]]:
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT domain, status, updated_at FROM policy ORDER BY id DESC"
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def insert_provenance(source: str, description: str, raw_ref: str) -> int:
    conn = connect()
    try:
        cur = conn.execute(
            "INSERT INTO provenance (ts, source, description, raw_ref) VALUES (?, ?, ?, ?)",
            (now_iso(), source, description, raw_ref),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def export_all() -> Dict[str, Any]:
    conn = connect()
    try:
        output = {}
        for table in ("events", "audit", "entities", "provenance", "data_items", "policy"):
            rows = conn.execute(f"SELECT * FROM {table}").fetchall()
            output[table] = [dict(row) for row in rows]
        return output
    finally:
        conn.close()


def export_today_events() -> List[Dict[str, Any]]:
    conn = connect()
    today_prefix = date.today().isoformat()
    try:
        rows = conn.execute(
            "SELECT * FROM events WHERE ts LIKE ? ORDER BY id DESC",
            (f"{today_prefix}%",),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()
