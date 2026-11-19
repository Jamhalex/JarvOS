"""
JarvOS Reasoning v1 - deterministic reasoning engine.
Produces structured reasoning objects without language rendering.
"""

from datetime import datetime


ALLOWED_TYPES = {
    "OBSERVATION",
    "TEMPORAL_PATTERN",
    "CAUSAL_EXPLANATION",
    "SYSTEM_ACTION",
}


class JarvosReasoner:
    def __init__(self, now=None):
        self.now = now or datetime.utcnow()

    def reason_recent(self, events):
        normalized = self._normalize_events(events)
        if not normalized:
            return None

        facts = []
        top_domain = self._top_domain(normalized)
        if top_domain:
            facts.append(f"la actividad se concentró en {top_domain}")
        if self._has_attention(normalized):
            facts.append("hubo señales de atención en algunos momentos")
        if not facts:
            facts.append("hubo actividad registrada")

        return {
            "type": "OBSERVATION",
            "facts": facts,
            "cause": None,
            "system_action": "NONE",
        }

    def reason_week(self, events):
        return self._reason_pattern(events, allow_generic=True)

    def reason_pattern(self, events):
        return self._reason_pattern(events, allow_generic=False)

    def reason_contextual(self, events, journal_entry=None):
        normalized = self._normalize_events(events)
        facts = []

        if normalized:
            top_domain = self._top_domain(normalized)
            if top_domain:
                facts.append(f"en ese momento, la actividad se concentró en {top_domain}")
            if self._has_attention(normalized):
                facts.append("hubo señales de atención cerca de ese momento")
        elif journal_entry:
            facts.append("no hubo actividad registrada cerca de ese momento")
        else:
            return None

        return {
            "type": "OBSERVATION",
            "facts": facts,
            "cause": None,
            "system_action": "NONE",
        }

    def reason_why_last(self, last_reasoning):
        if not isinstance(last_reasoning, dict):
            return None

        facts = list(last_reasoning.get("facts") or [])
        cause = last_reasoning.get("cause")
        if not facts and not cause:
            return None

        return {
            "type": "CAUSAL_EXPLANATION",
            "facts": facts,
            "cause": cause,
            "system_action": "NONE",
        }

    def _reason_pattern(self, events, allow_generic):
        normalized = self._normalize_events(events)
        if not normalized:
            return None

        facts = self._pattern_facts(normalized)
        if not facts and allow_generic:
            facts.append("la actividad estuvo presente esta semana")
        if not facts:
            return None

        return {
            "type": "TEMPORAL_PATTERN",
            "facts": facts,
            "cause": None,
            "system_action": "NONE",
        }

    def _pattern_facts(self, events):
        domain_days = {}
        late_days = set()
        attention_days = set()

        for ev in events:
            ts = ev["ts_dt"]
            day_key = ts.date().isoformat()
            domain = ev.get("domain") or "unknown"
            domain_days.setdefault(domain, set()).add(day_key)
            if ts.hour >= 22 or ts.hour <= 3:
                late_days.add(day_key)
            if ev.get("type") == "ATTENTION_PATTERN_DETECTED":
                attention_days.add(day_key)

        facts = []
        top_domain = self._top_domain_by_days(domain_days)
        if top_domain:
            facts.append(f"{top_domain} apareció en varios días")
        if len(late_days) >= 2:
            facts.append("la actividad apareció al final del día")
        if len(attention_days) >= 2:
            facts.append("las señales de atención aparecieron en varios días")

        return facts

    def _normalize_events(self, events):
        normalized = []
        for ev in events or []:
            ts = self._parse_ts(ev.get("ts"))
            if not ts:
                continue
            normalized.append(
                {
                    "id": ev.get("id"),
                    "ts": ev.get("ts"),
                    "ts_dt": ts,
                    "domain": ev.get("domain"),
                    "type": ev.get("type"),
                }
            )
        normalized.sort(key=lambda item: (item["ts_dt"], item.get("id") or 0))
        return normalized

    @staticmethod
    def _parse_ts(ts_text):
        if not ts_text:
            return None
        try:
            return datetime.fromisoformat(ts_text.replace("Z", ""))
        except Exception:
            return None

    @staticmethod
    def _top_domain(events):
        counts = {}
        for ev in events:
            domain = ev.get("domain") or "unknown"
            counts[domain] = counts.get(domain, 0) + 1
        if not counts:
            return None
        return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0][0]

    @staticmethod
    def _top_domain_by_days(domain_days):
        if not domain_days:
            return None
        ranked = sorted(
            domain_days.items(),
            key=lambda item: (-len(item[1]), item[0]),
        )
        top_domain, days = ranked[0]
        if len(days) >= 3:
            return top_domain
        return None

    @staticmethod
    def _has_attention(events):
        return any(ev.get("type") == "ATTENTION_PATTERN_DETECTED" for ev in events)
