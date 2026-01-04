"""
OmniSystem MVP DB helpers.
"""

import json
import os
import sqlite3
from datetime import date, datetime, timedelta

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


def fetch_events_since(start_ts):
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, ts, domain, type FROM events WHERE ts >= ? ORDER BY ts ASC",
            (start_ts,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_last_journal():
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT ts, entry FROM journal ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return dict(row) if row else None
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


def _parse_ts(ts_text):
    if not ts_text:
        return None
    try:
        return datetime.fromisoformat(ts_text.replace("Z", ""))
    except Exception:
        return None


def get_day_time_summary(date_iso: str) -> dict:
    conn = _connect()
    time_totals = {}
    count_totals = {}
    alerts = {}
    has_time = False
    try:
        rows = conn.execute(
            "SELECT domain, type, ts, payload FROM events WHERE ts LIKE ?",
            (f"{date_iso}%",),
        ).fetchall()
        for row in rows:
            domain = row["domain"] or "unknown"
            if row["type"] == "ATTENTION_PATTERN_DETECTED":
                alerts[domain] = alerts.get(domain, 0) + 1
            if row["type"] == "TIME_UPDATE":
                has_time = True
                try:
                    payload = json.loads(row["payload"] or "{}")
                except Exception:
                    payload = {}
                delta = payload.get("delta_ms", 0)
                if isinstance(delta, (int, float)):
                    time_totals[domain] = time_totals.get(domain, 0) + delta
            count_totals[domain] = count_totals.get(domain, 0) + 1

        if has_time:
            total_minutes = int(round(sum(time_totals.values()) / 60000))
            top_domains = [
                {"domain": d, "minutes": int(round(ms / 60000))}
                for d, ms in sorted(time_totals.items(), key=lambda item: item[1], reverse=True)[:5]
            ]
        else:
            total_minutes = int(sum(count_totals.values()))
            top_domains = [
                {"domain": d, "minutes": int(c)}
                for d, c in sorted(count_totals.items(), key=lambda item: item[1], reverse=True)[:5]
            ]

        return {
            "date": date_iso,
            "total_minutes": total_minutes,
            "top_domains": top_domains,
            "alerts": [{"domain": d, "count": c} for d, c in alerts.items()],
        }
    finally:
        conn.close()


def get_week_time_summary(end_date_iso: str) -> dict:
    end_date = date.fromisoformat(end_date_iso)
    start_date = end_date - timedelta(days=6)
    days = []
    weekly_time_totals = {}
    weekly_count_totals = {}
    total_alerts = 0
    has_time = False

    conn = _connect()
    try:
        rows = conn.execute("SELECT domain, type, ts, payload FROM events").fetchall()
        for row in rows:
            ts = _parse_ts(row["ts"])
            if not ts:
                continue
            day = ts.date()
            if day < start_date or day > end_date:
                continue
            domain = row["domain"] or "unknown"
            if row["type"] == "ATTENTION_PATTERN_DETECTED":
                total_alerts += 1
            if row["type"] == "TIME_UPDATE":
                has_time = True
                try:
                    payload = json.loads(row["payload"] or "{}")
                except Exception:
                    payload = {}
                delta = payload.get("delta_ms", 0)
                if isinstance(delta, (int, float)):
                    weekly_time_totals[domain] = weekly_time_totals.get(domain, 0) + delta
            weekly_count_totals[domain] = weekly_count_totals.get(domain, 0) + 1
    finally:
        conn.close()

    day_cursor = start_date
    while day_cursor <= end_date:
        summary = get_day_time_summary(day_cursor.isoformat())
        top_domain = summary["top_domains"][0]["domain"] if summary["top_domains"] else None
        days.append(
            {
                "date": day_cursor.isoformat(),
                "total_minutes": summary["total_minutes"],
                "top_domain": top_domain,
            }
        )
        day_cursor += timedelta(days=1)

    if has_time:
        total_minutes = int(round(sum(weekly_time_totals.values()) / 60000))
        top_domains = [
            {"domain": d, "minutes": int(round(ms / 60000))}
            for d, ms in sorted(weekly_time_totals.items(), key=lambda item: item[1], reverse=True)[:5]
        ]
    else:
        total_minutes = int(sum(weekly_count_totals.values()))
        top_domains = [
            {"domain": d, "minutes": int(c)}
            for d, c in sorted(weekly_count_totals.items(), key=lambda item: item[1], reverse=True)[:5]
        ]

    return {
        "range": {"start": start_date.isoformat(), "end": end_date.isoformat()},
        "days": days,
        "top_domains": top_domains,
        "total_minutes": total_minutes,
        "total_alerts": total_alerts,
    }


def get_gentle_patterns(end_date_iso: str) -> dict:
    end_date = date.fromisoformat(end_date_iso)
    start_date = end_date - timedelta(days=6)
    total_ms = 0
    late_ms = 0
    weekly_totals = {}
    alert_days = set()

    conn = _connect()
    try:
        rows = conn.execute("SELECT domain, type, ts, payload FROM events").fetchall()
        for row in rows:
            ts = _parse_ts(row["ts"])
            if not ts:
                continue
            if ts.date() < start_date or ts.date() > end_date:
                continue
            if row["type"] == "ATTENTION_PATTERN_DETECTED":
                alert_days.add(ts.date().isoformat())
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
            weekly_totals[domain] = weekly_totals.get(domain, 0) + delta
            total_ms += delta
            if ts.hour >= 22 or ts.hour <= 3:
                late_ms += delta
    finally:
        conn.close()

    if total_ms <= 0:
        return {"patterns": []}

    patterns = []
    if total_ms and late_ms / total_ms >= 0.35:
        patterns.append(
            {
                "title": "Uso nocturno frecuente",
                "evidence": "Varias sesiones ocurrieron tarde en el día.",
            }
        )
    if weekly_totals:
        top_domain, top_ms = sorted(weekly_totals.items(), key=lambda item: item[1], reverse=True)[0]
        if top_ms / total_ms >= 0.45:
            patterns.append(
                {
                    "title": "Un solo lugar destacó",
                    "evidence": f"{top_domain} concentró una parte grande de la semana.",
                }
            )
    if len(alert_days) >= 3:
        patterns.append(
            {
                "title": "Alertas repartidas en la semana",
                "evidence": "Las señales de atención aparecieron en varios días.",
            }
        )

    return {"patterns": patterns[:2]}
